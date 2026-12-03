"""Capture a labeled replay of a LIVE research run (owner: Bassel, task B-10a).

    cd backend && python -m app.agent.capture_replay            # demo deck + demo card -> fixtures/replay_deck.json

Runs real research jobs (Keenable + Claude, USE_MOCKS=false) in-process against a throwaway SQLite DB and records
what each tool returned: the catalog card, both searches, the page text + raw extraction per URL, seller
investigations and comparables. The result has the same shape as demo_fixtures.json (`cards[catalog_id]`), so the
runner can replay it offline; the policy is deterministic, so a replay takes the same steps as the capture.
Replayed output is always labeled `mocked`/`fixture` by the runner: a replay is recorded evidence, never live.
Refuses to write unless every captured step was live (0 mocked steps).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
OUT = BACKEND / "fixtures" / "replay_deck.json"
PAGE_CHARS = 30000  # llm.extract_listing only reads this much of a page
JOBS = [
    {"name": "deck", "mode": "deck", "budget": 40,
     "items": [{"catalog_id": "sv3pt5-4", "quantity": 4}, {"catalog_id": "sv3pt5-5", "quantity": 3},
               {"catalog_id": "sv3pt5-6", "quantity": 2}],
     "constraints": {"currency": "USD", "shipping_unknown": "estimate", "shipping_estimate_minor": 499}},
    {"name": "card", "mode": "card", "budget": 12,
     "items": [{"catalog_id": "sv3pt5-199", "quantity": 1}], "constraints": {"currency": "USD"}},
]


def _setup_env() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="cardscout-capture-"))
    os.environ.update({"USE_MOCKS": "false", "PAY_PER_REPORT": "false", "SIGNUP_BONUS_CREDITS": "200",
                       "DATABASE_URL": f"sqlite:///{tmp.as_posix()}/capture.db"})


def capture(jobs: list[dict]) -> dict:
    _setup_env()
    sys.path.insert(0, str(BACKEND))
    from fastapi.testclient import TestClient

    from app.agent import runner, tools
    from app.main import app

    cards: dict[str, dict] = {}
    current: dict[str, str | None] = {"card": None}

    def slot(cid: str) -> dict:
        return cards.setdefault(cid, {"card": None, "search": {}, "extractions": {}, "sellers": {}, "comparables": []})

    orig = {n: getattr(tools, n) for n in ("resolve_card", "search_listings", "investigate_seller", "find_comparables")}
    orig_extract = tools.llm.extract_listing

    def resolve_card(cid):
        card = orig["resolve_card"](cid)
        slot(cid)["card"] = card
        return card

    def search_listings(card, variant):
        res = orig["search_listings"](card, variant)
        slot(card["catalog_id"])["search"][variant] = res
        current["card"] = card["catalog_id"]
        return res

    def extract(page_text, url, card_hint):
        ex = orig_extract(page_text, url, card_hint)
        cid = current["card"]
        slot(cid)["extractions"][url] = {"ex": {k: v for k, v in ex.items() if not k.startswith("_")},
                                         "page_text": page_text[:PAGE_CHARS]}
        return ex

    def extract_listing(card, candidate):
        current["card"] = card["catalog_id"]
        return orig_extract_listing(card, candidate)

    def investigate_seller(offer):
        res = orig["investigate_seller"](offer)
        slot(offer["card_id"])["sellers"][offer["offer_id"]] = res
        return res

    def find_comparables(card):
        res = orig["find_comparables"](card)
        slot(card["catalog_id"])["comparables"] = res
        return res

    orig_extract_listing = tools.extract_listing
    tools.resolve_card, tools.search_listings = resolve_card, search_listings
    tools.investigate_seller, tools.find_comparables = investigate_seller, find_comparables
    tools.extract_listing, tools.llm.extract_listing = extract_listing, extract
    runner.submit = lambda job_id, sf=None: runner.run_job(job_id, sf)  # synchronous

    runs = []
    hdr = {"X-Demo-User": "replay-capture"}
    with TestClient(app) as c:
        for job in jobs:
            t0 = time.time()
            r = c.post("/v1/research", headers=hdr, json={
                "mode": job["mode"], "items": job["items"], "max_credits": job["budget"],
                "constraints": job["constraints"], "idempotency_key": f"capture-{job['name']}-{int(t0)}"})
            r.raise_for_status()
            jid = r.json()["job_id"]
            j = c.get(f"/v1/research/{jid}", headers=hdr).json()
            m = j["report"]["metrics"]
            print(f"[capture] {job['name']}: {j['status']} stop={j['stop_reason']} actions={m['actions']} "
                  f"live={m['live_steps']} mocked={m['mocked_steps']} ({time.time() - t0:.0f}s)")
            if (j["status"] != "succeeded" or m["mocked_steps"] or j["report"]["data_label"] != "live"
                    or any(e["mocked"] for e in j["events"])):  # incl. a catalog fallback in resolve_card
                raise SystemExit(f"[capture] {job['name']} was not a clean live run; nothing written")
            runs.append({"name": job["name"], "job_id": jid, "mode": job["mode"], "items": job["items"],
                         "constraints": job["constraints"], "budget": job["budget"], "stop_reason": j["stop_reason"],
                         "metrics": m, "events": [f"{e['action']} {e['status']} {e['message'][:120]}"
                                                  for e in j["events"]]})
    for cid, v in cards.items():
        v["search"].setdefault("ebay", [])
        v["search"].setdefault("shops", [])
    captured_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"_meta": {"kind": "replay", "captured_at": captured_at,
                      "label": f"REPLAY of a live Keenable + Claude run captured {captured_at}: recorded evidence, "
                               "not live prices",
                      "how": "python -m app.agent.capture_replay (backend/app/agent/capture_replay.py)",
                      "runs": runs},
            "cards": cards}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--only", choices=[j["name"] for j in JOBS], help="capture just one of the demo jobs")
    a = ap.parse_args()
    data = capture([j for j in JOBS if not a.only or j["name"] == a.only])
    if a.only and a.out.exists():  # re-capture one job: keep the other job's cards and run from the existing file
        prev = json.loads(a.out.read_text(encoding="utf-8"))
        data["cards"] = {**prev.get("cards", {}), **data["cards"]}
        data["_meta"]["runs"] = [r for r in prev.get("_meta", {}).get("runs", []) if r["name"] != a.only]             + data["_meta"]["runs"]
        data["_meta"]["captured_at_per_run"] = {**prev.get("_meta", {}).get("captured_at_per_run", {}),
                                                a.only: data["_meta"]["captured_at"]}
    a.out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[capture] wrote {a.out} ({a.out.stat().st_size // 1024} KB, cards: {', '.join(data['cards'])})")


if __name__ == "__main__":
    main()
