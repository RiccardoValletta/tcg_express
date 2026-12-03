"""Card image cache (R-11, Riccardo): serve card art from our own disk, downloaded once on first use.

Source order: images.pokemontcg.io (the URL in the local card database), then TCGdex (`assets.tcgdex.net`, `low.webp`)
as fallback. Images are never committed to git (card art is © The Pokémon Company; the cache dir is gitignored):
they're fetched for display, like any card site. URLs are built only from our own card database, never from the
request, so the endpoint can't be used to fetch arbitrary URLs.

Cache dir: env `CARD_IMAGE_DIR` (default `backend/cache/card_images`). Prefetch: `scripts/prefetch_card_images.py`.
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

import httpx

from ..config import USER_AGENT
from . import card_search

CACHE_DIR = Path(os.environ.get("CARD_IMAGE_DIR") or Path(__file__).resolve().parents[2] / "cache" / "card_images")
TCGDEX = "https://api.tcgdex.net/v2/en"
ID_RE = re.compile(r"^[A-Za-z0-9.\-]{2,40}$")
EXT_TYPE = {".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg"}
MAX_BYTES = 5_000_000
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _http_get(url: str, timeout: float = 10.0) -> httpx.Response:
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True) as c:
        return c.get(url)


def cached_path(card_id: str) -> Path | None:
    for ext in EXT_TYPE:
        p = CACHE_DIR / f"{card_id}{ext}"
        if p.exists() and p.stat().st_size > 0:
            return p
    return None


# ---------- TCGdex fallback: our set (name + printed total) -> TCGdex set -> card image by collector number ----------
def _tcgdex_json(path: str, cache_name: str):
    f = CACHE_DIR / "_tcgdex" / cache_name
    if f.exists():
        return json.loads(f.read_text())
    r = _http_get(f"{TCGDEX}{path}")
    r.raise_for_status()
    data = r.json()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data))
    return data


def _strip(n: str | None) -> str:
    return (n or "").lower().lstrip("0") or "0"


def tcgdex_image_url(card: dict) -> str | None:
    all_sets = _tcgdex_json("/sets", "sets.json")
    name = card_search.norm(card.get("set_name"))
    sets = [s for s in all_sets if card_search.norm(s.get("name")) == name]
    if not sets:  # e.g. ours "Base" vs TCGdex "Base Set": one name contains the other and the printed total matches
        sets = [s for s in all_sets if (s.get("cardCount") or {}).get("official") == card.get("printed_total")
                and name and (name in card_search.norm(s.get("name")) or card_search.norm(s.get("name")) in name)]
    if len(sets) > 1:  # same name twice: prefer the one with the same printed total
        sets = [s for s in sets if (s.get("cardCount") or {}).get("official") == card.get("printed_total")] or sets
    for s in sets:
        detail = _tcgdex_json(f"/sets/{s['id']}", f"set_{s['id']}.json")
        for c in detail.get("cards") or []:
            if _strip(c.get("localId")) == _strip(card.get("collector_number")) and c.get("image"):
                return c["image"] + "/low.webp"
    return None


# ---------- download + cache ----------
def _download(url: str) -> tuple[bytes, str] | None:
    try:
        r = _http_get(url)
    except httpx.HTTPError:
        return None
    ctype = r.headers.get("content-type", "").split(";")[0].strip()
    if r.status_code != 200 or not ctype.startswith("image/") or not r.content or len(r.content) > MAX_BYTES:
        return None
    ext = {"image/png": ".png", "image/webp": ".webp", "image/jpeg": ".jpg"}.get(ctype)
    return (r.content, ext) if ext else None


def ensure(card_id: str) -> Path | None:
    """Local file for this card's image (downloads it on first use), or None if the card is unknown or no source has it."""
    if not ID_RE.match(card_id):
        return None
    hit = cached_path(card_id)
    if hit:
        return hit
    card = card_search.get(card_id)
    if card is None:
        return None
    with _locks_guard:
        lock = _locks.setdefault(card_id, threading.Lock())
    with lock:  # one download per card even if the page asks for it several times at once
        hit = cached_path(card_id)
        if hit:
            return hit
        got = _download(card["image_url"]) if card.get("image_url") else None
        if got is None:
            try:
                alt = tcgdex_image_url(card)
            except (httpx.HTTPError, ValueError, KeyError):
                alt = None
            got = _download(alt) if alt else None
        if got is None:
            return None
        data, ext = got
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        dest = CACHE_DIR / f"{card_id}{ext}"
        tmp = dest.with_suffix(dest.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(dest)  # atomic: a reader never sees half a file
        return dest
