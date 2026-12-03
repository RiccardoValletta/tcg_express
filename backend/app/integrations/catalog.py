"""Pokémon TCG catalog adapter (owner: Bassel): card identity resolution via api.pokemontcg.io v2.

Verified 2026-12-03: GET https://api.pokemontcg.io/v2/cards?q=name:"charizard ex" number:199 works keyless.
Each card carries aggregate TCGplayer/Cardmarket price stats. These are *reference prices* (free preliminary
signal), never individual listings and never transaction history.
"""
from __future__ import annotations

import re
import time
from typing import Any

import httpx

from ..config import USER_AGENT, settings

BASE = "https://api.pokemontcg.io/v2"


def _q_escape(s: str) -> str:
    return s.replace('"', "").strip()


def build_query(name: str, set_hint: str | None = None, number: str | None = None) -> str:
    parts = [f'name:"{_q_escape(name)}"']
    if number:
        parts.append(f"number:{_q_escape(number.split('/')[0])}")
    if set_hint:
        h = _q_escape(set_hint)
        parts.append(f'(set.id:{h.lower()} OR set.ptcgoCode:{h.upper()} OR set.name:"{h}")')
    return " ".join(parts)


def parse_free_text(q: str) -> dict[str, str | None]:
    """'Charizard ex 199/165' -> name='Charizard ex', number='199'; '(MEW) 199' set hints are picked up too."""
    q = q.strip()
    number = None
    m = re.search(r"#?\b(\d{1,3}[a-z]?)(?:\s*/\s*\d{1,3})?\s*$", q, re.I)
    if m:
        number, q = m.group(1), q[: m.start()].strip()
    set_hint = None
    m = re.search(r"\(([A-Za-z0-9.\-]{2,10})\)\s*$", q)
    if m:
        set_hint, q = m.group(1), q[: m.start()].strip()
    return {"name": q, "number": number, "set": set_hint}


def _to_candidate(c: dict[str, Any]) -> dict[str, Any]:
    s = c.get("set") or {}
    tcg = (c.get("tcgplayer") or {})
    cm = (c.get("cardmarket") or {})
    ref = []
    for variant, p in (tcg.get("prices") or {}).items():
        if p.get("market") is not None:
            ref.append({"source": "tcgplayer_aggregate", "variant": variant, "currency": "USD",
                        "market_minor": round(p["market"] * 100),
                        "low_minor": round(p["low"] * 100) if p.get("low") is not None else None,
                        "updated_at": tcg.get("updatedAt"), "url": tcg.get("url")})
    cmp_ = cm.get("prices") or {}
    if cmp_.get("trendPrice") is not None:
        ref.append({"source": "cardmarket_aggregate", "variant": "trend", "currency": "EUR",
                    "market_minor": round(cmp_["trendPrice"] * 100),
                    "low_minor": round(cmp_["lowPrice"] * 100) if cmp_.get("lowPrice") is not None else None,
                    "updated_at": cm.get("updatedAt"), "url": cm.get("url")})
    return {
        "catalog_id": c["id"],
        "game": "pokemon",
        "name": c.get("name"),
        "set_name": s.get("name"),
        "set_code": s.get("ptcgoCode") or s.get("id"),
        "collector_number": c.get("number"),
        "printed_total": s.get("printedTotal"),
        "rarity": c.get("rarity"),
        "language": "en",
        "release_date": s.get("releaseDate"),
        "image_url": (c.get("images") or {}).get("small"),
        "reference_prices": ref,
    }


def _get(path: str, params: dict | None = None) -> dict:
    """GET with retries: the API intermittently answers 500 (observed 2026-12-03). Fallback idea: api.tcgdex.net."""
    last: Exception | None = None
    headers = {"User-Agent": USER_AGENT}
    if settings.pokemontcg_api_key:  # R-12: optional free key -> higher rate limits; keyless otherwise
        headers["X-Api-Key"] = settings.pokemontcg_api_key
    with httpx.Client(headers=headers, timeout=settings.http_timeout_s) as c:
        for attempt in range(6):
            try:
                r = c.get(f"{BASE}{path}", params=params)
                if r.status_code < 500 and r.status_code != 429:
                    r.raise_for_status()
                    return r.json()
                last = httpx.HTTPStatusError(f"catalog {r.status_code}", request=r.request, response=r)
            except httpx.TransportError as e:
                last = e
            time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(f"catalog unavailable: {last}")


def search_cards(name: str, set_hint: str | None = None, number: str | None = None, limit: int = 10) -> list[dict]:
    params = {"q": build_query(name, set_hint, number), "pageSize": str(limit), "orderBy": "-set.releaseDate"}
    data = _get("/cards", params).get("data", [])
    if not data and set_hint:  # e.g. 151 has no ptcgoCode, so "(MEW)" matches nothing: retry without the set
        params["q"] = build_query(name, None, number)
        data = _get("/cards", params).get("data", [])
    return [_to_candidate(x) for x in data]


def get_card(catalog_id: str) -> dict:
    return _to_candidate(_get(f"/cards/{catalog_id}")["data"])
