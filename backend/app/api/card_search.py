"""Local card search (R-10, Riccardo): every English Pokémon card, searched in memory, no network.

Data: `backend/fixtures/cards_en.json.gz`, built by `scripts/build_card_db.py` from the public pokemontcg.io data files
(same card ids as the API). Identity only: no prices (research gets those through Keenable). Returns the same
`CardCandidate` shape as `integrations/catalog.py`, so callers and the C1 producer (`canonical.py`) don't change.

Query forms: "pik", "charizard ex", "Charizard ex 199/165", "Charizard ex #6", "Charmander (MEW) 4", "mew 151 charizard".
Ranking: exact name > name starts with query > a word starts with query > contains > all words as prefixes, then the
newest set first, then collector number.
"""
from __future__ import annotations

import gzip
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from ..integrations.catalog import parse_free_text

DB_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "cards_en.json.gz"


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def _num_key(n: str | None) -> tuple[int, str]:
    m = re.match(r"\d+", n or "")
    return (int(m.group()) if m else 10**6, n or "")


@lru_cache(maxsize=1)
def _db() -> dict | None:
    if not DB_PATH.exists():
        return None
    db = json.loads(gzip.decompress(DB_PATH.read_bytes()))
    sets = db["sets"]
    cards = []
    for cid, name, number, rarity, supertype, img in db["cards"]:
        sid = cid.rsplit("-", 1)[0]
        s = sets.get(sid, {})
        cards.append({
            "catalog_id": cid, "game": "pokemon", "name": name, "set_name": s.get("name"),
            "set_code": s.get("code") or sid, "collector_number": number, "printed_total": s.get("printed_total"),
            "rarity": rarity, "language": "en", "release_date": s.get("release_date"), "image_url": img,
            "reference_prices": [],
        })
    # set aliases: catalog id, printed code (MEW) and normalized name ("scarlet violet 151" / "151")
    set_alias: dict[str, set[str]] = {}
    for sid, s in sets.items():
        for a in {sid.lower(), (s.get("code") or "").lower(), norm(s.get("name"))} - {""}:
            set_alias.setdefault(a, set()).add(sid)
    return {"meta": db["_meta"], "cards": cards, "names": [norm(c["name"]) for c in cards],
            "set_of": [c["catalog_id"].rsplit("-", 1)[0] for c in cards], "by_id": {c["catalog_id"]: c for c in cards},
            "set_alias": set_alias}


def available() -> bool:
    return _db() is not None


def meta() -> dict:
    d = _db()
    return dict(d["meta"]) if d else {}


def get(card_id: str) -> dict | None:
    d = _db()
    return dict(d["by_id"][card_id]) if d and card_id in d["by_id"] else None


def _score(name: str, q: str, q_words: list[str]) -> int | None:
    if name == q:
        return 0
    if name.startswith(q + " "):  # "mew" -> "Mew ex" before "Mewtwo ex"
        return 1
    if name.startswith(q):
        return 2
    words = name.split()
    if any(w.startswith(q) for w in words):
        return 3
    if q in name:
        return 4
    if q_words and all(any(w.startswith(t) for w in words) for t in q_words):
        return 5
    return None


def _match(name_q: str, set_ids: set[str] | None, number: str | None, limit: int) -> list[dict]:
    d = _db()
    q = norm(name_q)
    if not q and not (set_ids and number):
        return []
    q_words = q.split()
    num = (number or "").lower().lstrip("0") or None
    hits = []
    for i, name in enumerate(d["names"]):
        if set_ids is not None and d["set_of"][i] not in set_ids:
            continue
        c = d["cards"][i]
        if num and (c["collector_number"] or "").lower().lstrip("0") != num:
            continue
        sc = _score(name, q, q_words) if q else 0
        if sc is not None:
            hits.append((sc, c))
    hits.sort(key=lambda h: (h[0], -int((h[1]["release_date"] or "0").replace("/", "") or 0),
                             _num_key(h[1]["collector_number"])))
    return [dict(c) for _, c in hits[:limit]]


def search(q: str, limit: int = 20) -> dict:
    """Free text -> {query: {name, number, set}, candidates: CardCandidate[]}."""
    d = _db()
    if d is None:
        raise RuntimeError("local card database missing: run scripts/build_card_db.py")
    parsed = parse_free_text(q)
    return {"query": parsed, "candidates": search_parts(parsed["name"], parsed["set"], parsed["number"], limit)}


def search_parts(name: str, set_hint: str | None = None, number: str | None = None, limit: int = 20) -> list[dict]:
    """Structured lookup (used by the deck parser): name + optional set (id, printed code or name) + number."""
    d = _db()
    set_ids = d["set_alias"].get(norm(set_hint)) if set_hint else None
    if set_hint and not set_ids:
        set_ids = None  # unknown set hint: ignore it rather than return nothing
    hits = _match(name, set_ids, number, limit)
    if hits or set_hint:
        return hits
    # "mew 151 charizard" / "charizard obf": a word that names a set, only if the full text matched nothing
    words = norm(name).split()
    for i, w in enumerate(words):
        if w in d["set_alias"] and len(words) > 1:
            hits = _match(" ".join(words[:i] + words[i + 1:]), d["set_alias"][w], number, limit)
            if hits:
                return hits
    return []
