"""C2 producer (owner: Bassel, task B-09): a finished research job -> contract `AugmentedBasket`.

Input is what the runner stored: the job (items, constraints) + its report body (cards, offers, data_label).
Rules: contracts/README.md → C2 builder rules (D-15). Numbers come from B-06/B-07
(`normalize.average_asking_price`, `normalize.best_qualifying_listing`). Pure: no network, no DB writes.
Output is validated by `contracts.AugmentedBasket` before it leaves this module.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import get_args

from .. import contracts as C
from ..api.canonical import basket_item_from_candidate
from ..services.normalize import (MIN_MATCH, _exclusion, average_asking_price, best_qualifying_listing,
                                  effective_reference, low_side_check)

CURRENCIES = set(get_args(C.Currency))
CONDITIONS = set(get_args(C.Condition))


def _iso(dt) -> str:
    if dt is None:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(dt, str):
        return dt
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def offer_to_listing(o: dict) -> dict | None:
    """Runner Offer -> C2 Listing dict, or None when D-15 says it isn't a listing (no confirmed price, match < 0.6,
    or a currency C2 can't carry). Mapping: contracts/README.md → C2."""
    cur = (o.get("currency") or "").upper()
    if o.get("price_minor") is None or o.get("match_confidence", 0) < MIN_MATCH or cur not in CURRENCIES:
        return None
    ext = o.get("external_id") or ""
    ebay_item = ext.split(":", 1)[1] if o.get("source") == "ebay" and ext.startswith("ebay:") else None
    vendor_id = o.get("seller_key") or (f"ebay:item:{ebay_item}" if ebay_item else o.get("source"))
    caveats = o.get("caveats") or []
    qty = o.get("quantity")
    if qty == 0 or "out_of_stock" in caveats:
        availability = "out_of_stock"
    elif qty is not None and qty > 0:
        availability = "in_stock"
    else:
        availability = "unverified"
    ship = o.get("shipping_minor")
    return {
        "listing_id": o["offer_id"],
        "card_id": o["card_id"],
        "vendor_id": vendor_id,
        "vendor_name": o.get("seller_name"),
        "source": o.get("source"),
        "listing_url": o["url"],
        "vendor_product_id": ebay_item,  # eBay item number; shops show no product id we trust (URL isn't one)
        "match_confidence": float(o.get("match_confidence", 0)),
        "match_reasons": list(o.get("match_reasons") or []),
        "unit_price_minor": o["price_minor"],
        "currency": cur,
        "condition": o.get("condition") if o.get("condition") in CONDITIONS else None,
        "quantity_available": qty if qty is None or qty >= 0 else None,
        "shipping_minor": ship,
        "shipping_scope": (o.get("shipping_scope") or "unknown") if ship is not None else "unknown",
        "availability": availability,
        "observed_at": o["observed_at"],
        # observed_at is the indexed-copy time when Keenable served a stored copy (build_offer)
        "page_acquired_at": o["observed_at"] if any(c.startswith("indexed_copy_") for c in caveats) else None,
        "mocked": bool(o.get("mocked")),
    }


STALE_DAYS = 30  # an indexed page copy older than this gets a note; the listing still counts (it's real evidence)


def _days_between(earlier: str, later: str) -> float:
    try:
        a = datetime.fromisoformat(earlier.replace("Z", "+00:00"))
        b = datetime.fromisoformat(later.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if a.tzinfo is None:
        a = a.replace(tzinfo=timezone.utc)
    if b.tzinfo is None:
        b = b.replace(tzinfo=timezone.utc)
    return (b - a).total_seconds() / 86400


def _reference_minor(card: dict, currency: str) -> int | None:
    for r in card.get("reference_prices") or []:
        if (r.get("currency") or "").upper() == currency and r.get("market_minor"):
            return r["market_minor"]
    return None


def _item(card_id: str, entry: dict, offers: list[dict], currency: str, conditions: list[str] | None,
          researched_at: str, cancelled: bool, job_id: str) -> dict:
    quantity = int(entry.get("quantity") or 1)
    card = entry["card"]
    mine = [o for o in offers if o.get("card_id") == card_id]
    by_id: dict[str, dict] = {}  # duplicates (same listing seen twice): keep the most recent observation
    for li in (offer_to_listing(o) for o in mine):
        if li is not None and (li["listing_id"] not in by_id or li["observed_at"] > by_id[li["listing_id"]]["observed_at"]):
            by_id[li["listing_id"]] = li
    listings = list(by_id.values())
    duplicates = sum(1 for o in mine if offer_to_listing(o) is not None) - len(listings)
    not_listings = len(mine) - len(listings) - duplicates
    ref = _reference_minor(card, currency)
    nums = average_asking_price(listings, currency, conditions, ref)
    best, covers = best_qualifying_listing(listings, quantity, currency, conditions, ref)

    notes = list(nums["notes"])
    if not_listings:
        notes.insert(0, f"{not_listings} offer(s) left out: no confirmed price, not clearly this exact card, "
                        "or a currency we can't show.")
    if ref is None and listings:
        basis = effective_reference(listings, currency, conditions, None)[1]
        if basis == "median_high_only":
            notes.append(f"No catalog reference price in {currency}: prices over 3× the median of the listings found "
                         "are treated as suspected wrong items (low prices aren't, because cheap cards vary a lot).")
        elif basis == "median":
            notes.append(f"No catalog reference price in {currency}: prices over 3× or under 0.3× the median of the "
                         "listings found are treated as suspected wrong items.")
        else:
            notes.append(f"No catalog reference price in {currency}: suspected wrong-item prices aren't filtered.")
    if any(li["page_acquired_at"] for li in listings):
        notes.append("Some prices come from Keenable's indexed copy of the page; the listing may have changed.")
    stale = [li for li in listings if li["page_acquired_at"] and _days_between(li["page_acquired_at"], researched_at) > STALE_DAYS]
    if stale:
        notes.append(f"{len(stale)} listing(s) come from a page copy more than {STALE_DAYS} days old; check the link "
                     "before buying.")
    if duplicates:
        notes.append(f"{duplicates} duplicate listing(s) merged.")
    if any(li["mocked"] for li in listings):
        notes.append("Includes fixture/replay data, not live prices.")

    if nums["comparable_listing_count"] == 0:
        status = "no_offers"
    elif covers and not cancelled:
        status = "complete"
    else:
        status = "partial"  # best listing doesn't cover the quantity, or the job was cancelled early
    return {
        **basket_item_from_candidate(card, quantity),
        "research": {"status": status, "price_basis": "asking", **{k: nums[k] for k in (
            "average_asking_price_minor", "comparable_listing_count", "conditions_included")},
            "excluded_listing_count": nums["excluded_listing_count"] + not_listings,
            "currency": currency, "researched_at": researched_at, "notes": notes},
        "best_listing": best if status != "no_offers" else None,
        "best_listing_covers_quantity": covers if status != "no_offers" else None,
        "listings": listings,
        "research_page_url": research_page_path(job_id, card_id),  # C2b (B-12)
    }


def build_augmented_basket(job, report: dict, basket_id: str | None = None) -> dict:
    """Finished job + its stored report body -> validated C2 `AugmentedBasket` dict (one item per researched card,
    in request order). Per-card problems are reported per item (`research.status`), not as a job failure."""
    cons = dict(job.constraints or {})
    currency = (cons.get("currency") or "USD").upper()
    if currency not in CURRENCIES:
        raise ValueError(f"currency {currency} not supported by C2")
    conditions = [c for c in (cons.get("conditions") or []) if c in CONDITIONS] or None
    researched_at = _iso(getattr(job, "finished_at", None))
    cards = report.get("cards") or {}
    order = [it["catalog_id"] for it in (job.input or {}).get("items", []) if it["catalog_id"] in cards]
    order += [cid for cid in cards if cid not in order]
    items = [_item(cid, cards[cid], report.get("offers") or [], currency, conditions, researched_at,
                   bool(report.get("cancelled")), job.id) for cid in order]
    out = {
        "contract_version": C.CONTRACT_VERSION,
        "basket_id": basket_id or (job.input or {}).get("basket_id") or f"research_{job.id}",
        "research_job_id": job.id,
        "currency": currency,
        "researched_at": researched_at,
        "data_label": report.get("data_label") or "fixture",
        "items": items,
    }
    return C.AugmentedBasket.model_validate(out).model_dump()


# ---------------------------------------------------------------- C2b per-card research page (B-12)
def research_page_path(job_id: str, card_id: str) -> str:
    return f"/v1/research/{job_id}/cards/{card_id}"


def _offer_exclusion(o: dict) -> str | None:
    """Why a runner offer isn't a C2 Listing (mirrors offer_to_listing)."""
    if o.get("price_minor") is None:
        return "no_price"
    if o.get("match_confidence", 0) < MIN_MATCH:
        return "identity_unconfirmed"
    if (o.get("currency") or "").upper() not in CURRENCIES:
        return "unsupported_currency"
    return None


_REASON_WORDS = {"no_price": "no confirmed price", "identity_unconfirmed": "not clearly this exact card",
                 "unsupported_currency": "a currency we can't show", "other_currency": "another currency",
                 "sold_out": "sold out", "condition_not_allowed": "a condition you didn't select",
                 "price_outlier": "a price far from the catalog reference (suspected wrong item)",
                 "duplicate": "duplicate of another listing"}


def _money(minor: int, cur: str) -> str:
    return f"${minor / 100:,.2f}" if cur == "USD" else f"{minor / 100:,.2f} {cur}"


def _seller(li: dict) -> str:
    if li.get("vendor_name"):
        return li["vendor_name"]
    if li.get("source") == "ebay" and li.get("vendor_product_id"):
        return f"An eBay listing (item {li['vendor_product_id']})"
    return li.get("source") or li.get("vendor_id") or "A seller"


def build_card_research_page(job, report: dict, card_id: str) -> dict:
    """Finished job + report + one card -> validated C2b `CardResearchPage` dict. KeyError if the card isn't in
    the job. Numbers are the card's C2 item (same builder), plus the why: exclusions, evidence, explanation."""
    c2 = build_augmented_basket(job, report)
    item = next((i for i in c2["items"] if i["card_id"] == card_id), None)
    if item is None:
        raise KeyError(card_id)
    cur, R = c2["currency"], item["research"]
    cons = dict(job.constraints or {})
    conditions = [c for c in (cons.get("conditions") or []) if c in CONDITIONS] or None
    ref = _reference_minor((report.get("cards") or {})[card_id]["card"], cur)
    mine = [o for o in report.get("offers") or [] if o.get("card_id") == card_id]

    reasons: dict[str, int] = {}
    for o in mine:
        why = _offer_exclusion(o)
        if why:
            reasons[why] = reasons.get(why, 0) + 1
    listing_ids = {li["listing_id"] for li in item["listings"]}
    dupes = sum(1 for o in mine if _offer_exclusion(o) is None) - len(listing_ids)
    if dupes > 0:
        reasons["duplicate"] = dupes
    comparable = []
    ref, basis = effective_reference(item["listings"], cur, conditions, ref)  # same reference as the C2 numbers
    low = low_side_check(basis)
    for li in item["listings"]:
        why = _exclusion(li, cur, conditions, ref, low)
        if why:
            reasons[why] = reasons.get(why, 0) + 1
        else:
            comparable.append(li)

    evidence, seen = [], set()
    for o in mine:
        if o.get("offer_id") not in listing_ids:
            continue
        for e in o.get("evidence") or []:
            key = (o["offer_id"], e.get("field"))
            if key in seen or not str(e.get("url") or "").startswith(("http://", "https://")):
                continue
            seen.add(key)
            st = e.get("source_type")
            evidence.append({"listing_id": o["offer_id"], "field": e.get("field") or "unknown", "value": e.get("value"),
                             "url": e["url"], "retrieved_at": e.get("retrieved_at") or o.get("observed_at"),
                             "source_type": st if st in ("keenable_fetch", "fixture", "catalog") else "fixture",
                             "confidence": max(0.0, min(1.0, float(e.get("confidence") or 0)))})

    left_out = ", ".join(f"{n} with {_REASON_WORDS[k]}" for k, n in sorted(reasons.items()) if k != "duplicate")
    n = R["comparable_listing_count"]
    if n:
        prices = ", ".join(_money(li["unit_price_minor"], cur) for li in comparable)
        avg = (f"Mean of {n} asking price(s) in {cur} ({prices}) from listings that are clearly this card and not "
               f"sold out{', in a condition you selected' if conditions else ''}. Asking prices, not completed sales.")
    else:
        avg = "No comparable listing was found, so there is no average."
    if left_out:
        avg += f" Left out: {left_out}."
    best, q = item["best_listing"], item["quantity"]
    if best is None:
        why_best = "No listing qualifies as a best offer for this card."
    else:
        who = _seller(best)
        price = _money(best["unit_price_minor"], cur)
        if item["best_listing_covers_quantity"]:
            why_best = (f"{who} at {price} is the cheapest qualifying listing whose stated stock "
                        f"({best['quantity_available']}) covers the {q} you want.")
            cheaper = [li for li in comparable if li["unit_price_minor"] < best["unit_price_minor"]]
            if cheaper:
                why_best += f" {len(cheaper)} cheaper listing(s) don't state enough stock for {q}."
        else:
            stock = "unknown" if best.get("quantity_available") is None else str(best["quantity_available"])
            why_best = (f"{who} at {price} is the cheapest qualifying listing, but its stock ({stock}) isn't known "
                        f"to cover the {q} you want.")
        why_best += " Shipping is shown separately."
    page = {
        "contract_version": C.CONTRACT_VERSION, "research_job_id": job.id,
        "card": {k: v for k, v in item.items() if k in C.BasketItem.model_fields},
        "currency": cur, "researched_at": c2["researched_at"], "data_label": c2["data_label"],
        "research": R, "best_listing": best, "best_listing_covers_quantity": item["best_listing_covers_quantity"],
        "listings": item["listings"], "exclusions": [{"reason": k, "count": v} for k, v in sorted(reasons.items())],
        "evidence": evidence, "explanation": {"average": avg, "best_listing": why_best},
    }
    return C.CardResearchPage.model_validate(page).model_dump()
