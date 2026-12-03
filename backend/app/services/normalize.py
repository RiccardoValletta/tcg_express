"""Offer normalization, exact card matching, dedup and URL safety (owner: Bassel).

An Offer is a plain dict (contract in docs/contracts.md):
{offer_id, card_id, source, seller_key, seller_name, url, external_id, price_minor, currency,
 shipping_minor (None = unknown), shipping_scope (per_item|per_order|unknown), quantity (None = unknown),
 condition, grade, language, observed_at, match_confidence, seller_reputation, caveats, evidence, mocked}
"""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit, urlunsplit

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
