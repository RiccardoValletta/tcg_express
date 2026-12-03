"""R-08: the deck page's C1 serializer (frontend/basket.js) -> POST /v1/research {basket} -> job -> C2 basket_id."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app import contracts as C
from app.api import card_search
from app.api.canonical import basket_item_from_candidate

ROOT = Path(__file__).resolve().parents[2]
BASKET_JS = ROOT / "frontend" / "basket.js"
H = {"X-Demo-User": "r08"}


def js_basket(items, **opts) -> dict:
    """Run the real frontend serializer in Node (the same file the browser loads)."""
    if not shutil.which("node"):
        pytest.skip("node not installed")
    script = ("const {toCanonicalBasket} = require(process.argv[1]);"
              "const [items, opts] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
              "if (opts.now) opts.now = new Date(opts.now);"
              "process.stdout.write(JSON.stringify(toCanonicalBasket(items, opts)));")
    out = subprocess.run(["node", "-e", script, str(BASKET_JS)], input=json.dumps([items, opts]),
                         capture_output=True, text=True, timeout=20, check=True)
    return json.loads(out.stdout)


def demo_cards(client):
    return {c["catalog_id"]: c for c in client.get("/v1/cards/demo-catalog", headers=H).json()["cards"]}


def test_ui_serializer_emits_a_valid_c1_basket(client):
    cards = demo_cards(client)
    deck = [{"card": cards["sv3pt5-4"], "quantity": 4}, {"card": cards["sv3pt5-6"], "quantity": 2},
            {"card": cards["sv3pt5-4"], "quantity": 1}]                                  # repeat add -> merged
    b = js_basket(deck, basketId="basket_ui_test", now="2026-12-03T13:00:00.123Z", minCondition="LP")
    C.CanonicalBasket.model_validate(b)
    assert [(i["card_id"], i["quantity"]) for i in b["items"]] == [("sv3pt5-4", 5), ("sv3pt5-6", 2)]
    assert (b["basket_id"], b["created_at"], b["min_condition"]) == ("basket_ui_test", "2026-12-03T13:00:00Z", "LP")


def test_ui_and_server_serializers_agree_on_live_cards():
    live = [card_search.get(i) for i in ("sv3pt5-6", "sv3-125", "me6-1")]          # live shape: set_code = printed code
    b = js_basket([{"card": c, "quantity": 2} for c in live], basketId="basket_live_1")
    C.CanonicalBasket.model_validate(b)
    assert b["items"] == [basket_item_from_candidate(c, 2) for c in live]          # identical to canonical.py
    assert b["items"][0]["identifiers"][0]["value"] == "MEW 006/165"


def test_research_accepts_the_basket_and_keeps_its_id(client, grant_credits):
    grant_credits("r08", 100, "g-r08-a")
    b = js_basket([{"card": c, "quantity": q} for c, q in ((demo_cards(client)["sv3pt5-4"], 4),
                                                            (demo_cards(client)["sv3pt5-5"], 3))],
                  basketId="basket_handoff_1", minCondition="LP")
    r = client.post("/v1/research", headers=H, json={"basket": b, "max_credits": 20, "idempotency_key": "r08-handoff-1"})
    assert r.status_code == 202, r.text
    created = r.json()
    assert created["basket_id"] == "basket_handoff_1"
    job = client.get(f"/v1/research/{created['job_id']}", headers=H).json()
    assert job["mode"] == "deck" and job["status"] == "succeeded"
    aug = client.get(f"/v1/research/{created['job_id']}/augmented", headers=H).json()   # B-09 picks up the id
    assert aug["basket_id"] == "basket_handoff_1"
    assert [(i["card_id"], i["quantity"]) for i in aug["items"]] == [("sv3pt5-4", 4), ("sv3pt5-5", 3)]
    again = client.post("/v1/research", headers=H, json={"basket": b, "max_credits": 20, "idempotency_key": "r08-handoff-1"})
    assert again.json()["job_id"] == created["job_id"] and again.json()["basket_id"] == "basket_handoff_1"


def test_basket_defaults_and_rejections(client, grant_credits):
    grant_credits("r08", 100, "g-r08-b")
    b = js_basket([{"card": demo_cards(client)["sv3pt5-6"], "quantity": 1}], basketId="basket_rules_1")
    ok = client.post("/v1/research", headers=H, json={"basket": b, "idempotency_key": "r08-default-budget"})
    assert ok.status_code == 202 and ok.json()["credits_reserved"] == 6                # 6 per distinct card
    items = [{"catalog_id": "sv3pt5-6", "quantity": 1}]
    both = client.post("/v1/research", headers=H, json={"basket": b, "items": items, "max_credits": 5,
                                                        "idempotency_key": "r08-both-1"})
    neither = client.post("/v1/research", headers=H, json={"max_credits": 5, "idempotency_key": "r08-none-1"})
    extra = client.post("/v1/research", headers=H, json={"basket": {**b, "price": 1}, "idempotency_key": "r08-extra-1"})
    dup = {**b, "items": b["items"] * 2}
    dupe = client.post("/v1/research", headers=H, json={"basket": dup, "idempotency_key": "r08-dup-1"})
    assert [x.status_code for x in (both, neither, extra, dupe)] == [422, 422, 422, 422]
    no_budget = client.post("/v1/research", headers=H, json={"mode": "deck", "items": items, "idempotency_key": "r08-old-1"})
    assert no_budget.status_code == 422                                                 # old body still needs max_credits


def test_custom_rule_errors_are_clean_422s(client):
    """Regression: a model_validator error used to crash the 422 handler (ValueError in `ctx` isn't JSON) -> 500."""
    r = client.post("/v1/research", headers=H, json={"mode": "card", "max_credits": 3, "idempotency_key": "r08-422-a",
                                                    "items": [{"catalog_id": "sv3pt5-6"}, {"catalog_id": "sv3pt5-4"}]})
    assert r.status_code == 422 and "exactly one item" in r.json()["details"]["errors"][0]["msg"]
