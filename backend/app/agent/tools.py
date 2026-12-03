"""Research tools (owner: Bassel). Only tools backed by real source APIs; no shell, no purchasing.

Every tool takes validated args, returns plain dicts, and RAISES on failure. Fixture fallback and the
`mocked` label are handled by the runner, never here.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from urllib.parse import urlsplit

from ..integrations import catalog, keenable, llm
from ..services.normalize import (candidate_topic_problem, external_id_of, image_identity_conflict, match_card,
                                  safe_public_url, source_of)

PRICE_GUIDE_HOSTS = {
    "pricecharting.com", "pokevalues.com", "sparkl.gg", "poketograde.com", "cardtrack.com", "doubleholo.com",
    "collectsherpa.com", "mydextcg.com", "tcgvisor.com", "tcgvault.io", "omnicollectibles.social",
    "pkmncards.com", "bulbapedia.bulbagarden.net", "serebii.net", "pokemon.com", "pokemontcg.io",
}
NO_LISTING_HOSTS = {"tcgplayer.com", "cardmarket.com", "reddit.com", "youtube.com", "facebook.com", "pinterest.com",
                    "cards.keenable.ai"}
# Destination is US/USD: shops on these suffixes price in other currencies and get excluded by ranking anyway.
FOREIGN_SUFFIXES = (".co.uk", ".uk", ".de", ".nl", ".fr", ".it", ".es", ".eu", ".com.au", ".au", ".ca", ".jp",
                    ".se", ".fi", ".dk", ".pl", ".at", ".ch", ".be", ".ie", ".nz")
US_EBAY_HOSTS = {"ebay.com", "www.ebay.com"}


def card_label(card: dict) -> str:
    num = card.get("collector_number") or ""
    tot = card.get("printed_total")
    return f"{card.get('name')} {num}{'/' + str(tot) if tot else ''} {card.get('set_name') or ''}".strip()


def resolve_card(catalog_id: str) -> dict:
    return catalog.get_card(catalog_id)


def _host(url: str) -> str:
    return source_of(url)


def search_listings(card: dict, variant: str) -> list[dict]:
    num = card.get("collector_number") or ""
    tot = card.get("printed_total")
    ident = f'"{card["name"]}" {num}{"/" + str(tot) if tot else ""} {card.get("set_name") or ""}'
    if variant == "ebay":
        q = f"{ident} site:ebay.com"
        results = keenable.search(q, max_results=15, snippet_max_length=500)
    else:
        # Phrased like the page we want (a US shop's product page priced in USD); non-shop and foreign hosts excluded.
        q = f"{ident} single card for sale USD in stock add to cart"
        results = keenable.search(q, max_results=15, snippet_max_length=500,
                                  exclude_domains=sorted(PRICE_GUIDE_HOSTS | NO_LISTING_HOSTS | {"ebay.com"})
                                  + list(FOREIGN_SUFFIXES))
    out = []
    for r in results:
        url = r.get("url") or ""
        host = _host(url)
        if not safe_public_url(url) or host in PRICE_GUIDE_HOSTS or host in NO_LISTING_HOSTS:
            continue
        if host.endswith(FOREIGN_SUFFIXES):
            continue
        if host == "ebay" and ("/itm/" not in url or (urlsplit(url).hostname or "").lower() not in US_EBAY_HOSTS):
            continue
        cand = {"url": url, "title": r.get("title"), "snippet": r.get("snippet"),
                "acquired_at": r.get("acquired_at"), "source": host, "query_variant": variant}
        if candidate_topic_problem(card, cand):  # not about this card: don't spend a token reading it
            continue
        out.append(cand)
    return out


def extract_listing(card: dict, candidate: dict) -> dict:
    """Keenable fetch (stored copy allowed) -> LLM structured extraction -> code validation -> Offer."""
    url = candidate["url"]
    if not safe_public_url(url):
        raise ValueError("unsafe url")
    page = keenable.fetch([url])[0]
    if page.get("error") or not page.get("content"):
        raise RuntimeError(f"fetch failed: {(page.get('error') or {}).get('code', 'empty')}")
    text = page["content"]
    ex = llm.extract_listing(text, url, card_label(card))
    return build_offer(card, candidate, ex, text, retrieved_via="keenable_fetch")


def build_offer(card: dict, candidate: dict, ex: dict, page_text: str, retrieved_via: str) -> dict:
    problems = llm.validate_extraction(ex, page_text)
    conf, reasons = match_card(card, ex)
    if not ex.get("is_single_listing"):
        conf, reasons = 0.0, reasons + ["not_a_single_listing"]
    other = image_identity_conflict(card, page_text)
    if other:  # title says this card, product image is another card's catalog image
        conf, reasons = 0.0, reasons + [f"image_shows_other_card:{other}"]
    if "price_not_in_page" in problems:
        ex = {**ex, "price": None}
    if {"shipping_not_in_page", "free_shipping_not_in_page", "free_shipping_threshold_not_met"} & set(problems):
        ex = {**ex, "shipping": None, "shipping_scope": "unknown"}  # unbacked shipping is unknown, never 0
    url = candidate["url"]
    now = datetime.now(timezone.utc).isoformat()
    ship = llm.to_minor(ex.get("shipping"))
    caveats = [p for p in problems if p != "price_not_in_page"] + ([ex["notes"]] if ex.get("notes") else [])
    if ex.get("in_stock") is False:
        caveats.append("out_of_stock")
    if candidate.get("acquired_at"):
        caveats.append(f"indexed_copy_{candidate['acquired_at'][:10]}")
    rep = None
    if ex.get("seller_feedback_count") is not None or ex.get("seller_feedback_pct") is not None:
        rep = {"feedback_pct": ex.get("seller_feedback_pct"), "feedback_count": ex.get("seller_feedback_count"),
               "source": "listing_page", "url": url}
    source = source_of(url)
    seller = (ex.get("seller_name") or "").strip() or None
    evid = [{"url": url, "field": f, "value": None if ex.get(f) is None else str(ex.get(f)),
             "source_type": retrieved_via, "retrieved_at": now, "confidence": 0.8 if f != "price" or ex.get("price") else 0.0}
            for f in ("price", "shipping", "condition", "seller_name", "collector_number")]
    return {
        "offer_id": hashlib.sha1(f"{card['catalog_id']}|{external_id_of(url)}".encode()).hexdigest()[:16],
        "card_id": card["catalog_id"],
        "source": source,
        "seller_key": f"{source}:{seller}" if seller else (source if source != "ebay" else None),
        "seller_name": seller or (source if source != "ebay" else None),
        "url": url,
        "external_id": external_id_of(url),
        "price_minor": llm.to_minor(ex.get("price")),
        "currency": (ex.get("currency") or None),
        "shipping_minor": ship,
        "shipping_scope": ex.get("shipping_scope") or "unknown",
        "quantity": ex.get("quantity_available") if ex.get("in_stock") is not False else 0,
        "condition": ex.get("condition"),
        "grade": ex.get("grade"),
        "language": ex.get("language"),
        "observed_at": candidate.get("acquired_at") or now,
        "match_confidence": conf,
        "match_reasons": reasons,
        "seller_reputation": rep,
        "caveats": caveats,
        "evidence": evid,
        "llm_usage": ex.get("_usage"),
    }


def investigate_seller(offer: dict) -> dict:
    """Independent reputation evidence: links only, no verdicts. Unknown is not fraudulent."""
    name = offer.get("seller_name")
    if not name:
        return {"offer_id": offer["offer_id"], "evidence": [], "summary": "seller name unknown on listing page"}
    results = keenable.search(f'"{name}" seller reviews trading cards', max_results=5, snippet_max_length=300)
    ev = [{"url": r["url"], "title": r.get("title"), "snippet": (r.get("snippet") or "")[:300]}
          for r in results if safe_public_url(r.get("url") or "")]
    return {"offer_id": offer["offer_id"], "evidence": ev,
            "summary": f"{len(ev)} independent pages mention this seller" if ev else "no independent mentions found"}


def find_comparables(card: dict) -> list[dict]:
    """Price-guide pages (aggregate asking/market prices). Explicitly NOT completed-sale history."""
    hosts = " OR ".join(f"site:{h}" for h in ("pricecharting.com", "tcgvisor.com", "doubleholo.com", "cardtrack.com"))
    results = keenable.search(f"{card_label(card)} price ({hosts})", max_results=6, snippet_max_length=400)
    return [{"url": r["url"], "title": r.get("title"), "snippet": r.get("snippet"),
             "acquired_at": r.get("acquired_at"), "kind": "price_guide_aggregate"} for r in results]
