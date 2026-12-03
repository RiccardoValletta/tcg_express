"""Acceptance: credits granted once; concurrent jobs cannot overspend; cancellation/failure releases credits."""
import threading

import pytest
from sqlalchemy import select

from app.db import session_scope
from app.models.orm import ResearchJob, User
from app.services import credits


def _user(name):
    with session_scope() as s:
        u = User(auth_subject=f"dev:{name}")
        s.add(u)
        s.flush()
        return u.id


def _job(uid, key):
    with session_scope() as s:
        j = ResearchJob(user_id=uid, mode="card", input={"items": []}, budget_credits=0, idempotency_key=key)
        s.add(j)
        s.flush()
        return j.id


def test_grant_is_idempotent():
    uid = _user("c1")
    with session_scope() as s:
        credits.grant(s, uid, 50, key="creem-grant:x")
        _, created = credits.grant(s, uid, 50, key="creem-grant:x")
        assert created is False
        assert credits.balance(s, uid)["available"] == 50


def test_reserve_consume_settle():
    uid = _user("c2")
    jid = _job(uid, "k-c2-1")
    with session_scope() as s:
        credits.grant(s, uid, 10, key="g-c2")
        credits.reserve(s, uid, jid, 6)
        assert credits.balance(s, uid) == {"available": 4, "reserved": 6, "spent": 0}
        credits.consume(s, uid, jid, 2, key="c-c2-1")
        with pytest.raises(credits.BudgetExceeded):
            credits.consume(s, uid, jid, 5, key="c-c2-2")
        assert credits.settle(s, uid, jid) == 4
        assert credits.settle(s, uid, jid) == 0
        assert credits.balance(s, uid) == {"available": 8, "reserved": 0, "spent": 2}


def test_insufficient():
    uid = _user("c3")
    with session_scope() as s:
        credits.grant(s, uid, 3, key="g-c3")
    with pytest.raises(credits.InsufficientCredits):
        with session_scope() as s:
            credits.reserve(s, uid, _job(uid, "k-c3"), 4)


def test_concurrent_reservations_cannot_overspend():
    uid = _user("c4")
    with session_scope() as s:
        credits.grant(s, uid, 10, key="g-c4")
    jobs = [_job(uid, f"k-c4-{i}") for i in range(8)]
    ok, fail = [], []

    def worker(j):
        try:
            with session_scope() as s:
                credits.reserve(s, uid, j, 3)
            ok.append(j)
        except credits.InsufficientCredits:
            fail.append(j)

    ts = [threading.Thread(target=worker, args=(j,)) for j in jobs]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(ok) == 3 and len(fail) == 5
    with session_scope() as s:
        b = credits.balance(s, uid)
        assert b["available"] == 1 and b["reserved"] == 9
