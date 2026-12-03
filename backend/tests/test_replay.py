"""B-10a: labeled replay of a captured live run (owner: Bassel). Capture: `python -m app.agent.capture_replay`."""
import json
import uuid
from pathlib import Path

import pytest

from app.agent import runner

REAL_REPLAY = Path(__file__).resolve().parents[1] / "fixtures" / "replay_deck.json"
H = lambda user: {"X-Demo-User": user}  # noqa: E731


def test_replay_wins_over_demo_fixtures_for_its_cards(monkeypatch, tmp_path):
    demo = json.loads(runner.FIXTURES.read_text(encoding="utf-8"))["cards"]
    card = dict(demo["sv3pt5-4"]["card"], name="Charmander (replayed)")
    rp = tmp_path / "replay.json"
    rp.write_text(json.dumps({"_meta": {"kind": "replay", "captured_at": "2026-12-03T12:00:00Z"}, "cards": {
        "sv3pt5-4": {"card": card, "search": {"ebay": [], "shops": []}, "extractions": {}, "sellers": {},
                     "comparables": []},
        "sv3pt5-5": {"card": None, "search": {}, "extractions": {}, "sellers": {}, "comparables": []},  # incomplete
    }}), encoding="utf-8")
    monkeypatch.setattr(runner, "REPLAY", rp)
    fx = runner._fixtures()
    assert fx["sv3pt5-4"]["card"]["name"] == "Charmander (replayed)"   # replay wins
    assert fx["sv3pt5-5"] == demo["sv3pt5-5"]                          # incomplete entry ignored
    assert fx["sv3pt5-199"] == demo["sv3pt5-199"]                      # uncovered card keeps the demo fixture
    assert runner.replay_meta()["kind"] == "replay"


@pytest.mark.skipif(not REAL_REPLAY.exists(), reason="no captured replay in this checkout")
@pytest.mark.parametrize("run_name", ["deck", "card"])
def test_committed_replay_reproduces_the_live_run_and_is_labeled(client, grant_credits, monkeypatch, run_name):
    monkeypatch.setattr(runner, "REPLAY", REAL_REPLAY)
    data = json.loads(REAL_REPLAY.read_text(encoding="utf-8"))
    assert data["_meta"]["kind"] == "replay"
    run = next(r for r in data["_meta"]["runs"] if r["name"] == run_name)
    assert run["metrics"]["mocked_steps"] == 0 and run["metrics"]["live_steps"] > 0  # captured fully live
    user = f"replay-{run_name}"
    grant_credits(user, 100, f"g-{user}")
    r = client.post("/v1/research", headers=H(user), json={
        "mode": run["mode"], "items": run["items"], "max_credits": run["budget"],
        "constraints": run["constraints"], "idempotency_key": uuid.uuid4().hex})
    j = client.get(f"/v1/research/{r.json()['job_id']}", headers=H(user)).json()
    got = [f"{e['action']} {e['status']} {e['message'][:120]}" for e in j["events"]]
    assert got == run["events"]                                 # same steps as the live capture
    rep = j["report"]
    assert rep["data_label"] == "fixture" and rep["metrics"]["live_steps"] == 0  # never presented as live
    data_steps = ("resolve_card", "search_listings", "extract_listing", "investigate_seller", "find_comparables")
    assert all(e["mocked"] for e in j["events"] if e["action"] in data_steps and e["status"] == "done")
    assert any(l.startswith("Replay: offers were recorded from a live Keenable run") for l in rep["limitations"])
