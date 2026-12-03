#!/usr/bin/env python3
"""Build the local card database (R-10) from the public pokemontcg.io data files.

    python3 scripts/build_card_db.py            # -> backend/fixtures/cards_en.json.gz

Source: https://github.com/PokemonTCG/pokemon-tcg-data (the data behind api.pokemontcg.io; the API is scheduled to go
offline on 2027-03-01, the JSON files stay available). Card ids are the same as the API's, so nothing downstream changes.
We keep identity fields only (name, set, number, rarity, image link): prices come from research (Keenable), never from here.
Images are not copied: we keep the link to the official image server.
"""
from __future__ import annotations

import gzip
import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

RAW = "https://raw.githubusercontent.com/PokemonTCG/pokemon-tcg-data/master"
OUT = Path(__file__).resolve().parents[1] / "backend" / "fixtures" / "cards_en.json.gz"
UA = {"User-Agent": "CardScout-hackathon/0.1"}


def get(path: str):
    with urllib.request.urlopen(urllib.request.Request(f"{RAW}/{path}", headers=UA), timeout=60) as r:
        return json.loads(r.read())


def main() -> int:
    sets = get("sets/en.json")

    def cards_of(s):
        try:
            return s["id"], get(f"cards/en/{s['id']}.json")
        except Exception as e:  # noqa: BLE001
            print(f"  skip {s['id']}: {e}", file=sys.stderr)
            return s["id"], []

    with ThreadPoolExecutor(max_workers=8) as pool:
        by_set = dict(pool.map(cards_of, sets))

    out_sets = {s["id"]: {"name": s["name"], "code": s.get("ptcgoCode"), "series": s.get("series"),
                          "printed_total": s.get("printedTotal"), "release_date": s.get("releaseDate")} for s in sets}
    # compact rows: [id, name, number, rarity, supertype, small image url]; set id = everything before the last "-"
    rows = [[c["id"], c["name"], c.get("number"), c.get("rarity"), c.get("supertype"), (c.get("images") or {}).get("small")]
            for sid in out_sets for c in by_set.get(sid, [])]
    db = {"_meta": {"source": "github.com/PokemonTCG/pokemon-tcg-data (master)", "kind": "catalog_snapshot",
                    "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "cards": len(rows), "sets": len(out_sets),
                    "fields": ["card_id", "name", "number", "rarity", "supertype", "image_url"],
                    "note": "identity only, no prices; images are links to images.pokemontcg.io"},
          "sets": out_sets, "cards": rows}
    OUT.write_bytes(gzip.compress(json.dumps(db, separators=(",", ":"), ensure_ascii=False).encode(), mtime=0))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB): {len(rows)} cards, {len(out_sets)} sets")
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
