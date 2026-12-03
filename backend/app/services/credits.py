"""Transactional internal credit ledger (owner: Jaime). Authoritative for balances (ADR-004).

Event semantics (amount always > 0):
  grant    : +available            (verified CREEM webhook, signup bonus)
  reserve  : available -> reserved (before research starts)
  consume  : reserved  -> spent    (after a billable action succeeded)
  release  : reserved  -> available (settlement / cancel / failure)
  refund   : -available            (provider refund)
Concurrency: every mutation first locks the user row (SELECT ... FOR UPDATE on Postgres; BEGIN IMMEDIATE
on SQLite, see db.py), then re-reads the balance inside the same transaction.
Idempotency: ledger.idempotency_key is UNIQUE; repeating a key is a no-op that returns the existing row.
Research allowance (PAY_PER_REPORT deck jobs): `sponsor_research` grants + reserves a job-only allowance;
`settle` expires whatever the job didn't use, so it can never be spent elsewhere, and the failed-job
reimbursement is skipped for it (nothing was paid).
Subscription window (D-14, `reserve_with_window`): a subscriber's job is granted a job-only window allowance
w = min(budget, window remaining) and reserves the full budget (window + purchased). Consumption is attributed
to the window first. At settle the unused part of w expires (never becomes purchased tokens) and the job's
`window_uses.tokens` becomes the window tokens actually used; they free up WINDOW_HOURS after the job started.
A failed job returns the window tokens and reimburses only the purchased part.
"""
from __future__ import annotations
import os
import uuid

from datetime import datetime, timedelta, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, case, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..db import Base
from ..models.orm import CreditLedger, User


class WindowUse(Base):
    """Window tokens taken by one subscriber job (reserved at start, set to the used amount at settle)."""
    __tablename__ = "window_uses"
    job_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    allowance: Mapped[int] = mapped_column(Integer)  # granted to the job from the window
    tokens: Mapped[int] = mapped_column(Integer)     # counted against the window
    settled: Mapped[int] = mapped_column(Integer, default=0)


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)  # SQLite returns naive datetimes


class InsufficientCredits(Exception):
    def __init__(self, available: int, requested: int):
        super().__init__(f"insufficient credits: available={available} requested={requested}")
        self.available, self.requested = available, requested


class BudgetExceeded(Exception):
    pass


def _lock_user(s: Session, user_id: str) -> None:
    s.execute(select(User.id).where(User.id == user_id).with_for_update()).one()


def _existing(s: Session, key: str) -> CreditLedger | None:
    return s.execute(select(CreditLedger).where(CreditLedger.idempotency_key == key)).scalar_one_or_none()


def _sum(event: str):
    return func.coalesce(func.sum(case((CreditLedger.event_type == event, CreditLedger.amount), else_=0)), 0)


def dev_tokens() -> int:
    """DEV_TOKENS=N (testing only): every user is topped up to at least N available tokens. 0/unset = off."""
    try:
        return max(0, int(os.getenv("DEV_TOKENS") or 0))
    except ValueError:
        return 0


def _dev_topup(s: Session, user_id: str, available: int) -> int:
    """Grant the shortfall to DEV_TOKENS as a ledger row labeled as a dev top-up (never a payment)."""
    n = dev_tokens()
    if available >= n:
        return 0
    short = n - available
    _append(s, user_id=user_id, event_type="grant", amount=short, idempotency_key=f"dev-topup:{user_id}:{uuid.uuid4()}",
            note="DEV_TOKENS top-up (testing only, not a payment)")
    return short


def balance(s: Session, user_id: str) -> dict:
    out = _raw_balance(s, user_id)
    if dev_tokens() and (added := _dev_topup(s, user_id, out["available"])):
        out["available"] += added
    return out


def _raw_balance(s: Session, user_id: str) -> dict:
    row = s.execute(
        select(_sum("grant"), _sum("reserve"), _sum("consume"), _sum("release"), _sum("refund"))
        .where(CreditLedger.user_id == user_id)
    ).one()
    g, r, c, rel, ref = (int(x) for x in row)
    return {"available": g - r + rel - ref, "reserved": r - c - rel, "spent": c}


def job_reserved_remaining(s: Session, job_id: str) -> int:
    row = s.execute(
        select(_sum("reserve"), _sum("consume"), _sum("release")).where(CreditLedger.job_id == job_id)
    ).one()
    r, c, rel = (int(x) for x in row)
    return r - c - rel


def _append(s: Session, **kw) -> CreditLedger:
    e = CreditLedger(**kw)
    s.add(e)
    s.flush()
    return e


def _window_key(job_id: str) -> str:
    return f"window-allowance:{job_id}"


def window_status(s: Session, user_id: str, limit: int, hours: int, now: datetime | None = None) -> dict:
    """{limit, used, remaining, hours, next_free_at}: tokens counted in the last `hours` (rolling)."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(hours=hours)
    rows = s.execute(select(WindowUse.started_at, WindowUse.tokens)
                     .where(WindowUse.user_id == user_id, WindowUse.tokens > 0)).all()
    live = [(_utc(t), n) for t, n in rows if _utc(t) > since]
    used = sum(n for _, n in live)
    nxt = min((t for t, _ in live), default=None)
    return {"limit": limit, "used": used, "remaining": max(limit - used, 0), "hours": hours,
            "next_free_at": (nxt + timedelta(hours=hours)).isoformat() if nxt else None}


def reserve_with_window(s: Session, user_id: str, job_id: str, amount: int, limit: int, hours: int,
                        now: datetime | None = None) -> dict:
    """Subscriber reservation: window first, purchased tokens for the rest. Returns {window, purchased}.
    Raises InsufficientCredits (available = window remaining + purchased available)."""
    assert amount > 0
    _lock_user(s, user_id)
    if _existing(s, f"reserve:{job_id}"):
        wu = s.get(WindowUse, job_id)
        w = wu.allowance if wu else 0
        return {"window": w, "purchased": amount - w}
    now = now or datetime.now(timezone.utc)
    w = min(amount, window_status(s, user_id, limit, hours, now)["remaining"])
    avail = balance(s, user_id)["available"]
    if avail + w < amount:
        raise InsufficientCredits(avail + w, amount)
    if w > 0:
        _append(s, user_id=user_id, event_type="grant", amount=w, job_id=job_id, idempotency_key=_window_key(job_id),
                note="subscription window allowance, job-only")
        s.add(WindowUse(job_id=job_id, user_id=user_id, started_at=now, allowance=w, tokens=w))
        s.flush()
    reserve(s, user_id, job_id, amount)
    return {"window": w, "purchased": amount - w}


def _job_consumed(s: Session, job_id: str) -> int:
    return int(s.execute(select(_sum("consume")).where(CreditLedger.job_id == job_id)).scalar_one())


def _allowance_key(job_id: str) -> str:
    return f"research-allowance:{job_id}"


def grant(s: Session, user_id: str, amount: int, key: str, payment_ref: str | None = None, note: str | None = None):
    assert amount > 0
    _lock_user(s, user_id)
    if ex := _existing(s, key):
        return ex, False
    if key.startswith("failed-job-reimburse:"):
        job_id = key.split(":", 1)[1]
        if _existing(s, _allowance_key(job_id)):
            return None, False  # sponsored research: the user paid nothing, so there is nothing to reimburse
        if (wu := s.get(WindowUse, job_id)) is not None:  # window part: give the window back, not tokens
            amount -= wu.tokens
            wu.tokens = 0
            if amount <= 0:
                s.flush()
                return None, False
    return _append(s, user_id=user_id, event_type="grant", amount=amount, idempotency_key=key,
                   payment_ref=payment_ref, note=note), True


def reserve(s: Session, user_id: str, job_id: str, amount: int) -> CreditLedger:
    assert amount > 0
    _lock_user(s, user_id)
    key = f"reserve:{job_id}"
    if ex := _existing(s, key):
        return ex
    avail = balance(s, user_id)["available"]
    if avail < amount:
        raise InsufficientCredits(avail, amount)
    return _append(s, user_id=user_id, event_type="reserve", amount=amount, job_id=job_id, idempotency_key=key)


def consume(s: Session, user_id: str, job_id: str, amount: int, key: str, note: str | None = None) -> None:
    """Hard limit: can never consume more than what remains reserved for this job."""
    if amount <= 0:
        return
    _lock_user(s, user_id)
    if _existing(s, key):
        return
    remaining = job_reserved_remaining(s, job_id)
    if amount > remaining:
        raise BudgetExceeded(f"consume {amount} > reserved remaining {remaining}")
    _append(s, user_id=user_id, event_type="consume", amount=amount, job_id=job_id, idempotency_key=key, note=note)


def sponsor_research(s: Session, user_id: str, job_id: str, amount: int) -> CreditLedger:
    """Free (pay-per-report) research: a job-only allowance, granted and reserved in one transaction."""
    assert amount > 0
    _lock_user(s, user_id)
    if not _existing(s, _allowance_key(job_id)):
        _append(s, user_id=user_id, event_type="grant", amount=amount, job_id=job_id,
                idempotency_key=_allowance_key(job_id), note="research allowance (pay-per-report), job-only")
    return reserve(s, user_id, job_id, amount)


def settle(s: Session, user_id: str, job_id: str) -> int:
    """Release whatever is still reserved for the job. Idempotent. Returns released amount.
    For a sponsored job the released allowance is expired in the same transaction."""
    _lock_user(s, user_id)
    key = f"release:{job_id}"
    if _existing(s, key):
        return 0
    remaining = job_reserved_remaining(s, job_id)
    if remaining > 0:
        _append(s, user_id=user_id, event_type="release", amount=remaining, job_id=job_id, idempotency_key=key)
        if _existing(s, _allowance_key(job_id)):
            _append(s, user_id=user_id, event_type="refund", amount=remaining, job_id=job_id,
                    idempotency_key=f"research-allowance-expire:{job_id}", note="unused research allowance expired")
    if (wu := s.get(WindowUse, job_id)) is not None and not wu.settled:
        wu.settled = 1
        used_window = min(_job_consumed(s, job_id), wu.allowance)
        if wu.allowance - used_window > 0:
            _append(s, user_id=user_id, event_type="refund", amount=wu.allowance - used_window, job_id=job_id,
                    idempotency_key=f"window-allowance-expire:{job_id}", note="unused window tokens expired")
        wu.tokens = used_window
        s.flush()
    return max(remaining, 0)


def refund(s: Session, user_id: str, amount: int, key: str, payment_ref: str | None = None) -> None:
    """Provider refund: remove up to `amount` of available credits (never below zero; shortfall noted)."""
    _lock_user(s, user_id)
    if _existing(s, key):
        return
    take = min(amount, max(balance(s, user_id)["available"], 0))
    if take > 0:
        _append(s, user_id=user_id, event_type="refund", amount=take, idempotency_key=key, payment_ref=payment_ref,
                note=None if take == amount else f"shortfall {amount - take}")
