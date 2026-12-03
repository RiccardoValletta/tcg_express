#!/usr/bin/env python3
"""Fill the card image cache before a demo (R-11), so card art loads from our own disk.

    python3 scripts/prefetch_card_images.py --demo                    # the demo + beginner deck cards
    python3 scripts/prefetch_card_images.py --series "Scarlet & Violet" "Mega Evolution"
    python3 scripts/prefetch_card_images.py --sets sv3pt5 sv3          # by set id
    python3 scripts/prefetch_card_images.py --all                     # every card (~20.8k images, ~3.5 GB)

Already cached images are skipped; safe to stop and re-run. Cache dir: env CARD_IMAGE_DIR (default backend/cache/card_images).
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.api import card_images, card_search  # noqa: E402

DEMO = ["sv3pt5-199", "sv3pt5-4", "sv3pt5-5", "sv3pt5-6", "sv3-125", "sv3-164", "sv3pt5-16", "sv3pt5-17",
        "sv3pt5-25", "sv3pt5-151"]


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--demo", action="store_true")
    g.add_argument("--series", nargs="+")
    g.add_argument("--sets", nargs="+")
    g.add_argument("--all", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()

    db = card_search._db()
    if db is None:
        print("local card database missing: run scripts/build_card_db.py", file=sys.stderr)
        return 1
    if a.demo:
        ids = DEMO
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
    todo = [i for i in ids if card_images.cached_path(i) is None]
    print(f"{len(ids)} cards, {len(ids) - len(todo)} already cached, fetching {len(todo)} -> {card_images.CACHE_DIR}")
    t0, ok, failed = time.time(), 0, []
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        for n, (cid, path) in enumerate(zip(todo, pool.map(card_images.ensure, todo)), 1):
            if path:
                ok += 1
            else:
                failed.append(cid)
            if n % 200 == 0:
                print(f"  {n}/{len(todo)} ({time.time() - t0:.0f}s)")
    print(f"done: {ok} fetched, {len(failed)} without an image in {time.time() - t0:.0f}s"
          + (f" (e.g. {', '.join(failed[:5])})" if failed else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
