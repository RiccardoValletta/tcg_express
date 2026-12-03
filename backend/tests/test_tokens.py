"""Token business model (D-14, J-20, owner: Jaime): signup tokens, CREEM token packs, subscription window.

Subscribers get WINDOW_TOKENS per rolling WINDOW_HOURS, spent before purchased tokens; unused window tokens
expire with the job and never become purchased tokens; failed work is free. Fixture mode, simulated payments."""
import dataclasses
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.db import session_scope
from app.models.orm import User
from app.services import credits

H = lambda user: {"X-Demo-User": user}  # noqa: E731
T0 = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
LIMIT, HOURS = 60, 5


@pytest.fixture(autouse=True)
def _db(client):  # the client fixture creates the tables
    yield


def _user() -> str:
    with session_scope() as s:
        u = User(auth_subject=f"tok:{uuid.uuid4().hex}")
        s.add(u)
        s.flush()
        return u.id


def _run(uid, job, budget, used, at=T0, fail=False):
    """Simulate one subscriber job: reserve window-first, consume `used`, settle (and reimburse if failed)."""
    job = f"{uid[:8]}-{job}"  # job ids are unique per test user (shared test DB)
    with session_scope() as s:
        split = credits.reserve_with_window(s, uid, job, budget, LIMIT, HOURS, now=at)
    for i in range(used):
        with session_scope() as s:
            credits.consume(s, uid, job, 1, key=f"consume:{job}:{i}")
    with session_scope() as s:
        credits.settle(s, uid, job)
        if fail and used:
            credits.grant(s, uid, used, key=f"failed-job-reimburse:{job}")
    return split


def _state(uid, at=T0):
    with session_scope() as s:
        return credits.balance(s, uid), credits.window_status(s, uid, LIMIT, HOURS, now=at)


def test_window_is_spent_before_purchased_tokens():
    uid = _user()
    with session_scope() as s:
        credits.grant(s, uid, 50, key=f"pack:{uid}")
    split = _run(uid, "j1", budget=40, used=30)
    assert split == {"window": 40, "purchased": 0}
    bal, win = _state(uid)
    assert bal["available"] == 50 and bal["reserved"] == 0  # purchased tokens untouched
    assert win["used"] == 30 and win["remaining"] == 30  # only what the job used counts; the rest expired
    # next job: 30 left in the window, the other 20 come from the pack
    split = _run(uid, "j2", budget=50, used=45, at=T0 + timedelta(minutes=10))
    assert split == {"window": 30, "purchased": 20}
    bal, win = _state(uid, T0 + timedelta(minutes=10))
    assert win["remaining"] == 0 and bal["available"] == 50 - 15  # 45 used = 30 window + 15 purchased


def test_unused_window_never_becomes_purchased_tokens():
    uid = _user()
    _run(uid, "j1", budget=60, used=5)
    bal, win = _state(uid)
    assert bal["available"] == 0 and win["used"] == 5 and win["remaining"] == 55


def test_window_frees_up_after_the_rolling_period():
    uid = _user()
    _run(uid, "j1", budget=60, used=60)
    _, win = _state(uid, T0 + timedelta(hours=1))
    assert win["remaining"] == 0 and win["next_free_at"] == (T0 + timedelta(hours=HOURS)).isoformat()
    with session_scope() as s, pytest.raises(credits.InsufficientCredits) as e:
        credits.reserve_with_window(s, uid, f"{uid[:8]}-j2", 1, LIMIT, HOURS, now=T0 + timedelta(hours=4, minutes=59))
    assert e.value.available == 0
    _, win = _state(uid, T0 + timedelta(hours=HOURS, seconds=1))
    assert win["remaining"] == LIMIT and win["next_free_at"] is None
    assert _run(uid, "j3", budget=10, used=10, at=T0 + timedelta(hours=HOURS, seconds=1))["window"] == 10


def test_out_of_window_and_tokens_is_refused():
    uid = _user()
    with session_scope() as s:
        credits.grant(s, uid, 5, key=f"pack:{uid}")
    with session_scope() as s, pytest.raises(credits.InsufficientCredits) as e:
        credits.reserve_with_window(s, uid, f"{uid[:8]}-big", LIMIT + 6, LIMIT, HOURS, now=T0)
    assert (e.value.available, e.value.requested) == (LIMIT + 5, LIMIT + 6)
    bal, win = _state(uid)
    assert bal["available"] == 5 and win["used"] == 0  # a refused job takes nothing


def test_failed_job_returns_window_and_reimburses_purchased_part():
    uid = _user()
    with session_scope() as s:
        credits.grant(s, uid, 50, key=f"pack:{uid}")
    _run(uid, "warm", budget=50, used=50)  # window down to 10
    _run(uid, "boom", budget=30, used=25, at=T0 + timedelta(minutes=1), fail=True)  # 10 window + 15 purchased
    bal, win = _state(uid, T0 + timedelta(minutes=1))
    assert bal["available"] == 50 and win["used"] == 50  # nothing charged for the failed job


def test_settle_is_idempotent_for_window_jobs():
    uid = _user()
    _run(uid, "j1", budget=20, used=20, fail=True)  # fully used, then failed: window given back
    with session_scope() as s:
        assert credits.settle(s, uid, f"{uid[:8]}-j1") == 0
    bal, win = _state(uid)
    assert win["used"] == 0 and bal["available"] == 0


def test_concurrent_jobs_cannot_overspend_the_window():
    uid = _user()
    ok, refused = [], []

    def go(i):
        try:
            with session_scope() as s:
                ok.append(credits.reserve_with_window(s, uid, f"{uid[:8]}-c{i}", 25, LIMIT, HOURS, now=T0))
        except credits.InsufficientCredits:
            refused.append(i)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(x["window"] for x in ok) <= LIMIT and len(ok) == 2 and len(refused) == 3
    _, win = _state(uid)
    assert win["used"] <= LIMIT


# ---------- through the API (fixture research, simulated payments) ----------
def _research(client, user, budget):
    return client.post("/v1/research", headers=H(user), json={
        "mode": "card", "items": [{"catalog_id": "sv3pt5-199", "quantity": 1}], "max_credits": budget,
        "idempotency_key": uuid.uuid4().hex})


def test_signup_tokens_run_out(client, monkeypatch):
    from app.api import deps

    monkeypatch.setattr(deps, "settings", dataclasses.replace(deps.settings, signup_bonus_credits=20))
    c = client.get("/v1/credits", headers=H("tok_new")).json()
    assert c["available"] == 20 and c["plan"] == "free" and c["window"] is None and c["spendable"] == 20
    r = _research(client, "tok_new", 12)
    assert r.status_code == 202
    left = client.get("/v1/credits", headers=H("tok_new")).json()["available"]
    assert 8 <= left < 20  # used what the job spent, the rest was released
    r = _research(client, "tok_new", left + 1)
    assert r.status_code == 402 and r.json()["error"] == "insufficient_credits"
    assert r.json()["details"] == {"available": left, "requested": left + 1}


def test_pack_purchase_grants_tokens_once(client):
    c = client.post("/v1/billing/checkout", headers=H("tok_pack"), json={"pack": "credits_small"}).json()
    assert client.post(f"/v1/billing/mock-pay/{c['checkout_id']}").json()["outcome"] == "granted"
    assert client.post(f"/v1/billing/mock-pay/{c['checkout_id']}").json()["outcome"] == "duplicate"
    assert client.get("/v1/credits", headers=H("tok_pack")).json()["available"] == 50


def test_subscriber_researches_on_the_window(client):
    assert _research(client, "tok_sub", 12).status_code == 402  # free user without tokens
    sub = client.post("/v1/billing/subscribe", headers=H("tok_sub")).json()
    assert client.post(f"/v1/billing/mock-pay/{sub['checkout_id']}").json()["outcome"] == "subscribed"
    c = client.get("/v1/credits", headers=H("tok_sub")).json()
    assert c["plan"] == "pro" and c["window"]["remaining"] == 60 and c["spendable"] == 60
    r = _research(client, "tok_sub", 12)
    assert r.status_code == 202
    jid = r.json()["job_id"]
    j = client.get(f"/v1/research/{jid}", headers=H("tok_sub")).json()
    assert j["status"] == "succeeded"
    c = client.get("/v1/credits", headers=H("tok_sub")).json()
    assert c["available"] == 0 and c["window"]["used"] == j["credits"]["used"] > 0
    assert c["window"]["next_free_at"] is not None
    # sources are visible after research (no paywall in the token model)
    assert all(o["url"] for o in j["report"]["offers"])
