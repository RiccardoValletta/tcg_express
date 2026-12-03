#!/usr/bin/env python3
"""Fill the card image cache before a demo (R-11), so card art loads from our own disk.

    python3 scripts/prefetch_card_images.py --demo                    # the demo + beginner deck cards
    python3 scripts/prefetch_card_images.py --top 1000                # what the app preloads on start (R-11a)
    python3 scripts/prefetch_card_images.py --series "Scarlet & Violet" "Mega Evolution"
    python3 scripts/prefetch_card_images.py --sets sv3pt5 sv3          # by set id
    python3 scripts/prefetch_card_images.py --all                     # every card (~20.8k images, ~3.5 GB)

Already cached images are skipped; safe to stop and re-run. Cache dir: env CARD_IMAGE_DIR (default backend/cache/card_images).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.api import card_images, card_search  # noqa: E402

DEMO = card_images.DEMO_IDS


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--demo", action="store_true")
    g.add_argument("--top", type=int, help="demo cards, then 80%% newest sets, 20%% top chase rarities")
    g.add_argument("--series", nargs="+")
    g.add_argument("--sets", nargs="+")
    g.add_argument("--all", action="store_true")
    ap.add_argument("--workers", type=int, default=16)
    a = ap.parse_args()

    db = card_search._db()
    if db is None:
        print("local card database missing: run scripts/build_card_db.py", file=sys.stderr)
        return 1
    if a.demo:
        ids = DEMO
    elif a.top:
        ids = card_images.preload_ids(a.top)
    else:
        import gzip
        import json
        sets = json.loads(gzip.decompress(card_search.DB_PATH.read_bytes()))["sets"]
        if a.all:
            keep = set(sets)
        elif a.sets:
            keep = set(a.sets)
        else:
            keep = {sid for sid, s in sets.items() if s.get("series") in set(a.series)}
        ids = [c["catalog_id"] for c in db["cards"] if c["catalog_id"].rsplit("-", 1)[0] in keep]
    print(f"{len(ids)} cards -> {card_images.CACHE_DIR}")
    card_images.prefetch(ids, workers=a.workers, log=print)
    return 0


if __name__ == "__main__":
    sys.exit(main())
