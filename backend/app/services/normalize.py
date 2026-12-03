"""Offer normalization, exact card matching, dedup and URL safety (owner: Bassel).

An Offer is a plain dict (contract in docs/contracts.md):
{offer_id, card_id, source, seller_key, seller_name, url, external_id, price_minor, currency,
 shipping_minor (None = unknown), shipping_scope (per_item|per_order|unknown), quantity (None = unknown),
 condition, grade, language, observed_at, match_confidence, seller_reputation, caveats, evidence, mocked}
"""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import unquote, urlsplit, urlunsplit

BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", "localhost")


def safe_public_url(url: str) -> bool:
    """https/http only, public hostname (no IP literals, no localhost/internal names)."""
    try:
        p = urlsplit(url)
    except ValueError:
        return False
    if p.scheme not in ("https", "http") or not p.hostname or p.username or p.password:
        return False
    host = p.hostname.lower()
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    if host.endswith(BLOCKED_HOST_SUFFIXES) or "." not in host:
        return False
    return True


def source_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    if host.startswith("ebay.") or ".ebay." in host:
        return "ebay"
    return host


def external_id_of(url: str) -> str:
    p = urlsplit(url)
    host = (p.hostname or "").lower().removeprefix("www.")
    if m := re.search(r"/itm/(?:[^/]+/)?(\d{9,})", p.path):
        return f"ebay:{m.group(1)}"
    return urlunsplit(("https", host, p.path.rstrip("/").lower(), "", ""))


def _norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower().replace("é", "e")).strip()


_LANG_NAMES = {"english": "en", "japanese": "ja", "korean": "ko", "chinese": "zh", "german": "de", "french": "fr",
               "italian": "it", "spanish": "es", "portuguese": "pt"}


def _lang(v: str | None) -> str | None:
    v = (v or "").strip().lower()
    return _LANG_NAMES.get(v, v[:2]) if v else None


def match_card(card: dict, ex: dict) -> tuple[float, list[str]]:
    """Exact-identity confidence in [0,1] + reasons. Collector number mismatch => 0 (different printing)."""
    reasons: list[str] = []
    # Language is part of identity: e.g. Japanese 151 (SV2a) shares names and the /165 total with English 151.
    want_lang = _lang(card.get("language")) or "en"
    got_lang = _lang(ex.get("language"))
    text = f"{ex.get('card_name') or ''} {ex.get('set_name') or ''}".lower()
    if (got_lang and got_lang != want_lang) or (want_lang != "ja" and ("japanese" in text or "sv2a" in text)):
        return 0.0, ["language_mismatch"]
    want_num = (card.get("collector_number") or "").lstrip("0").lower()
    got_num_raw = (ex.get("collector_number") or "")
    got_num = got_num_raw.split("/")[0].strip().lstrip("#").lstrip("0").lower()
    if want_num and got_num and want_num != got_num:
        return 0.0, ["collector_number_mismatch"]
    score = 0.0
    if _norm(card.get("name")) and _norm(card.get("name")) in _norm(ex.get("card_name")):
        score += 0.4
    else:
        reasons.append("name_unconfirmed")
    if want_num and got_num == want_num:
        score += 0.4
        total = got_num_raw.split("/")[1].strip() if "/" in got_num_raw else None
        if total and card.get("printed_total") and str(card["printed_total"]) != total.lstrip("0"):
            return 0.0, ["printed_total_mismatch"]
    else:
        reasons.append("number_unconfirmed")
    if _norm(card.get("set_name")) and _norm(card.get("set_name")) in _norm(ex.get("set_name")):
        score += 0.2
    else:
        reasons.append("set_unconfirmed")
    return round(score, 2), reasons


def dedupe(offers: list[dict]) -> list[dict]:
    """Keep one offer per (source, external_id): the most recently observed."""
    best: dict[tuple, dict] = {}
    for o in offers:
        k = (o["source"], o["external_id"])
        if k not in best or (o.get("observed_at") or "") > (best[k].get("observed_at") or ""):
            best[k] = o
    return list(best.values())


def landed_unit_cost(o: dict, shipping_estimate_minor: int | None = None) -> int | None:
    """Price + per-item shipping for ranking a single unit. Unknown shipping -> estimate or None (never 0)."""
    if o.get("price_minor") is None:
        return None
    ship = o.get("shipping_minor")
    if ship is None:
        if shipping_estimate_minor is None:
            return None
        ship = shipping_estimate_minor
    return o["price_minor"] + ship


# ---------------------------------------------------------------- C2 research numbers (B-06, B-07)
# Inputs are C2 `Listing` dicts (contracts.Listing) for ONE card. Rules: contracts/README.md → C2 (D-15).
MIN_MATCH = 0.6
OUTLIER_LOW, OUTLIER_HIGH = 0.3, 3.0  # × reference price: outside = suspected wrong item
MEDIAN_MIN_LISTINGS = 3  # no catalog reference: the median of at least this many listings is the reference
MEDIAN_LOW_SIDE_MIN_MINOR = 500  # below a $5 median, honest listings of the same common often differ 3-4x
                                 # (bulk vs single): only the high side (> 3x) is checked there


def _exclusion(li: dict, currency: str, conditions: list[str] | None, reference_minor: int | None,
               low_side: bool = True) -> str | None:
    """Why a listing is not comparable (None = it qualifies). Same filter for the average and the best listing."""
    if li.get("unit_price_minor") is None:
        return "no_price"
    if (li.get("currency") or "").upper() != currency.upper():
        return "other_currency"
    if li.get("match_confidence", 0) < MIN_MATCH:
        return "identity_unconfirmed"
    if li.get("availability") == "out_of_stock" or li.get("quantity_available") == 0:
        return "sold_out"
    if conditions and li.get("condition") is not None and li["condition"] not in conditions:
        return "condition_not_allowed"
    if reference_minor and (li["unit_price_minor"] > OUTLIER_HIGH * reference_minor
                            or (low_side and li["unit_price_minor"] < OUTLIER_LOW * reference_minor)):
        return "price_outlier"
    return None


def effective_reference(listings: list[dict], currency: str, conditions: list[str] | None,
                        reference_minor: int | None) -> tuple[int | None, str | None]:
    """The price the 0.3×/3× outlier check compares against -> (reference, basis).

    The catalog reference when there is one ("catalog"). Without it, the MEDIAN of the listings that pass every other
    filter ("median"), when there are at least MEDIAN_MIN_LISTINGS of them: one extreme asking price can't move a
    median, so it can't hide itself, unlike a mean or a standard-deviation cutoff with 3-5 listings. Else (None, None):
    no outlier check, and the caller says so."""
    if reference_minor:
        return reference_minor, "catalog"
    prices = sorted(li["unit_price_minor"] for li in listings if _exclusion(li, currency, conditions, None) is None)
    n = len(prices)
    if n < MEDIAN_MIN_LISTINGS:
        return None, None
    mid = n // 2
    median = prices[mid] if n % 2 else (prices[mid - 1] + prices[mid] + 1) // 2
    # cheap cards: a 3-4x spread between honest listings is normal, so a low cutoff would drop genuine offers
    # (live Charmander: 23c, 99c, $1.00 -> the real 23c listing). Keep only the high side (inflated averages).
    return median, ("median" if median >= MEDIAN_LOW_SIDE_MIN_MINOR else "median_high_only")


def low_side_check(basis: str | None) -> bool:
    """Whether the 0.3x low cutoff applies for this reference basis (see effective_reference)."""
    return basis != "median_high_only"


_NOTES = {
    "other_currency": "{n} listing(s) in another currency left out (no currency conversion).",
    "identity_unconfirmed": "{n} listing(s) left out: not clearly this exact card.",
    "sold_out": "{n} sold-out listing(s) left out.",
    "condition_not_allowed": "{n} listing(s) in a condition you didn't select left out.",
    "price_outlier": "{n} listing(s) priced far from the catalog reference left out as suspected wrong items "
                     "(still listed, not used for the average or the best offer).",
    "no_price": "{n} listing(s) without a confirmed price left out.",
}
_MEDIAN_OUTLIER_NOTE = ("{n} listing(s) priced far from the median of the listings found (no catalog reference) left out as "
                        "suspected wrong items (still listed, not used for the average or the best offer).")


def average_asking_price(listings: list[dict], currency: str, conditions: list[str] | None = None,
                         reference_minor: int | None = None) -> dict:
    """B-06: arithmetic mean of comparable listings' unit ASKING prices (not a market or sold value).

    Returns the C2 `Research` number fields: average_asking_price_minor (null when n=0), comparable_listing_count,
    excluded_listing_count, conditions_included, notes. Unknown condition counts as comparable and is noted.
    """
    reference_minor, basis = effective_reference(listings, currency, conditions, reference_minor)
    low = low_side_check(basis)
    reasons: dict[str, int] = {}
    comparable = []
    for li in listings:
        why = _exclusion(li, currency, conditions, reference_minor, low)
        if why:
            reasons[why] = reasons.get(why, 0) + 1
        else:
            comparable.append(li)
    n = len(comparable)
    total = sum(li["unit_price_minor"] for li in comparable)
    notes = [(_MEDIAN_OUTLIER_NOTE if k == "price_outlier" and basis in ("median", "median_high_only") else _NOTES[k]).format(n=v)
             for k, v in sorted(reasons.items())]
    unknown_cond = sum(1 for li in comparable if li.get("condition") is None)
    if unknown_cond:
        notes.append(f"{unknown_cond} of {n} listing(s) in the average don't state a condition.")
    if n:
        notes.append("Average of asking prices on listing pages, not completed sales.")
    return {
        "average_asking_price_minor": (2 * total + n) // (2 * n) if n else None,  # round half up, integer cents
        "comparable_listing_count": n,
        "excluded_listing_count": len(listings) - n,
        "conditions_included": sorted({li["condition"] for li in comparable if li.get("condition")}),
        "notes": notes,
    }


def best_qualifying_listing(listings: list[dict], quantity: int, currency: str, conditions: list[str] | None = None,
                            reference_minor: int | None = None) -> tuple[dict | None, bool | None]:
    """B-07: lowest unit price (shipping kept separate) among qualifying listings whose KNOWN stock covers
    `quantity`; else the lowest qualifying overall with covers=False. (None, None) when nothing qualifies.
    Ties: known shipping first, then lower shipping, then listing_id (deterministic)."""
    reference_minor, basis = effective_reference(listings, currency, conditions, reference_minor)
    low = low_side_check(basis)
    ok = [li for li in listings if _exclusion(li, currency, conditions, reference_minor, low) is None]
    if not ok:
        return None, None

    def key(li: dict) -> tuple:
        ship = li.get("shipping_minor")
        return (li["unit_price_minor"], ship is None, ship or 0, li.get("listing_id") or "")

    covering = [li for li in ok if li.get("quantity_available") is not None and li["quantity_available"] >= quantity]
    if covering:
        return min(covering, key=key), True
    return min(ok, key=key), False


# ---------------------------------------------------------------- image identity check
_CATALOG_IMG = re.compile(r"images\.pokemontcg\.io/([a-z0-9]+)/([0-9]+[a-z]?)(?:_hires)?\.(?:png|jpg|webp)", re.I)


def image_identity_conflict(card: dict, page_text: str) -> str | None:
    """A listing page whose product image is the catalog image of ANOTHER card in the same set (e.g. the title says
    199/165 but the image is sv3pt5/6) can't be trusted to sell this card. Returns the other card's image id
    ("sv3pt5/6") or None. Pages that also show this card's own image (browse grids, related cards) are fine."""
    cid = card.get("catalog_id") or ""
    num = (card.get("collector_number") or "").lower()
    if not num or not cid.endswith(f"-{num}"):
        return None
    set_id = cid[: -len(num) - 1].lower()
    refs = {(s.lower(), n.lower()) for s, n in _CATALOG_IMG.findall(unquote(page_text or ""))}
    same_set = {n for s, n in refs if s == set_id}
    if not same_set or num in same_set:
        return None
    return f"{set_id}/{sorted(same_set)[0]}"


# ---------------------------------------------------------------- search candidate topic check
def _words(text: str) -> str:
    t = unquote(text or "").lower().replace("'", "").replace("’", "")
    return " " + re.sub(r"[^a-z0-9]+", " ", t) + " "


def candidate_topic_problem(card: dict, cand: dict) -> str | None:
    """Cheap, deterministic pre-check before a search result is fetched (no token spent on it): the result's title,
    snippet or URL must name this card (all name words, whole words) AND show its collector number or set name.
    Catches off-topic pages (a hotel for a card named like a place), other cards (Pidgeotto 017 for Pidgey 016) and
    catch-all listings ("Choose your card!"). Returns a reason or None."""
    text = _words(" ".join([cand.get("title") or "", cand.get("snippet") or "", cand.get("url") or ""]))
    name = [w for w in _words(card.get("name") or "").split() if w]
    if not name or any(f" {w} " not in text for w in name):
        return "off_topic_name"
    num = (card.get("collector_number") or "").lstrip("0").lower()
    if num and re.search(rf"(?<![0-9a-z])0*{re.escape(num)}(?![0-9a-z])", text):
        return None
    set_words = [w for w in _words(card.get("set_name") or "").split() if w]
    if set_words and all(f" {w} " in text for w in set_words):
        return None
    return "off_topic_number"
