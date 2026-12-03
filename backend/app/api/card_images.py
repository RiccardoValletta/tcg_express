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


# ---------- preload (R-11a): which images to cache ahead of time ----------
DEMO_IDS = ["sv3pt5-199", "sv3pt5-4", "sv3pt5-5", "sv3pt5-6", "sv3-125", "sv3-164", "sv3pt5-16", "sv3pt5-17",
            "sv3pt5-25", "sv3pt5-151"]
# There is no free popularity data, so "top" = newest cards + the chase rarities collectors look for (best tier first).
CHASE_TIERS = [
    {"Special Illustration Rare", "Hyper Rare", "Mega Hyper Rare", "Rare Secret", "Rare Rainbow", "Shiny Ultra Rare",
     "Gold Rare"},
    {"Illustration Rare", "Ultra Rare", "Rare Ultra", "Rare Shiny GX", "Amazing Rare", "Radiant Rare", "Rare Shining",
     "Trainer Gallery Rare Holo", "Classic Collection"},
]


def _newest_first(cards: list[dict]) -> list[dict]:
    return sorted(cards, key=lambda c: (-int((c.get("release_date") or "0").replace("/", "") or 0),
                                        c["catalog_id"].rsplit("-", 1)[0],
                                        card_search._num_key(c.get("collector_number"))))


def preload_ids(n: int = 1000, new_share: float = 0.8) -> list[str]:
    """Demo cards, then `new_share` of n from the newest sets, then the rest from the top chase rarities (newest first)."""
    d = card_search._db()
    if d is None or n <= 0:
        return []
    out: list[str] = [i for i in DEMO_IDS if i in d["by_id"]][:n]
    seen = set(out)
    newest = _newest_first(d["cards"])
    for c in newest:
        if len(out) >= max(len(DEMO_IDS), round(n * new_share)):
            break
        if c["catalog_id"] not in seen:
            out.append(c["catalog_id"]); seen.add(c["catalog_id"])
    for tier in CHASE_TIERS:
        for c in newest:
            if len(out) >= n:
                return out
            if c.get("rarity") in tier and c["catalog_id"] not in seen:
                out.append(c["catalog_id"]); seen.add(c["catalog_id"])
    return out


def prefetch(ids: list[str], workers: int = 16, log=None) -> dict:
    """Cache these images (already cached ones are skipped). Returns {requested, fetched, failed, seconds}."""
    import time
    from concurrent.futures import ThreadPoolExecutor
    todo = [i for i in ids if cached_path(i) is None]
    t0, ok, failed = time.time(), 0, []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for cid, path in zip(todo, pool.map(ensure, todo)):
            if path:
                ok += 1
            else:
                failed.append(cid)
    res = {"requested": len(ids), "already_cached": len(ids) - len(todo), "fetched": ok, "failed": len(failed),
           "seconds": round(time.time() - t0, 1)}
    if log:
        log(f"card image preload: {res}" + (f" e.g. failed {failed[:5]}" if failed else ""))
    return res


def start_background_preload(n: int) -> threading.Thread | None:
    """Called on app start: preload in a daemon thread so the app is usable immediately. n <= 0 disables it."""
    if n <= 0 or not card_search.available():
        return None
    import logging
    log = logging.getLogger("uvicorn.error").info

    def run():
        try:
            prefetch(preload_ids(n), log=log)
        except Exception as e:  # noqa: BLE001  (never crash the app because of a cache warm-up)
            log(f"card image preload stopped: {type(e).__name__}: {e}")
    t = threading.Thread(target=run, name="card-image-preload", daemon=True)
    t.start()
    return t
