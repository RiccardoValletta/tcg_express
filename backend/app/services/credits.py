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
"""
from __future__ import annotations

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..models.orm import CreditLedger, User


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


def balance(s: Session, user_id: str) -> dict:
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


def _allowance_key(job_id: str) -> str:
    return f"research-allowance:{job_id}"


def grant(s: Session, user_id: str, amount: int, key: str, payment_ref: str | None = None, note: str | None = None):
    assert amount > 0
    _lock_user(s, user_id)
    if ex := _existing(s, key):
        return ex, False
    if key.startswith("failed-job-reimburse:") and _existing(s, _allowance_key(key.split(":", 1)[1])):
        return None, False  # sponsored research: the user paid nothing, so there is nothing to reimburse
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
