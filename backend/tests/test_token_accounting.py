"""J-33: research token accounting, end to end through the API (fixture mode, simulated payments).

For each outcome, before/after balances from GET /v1/credits must equal the ledger:
  charged = sum of the job's per-action event credits = job.credits.used = report.metrics.credits_used
          = the job's consume rows (ACTION_COSTS, successful actions only);
  success / budget exhausted / cancel: available drops by exactly `used`, nothing stays reserved
          (settle released budget - used);
  failure: nothing is charged;
  Pro: the window pays first (min(budget, window remaining) is the window share), purchased tokens only pay the
          rest, and the unused window share is not lost."""
import uuid

import pytest
from sqlalchemy import select

from app.config import ACTION_COSTS
from app.db import session_scope
from app.models.orm import CreditLedger

H = lambda user: {"X-Demo-User": user}  # noqa: E731
CARD = [{"catalog_id": "sv3pt5-199", "quantity": 1}]
DECK = [{"catalog_id": "sv3pt5-4", "quantity": 4}, {"catalog_id": "sv3pt5-5", "quantity": 3},
        {"catalog_id": "sv3pt5-6", "quantity": 2}]


def _user():
    return f"acct_{uuid.uuid4().hex[:8]}"


def _research(client, user, mode, items, budget):
    r = client.post("/v1/research", headers=H(user), json={
        "mode": mode, "items": items, "max_credits": budget, "idempotency_key": uuid.uuid4().hex,
        "constraints": {"shipping_unknown": "estimate", "shipping_estimate_minor": 499}})
    assert r.status_code == 202, r.text
    return client.get(f"/v1/research/{r.json()['job_id']}", headers=H(user)).json()


def _bal(client, user):
    return client.get("/v1/credits", headers=H(user)).json()


def _ledger(job_id):
    with session_scope() as s:
        rows = s.execute(select(CreditLedger.event_type, CreditLedger.amount).where(CreditLedger.job_id == job_id)).all()
    out = {}
    for t, a in rows:
        out[t] = out.get(t, 0) + a
    return out


def _assert_charge_matches_ledger(job):
    """The figure the UI shows (used of budget) = the event log = the ledger, at ACTION_COSTS prices."""
    used = job["credits"]["used"]
    events = [e for e in job["events"] if e["action"] in ACTION_COSTS]
    assert sum(e["credits"] for e in job["events"]) == used
    for e in events:  # successful actions cost ACTION_COSTS, failed ones are free
        assert e["credits"] == (ACTION_COSTS[e["action"]] if e["status"] == "done" else 0), e
    led = _ledger(job["job_id"])
    assert led.get("consume", 0) == used
    assert led.get("reserve", 0) == job["credits"]["budget"]
    assert led.get("release", 0) == job["credits"]["budget"] - used  # settle released exactly budget - used
    assert job["credits"]["reserved_remaining"] == 0
    if job.get("report"):
        assert job["report"]["metrics"]["credits_used"] == used
        assert job["report"]["metrics"]["credits_budget"] == job["credits"]["budget"]
    return used


@pytest.mark.parametrize("mode,items,budget", [("card", CARD, 12), ("deck", DECK, 40)])
def test_success_charges_exactly_the_actions(client, grant_credits, mode, items, budget):
    u = _user()
    grant_credits(u, 100, f"g-{u}")
    before = _bal(client, u)
    job = _research(client, u, mode, items, budget)
    assert job["status"] == "succeeded"
    used = _assert_charge_matches_ledger(job)
    assert 0 < used <= budget
    after = _bal(client, u)
    assert after["available"] == before["available"] - used
    assert after["reserved"] == 0 and after["spent"] == before["spent"] + used
    assert after["spendable"] == after["available"]  # free plan: no window


def test_budget_exhausted_charges_the_whole_budget_and_no_more(client, grant_credits):
    u = _user()
    grant_credits(u, 10, f"g-{u}")
    job = _research(client, u, "card", CARD, 3)
    assert job["stop_reason"] == "budget_exhausted"
    assert _assert_charge_matches_ledger(job) == 3
    b = _bal(client, u)
    assert b["available"] == 7 and b["reserved"] == 0


def test_cancel_while_running_charges_only_finished_actions(client, grant_credits, monkeypatch):
    from app.agent import runner
    calls = {"n": 0}

    def cancel_after_three(_sf, _job_id):
        calls["n"] += 1
        return calls["n"] > 3
    monkeypatch.setattr(runner, "_cancel_requested", cancel_after_three)
    u = _user()
    grant_credits(u, 20, f"g-{u}")
    job = _research(client, u, "card", CARD, 12)
    assert job["status"] == "cancelled" and job["stop_reason"] == "cancelled"
    used = _assert_charge_matches_ledger(job)
    assert used == 3  # three actions ran before the cancel was seen, each 1 token
    b = _bal(client, u)
    assert b["available"] == 20 - used and b["reserved"] == 0


def test_cancel_before_start_charges_nothing(client, grant_credits, monkeypatch):
    from app.agent import runner
    monkeypatch.setattr(runner, "submit", lambda job_id, sf=None: None)  # stays queued
    u = _user()
    grant_credits(u, 20, f"g-{u}")
    job = _research(client, u, "deck", DECK, 15)
    assert _bal(client, u)["reserved"] == 15 and _bal(client, u)["available"] == 5
    assert client.post(f"/v1/research/{job['job_id']}/cancel", headers=H(u)).json()["status"] == "cancelled"
    b = _bal(client, u)
    assert b["available"] == 20 and b["reserved"] == 0 and _ledger(job["job_id"]).get("release") == 15


@pytest.mark.parametrize("mode,items,budget,crash", [("card", CARD, 12, "ranking"), ("deck", DECK, 40, "basket")])
def test_failure_after_spending_refunds_everything(client, grant_credits, monkeypatch, mode, items, budget, crash):
    from app.optimizer import basket, ranking

    def boom(*a, **k):
        raise RuntimeError("crash after the research actions")
    if crash == "ranking":
        monkeypatch.setattr(ranking, "rank_offers", boom)
    else:
        monkeypatch.setattr(basket, "solve", boom)
    u = _user()
    grant_credits(u, 50, f"g-{u}")
    job = _research(client, u, mode, items, budget)
    assert job["status"] == "failed" and job["credits"]["used"] > 0  # actions were consumed, then it crashed
    b = _bal(client, u)
    assert b["available"] == 50 and b["reserved"] == 0


def _subscribe(client, u):
    sub = client.post("/v1/billing/subscribe", headers=H(u)).json()
    assert client.post(f"/v1/billing/mock-pay/{sub['checkout_id']}").json()["outcome"] == "subscribed"


def test_pro_window_pays_first_then_purchased_tokens(client, grant_credits):
    u = _user()
    grant_credits(u, 30, f"g-{u}")
    _subscribe(client, u)
    touched_purchased = False
    for _ in range(6):
        before = _bal(client, u)
        w_rem = before["window"]["remaining"]
        budget = 30
        if before["spendable"] < budget:
            r = client.post("/v1/research", headers=H(u), json={"mode": "deck", "items": DECK, "max_credits": budget,
                                                               "idempotency_key": uuid.uuid4().hex})
            assert r.status_code == 402 and r.json()["details"]["available"] == before["spendable"]
            break
        job = _research(client, u, "deck", DECK, budget)
        used = _assert_charge_matches_ledger(job)
        share = min(budget, w_rem)                       # window share of this job
        from_window, from_purchased = min(used, share), max(used - share, 0)
        after = _bal(client, u)
        assert after["window"]["used"] == before["window"]["used"] + from_window
        assert after["available"] == before["available"] - from_purchased
        assert after["spendable"] == before["spendable"] - used
        assert after["reserved"] == 0
        touched_purchased |= from_purchased > 0
    assert touched_purchased, "expected the window to run out and purchased tokens to pay the rest"


def test_pro_failure_returns_window_and_purchased(client, grant_credits, monkeypatch):
    from app.optimizer import basket

    def boom(*a, **k):
        raise RuntimeError("crash")
    u = _user()
    grant_credits(u, 30, f"g-{u}")
    _subscribe(client, u)
    before = _bal(client, u)
    monkeypatch.setattr(basket, "solve", boom)
    job = _research(client, u, "deck", DECK, 80)  # 60 window + 20 purchased reserved
    assert job["status"] == "failed" and job["credits"]["used"] > 0
    after = _bal(client, u)
    assert after["available"] == before["available"] and after["window"]["used"] == before["window"]["used"]
    assert after["reserved"] == 0 and after["spendable"] == before["spendable"]
