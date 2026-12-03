"""HTTP API v1 (contract: docs/contracts.md). Owner: Riccardo (billing/webhook handlers: Jaime)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..agent import runner
from ..config import CREDIT_PACKS, settings
from ..db import SessionLocal, get_session, session_scope
from ..integrations import catalog, creem
from ..models.orm import CacheEntry, CheckoutSession, JobEvent, PaymentEvent, Report, ResearchJob, User
from ..services import credits
from ..services.deck_parser import parse_deck
from . import schemas
from .deps import current_user, rate_limit

router = APIRouter(prefix="/v1")


def _err(status: int, code: str, message: str, **details):
    raise HTTPException(status, {"error": code, "message": message, "details": details or None})


# ---------- catalog (free, cached, rate limited) ----------
def _cached(s: Session, key: str, fn):
    e = s.get(CacheEntry, key)
    fresh = e and (datetime.now(timezone.utc) - e.stored_at.replace(tzinfo=timezone.utc)) < timedelta(seconds=settings.cache_ttl_s)
    if fresh:
        return e.value["v"], True
    v = fn()
    if e:
        e.value, e.stored_at = {"v": v}, datetime.now(timezone.utc)
    else:
        s.add(CacheEntry(key=key, value={"v": v}))
    return v, False


def _fixture_candidates(name: str) -> list[dict]:
    fx = runner._fixtures()
    return [c["card"] for c in fx.values() if name.lower() in c["card"]["name"].lower()]


@router.get("/cards/search", dependencies=[Depends(rate_limit("search", settings.free_daily_searches, 3600))])
def search_cards(q: str = Query(min_length=2, max_length=120), s: Session = Depends(get_session),
                 _u: User = Depends(current_user)):
    parsed = catalog.parse_free_text(q)
    key = "cards:" + json.dumps(parsed, sort_keys=True).lower()
    if settings.use_mocks:
        return {"query": parsed, "candidates": _fixture_candidates(parsed["name"]), "cached": False, "mocked": True}
    try:
        cands, cached = _cached(s, key, lambda: catalog.search_cards(parsed["name"], parsed["set"], parsed["number"]))
        return {"query": parsed, "candidates": cands, "cached": cached, "mocked": False}
    except Exception as e:  # noqa: BLE001
        fx = _fixture_candidates(parsed["name"])
        if fx:
            return {"query": parsed, "candidates": fx, "cached": False, "mocked": True,
                    "warning": f"catalog unavailable ({type(e).__name__}); showing demo fixture"}
        _err(502, "catalog_unavailable", str(e)[:200])


@router.post("/deck/parse")
def deck_parse(body: schemas.DeckParseRequest, _u: User = Depends(current_user)):
    """Validate lines and list catalog candidates per line. The user confirms identities before paying."""
    parsed = parse_deck(body.text)
    out = []
    for it in parsed["items"]:
        try:
            cands = (_fixture_candidates(it["name"]) if settings.use_mocks
                     else catalog.search_cards(it["name"], it["set"], it["number"], limit=5))
        except Exception as e:  # noqa: BLE001
            cands, it["warning"] = _fixture_candidates(it["name"]), f"catalog unavailable: {type(e).__name__}"
        out.append({**it, "candidates": cands, "ambiguous": len(cands) != 1})
    return {"items": out, "errors": parsed["errors"]}


# ---------- research ----------
@router.post("/research", response_model=schemas.ResearchCreated, status_code=202,
             dependencies=[Depends(rate_limit("research", 20, 3600))])
def create_research(body: schemas.ResearchRequest, s: Session = Depends(get_session), u: User = Depends(current_user)):
    existing = s.execute(select(ResearchJob).where(ResearchJob.user_id == u.id,
                                                   ResearchJob.idempotency_key == body.idempotency_key)).scalar_one_or_none()
    if existing:
        return schemas.ResearchCreated(job_id=existing.id, status=existing.status, credits_reserved=existing.budget_credits)
    job = ResearchJob(user_id=u.id, mode=body.mode, input={"items": [i.model_dump() for i in body.items]},
                      constraints=body.constraints.model_dump(), budget_credits=body.max_credits,
                      idempotency_key=body.idempotency_key)
    s.add(job)
    s.flush()
    try:
        credits.reserve(s, u.id, job.id, body.max_credits)
    except credits.InsufficientCredits as e:
        s.rollback()
        _err(402, "insufficient_credits", "not enough credits for this research budget",
             available=e.available, requested=e.requested)
    s.commit()
    runner.submit(job.id, SessionLocal)
    return schemas.ResearchCreated(job_id=job.id, status=job.status, credits_reserved=body.max_credits)


def _owned_job(s: Session, job_id: str, u: User) -> ResearchJob:
    job = s.get(ResearchJob, job_id)
    if job is None or job.user_id != u.id:  # same 404 for "not yours" and "missing"
        _err(404, "not_found", "research job not found")
    return job


@router.get("/research/{job_id}")
def get_research(job_id: str, after_seq: int = 0, s: Session = Depends(get_session), u: User = Depends(current_user)):
    job = _owned_job(s, job_id, u)
    events = s.execute(select(JobEvent).where(JobEvent.job_id == job_id, JobEvent.seq > after_seq)
                       .order_by(JobEvent.seq)).scalars().all()
    report = s.execute(select(Report).where(Report.job_id == job_id)).scalar_one_or_none()
    return {
        "job_id": job.id, "mode": job.mode, "status": job.status, "stop_reason": job.stop_reason, "error": job.error,
        "credits": {"budget": job.budget_credits, "used": job.used_credits,
                    "reserved_remaining": credits.job_reserved_remaining(s, job.id)},
        "events": [{"seq": e.seq, "action": e.action, "status": e.status, "reason_code": e.reason_code,
                    "message": e.message, "credits": e.credits, "mocked": e.mocked, "ts": e.ts.isoformat()}
                   for e in events],
        "report": report.body if report else None,
    }


@router.get("/research-latest")
def latest_research(mode: str = Query("deck", pattern="^(card|deck)$"), s: Session = Depends(get_session),
                    u: User = Depends(current_user)):
    """The caller's most recent finished report (demo safety: "Show last result"). Owner-scoped."""
    row = s.execute(select(ResearchJob, Report).join(Report, Report.job_id == ResearchJob.id)
                    .where(ResearchJob.user_id == u.id, ResearchJob.mode == mode)
                    .order_by(ResearchJob.created_at.desc()).limit(1)).first()
    if row is None:
        _err(404, "not_found", "no finished research yet")
    job, rep = row
    return {"job_id": job.id, "status": job.status, "finished_at": job.finished_at.isoformat() if job.finished_at else None,
            "report": rep.body}


@router.post("/research/{job_id}/cancel")
def cancel_research(job_id: str, s: Session = Depends(get_session), u: User = Depends(current_user)):
    job = _owned_job(s, job_id, u)
    if job.status in ("succeeded", "failed", "cancelled"):
        return {"job_id": job.id, "status": job.status}
    job.cancel_requested = True
    if job.status == "queued":  # never started: release everything now
        job.status = "cancelled"
        credits.settle(s, u.id, job.id)
    return {"job_id": job.id, "status": job.status, "cancel_requested": True}


# ---------- credits & billing ----------
@router.get("/credits")
def get_credits(s: Session = Depends(get_session), u: User = Depends(current_user)):
    return {**credits.balance(s, u.id), "packs": [
        {"pack": k, "credits": v["credits"], "price_minor": v["price_minor"], "currency": v["currency"],
         "available": bool(settings.creem_product_id(k)) or settings.use_mocks} for k, v in CREDIT_PACKS.items()]}


@router.post("/billing/checkout", dependencies=[Depends(rate_limit("checkout", 10, 3600))])
def billing_checkout(body: schemas.CheckoutRequest, s: Session = Depends(get_session), u: User = Depends(current_user)):
    if body.pack not in CREDIT_PACKS:
        _err(400, "unknown_pack", "unknown credit pack")
    product_id = settings.creem_product_id(body.pack)
    cs = CheckoutSession(user_id=u.id, pack=body.pack, product_id=product_id or "mock", mocked=settings.use_mocks)
    s.add(cs)
    s.flush()
    if settings.use_mocks:
        # Mock checkout points at our own route; credits are granted only via the (mock-signed) webhook path.
        return {"checkout_id": cs.id, "checkout_url": f"{settings.public_base_url}/v1/billing/mock-pay/{cs.id}", "mocked": True}
    if not product_id:
        _err(503, "billing_not_configured", f"{CREDIT_PACKS[body.pack]['env']} is not set")
    res = creem.create_checkout(product_id, request_id=cs.id,
                                success_url=f"{settings.public_base_url}/v1/billing/return",
                                metadata={"user_id": u.id, "checkout_session_id": cs.id, "pack": body.pack})
    cs.provider_checkout_id = res["provider_checkout_id"]
    return {"checkout_id": cs.id, "checkout_url": res["checkout_url"], "mocked": False}


@router.get("/billing/return", include_in_schema=False)
def billing_return():
    """Redirect target. NOT proof of payment: the UI polls GET /v1/credits until the webhook grant lands."""
    from fastapi.responses import RedirectResponse

    return RedirectResponse("/app/?checkout=returned")


@router.post("/billing/mock-pay/{checkout_id}")
def mock_pay(checkout_id: str, s: Session = Depends(get_session)):
    if not settings.use_mocks:
        _err(404, "not_found", "mock payments are disabled")
    cs = s.get(CheckoutSession, checkout_id)
    if cs is None or not cs.mocked:
        _err(404, "not_found", "unknown mock checkout")
    event = {"id": f"evt_mock_{checkout_id}", "eventType": "checkout.completed",
             "object": {"id": f"ch_mock_{checkout_id}", "request_id": checkout_id, "status": "completed",
                        "product": {"id": cs.product_id}, "order": {"id": f"ord_mock_{checkout_id}", "status": "paid"},
                        "metadata": {"user_id": cs.user_id, "checkout_session_id": cs.id}}}
    return process_creem_event(s, event, verified=True, mocked=True)


@router.post("/webhooks/creem")
async def creem_webhook(request: Request):
    raw = await request.body()
    verified = creem.verify_signature(raw, request.headers.get("creem-signature"))
    if not verified:
        raise HTTPException(401, {"error": "bad_signature", "message": "signature verification failed"})
    try:
        event = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(400, {"error": "bad_json", "message": "invalid JSON"})
    with session_scope() as s:
        return process_creem_event(s, event, verified=True)


def process_creem_event(s: Session, event: dict, verified: bool, mocked: bool = False) -> dict:
    """Exactly-once grant: unique provider event id + unique ledger key per CREEM checkout."""
    eid, etype = str(event.get("id") or ""), str(event.get("eventType") or "")
    if not eid:
        raise HTTPException(400, {"error": "bad_event", "message": "missing event id"})
    if s.execute(select(PaymentEvent).where(PaymentEvent.provider_event_id == eid)).scalar_one_or_none():
        return {"outcome": "duplicate"}
    outcome = "ignored"
    obj = event.get("object") or {}
    if etype == "checkout.completed":
        cs = s.get(CheckoutSession, str(obj.get("request_id") or (obj.get("metadata") or {}).get("checkout_session_id") or ""))
        product = obj.get("product")
        product_id = product.get("id") if isinstance(product, dict) else product
        order = obj.get("order") or {}
        if cs is None:
            outcome = "rejected_unknown_checkout"
        elif not mocked and (product_id != cs.product_id or settings.pack_for_product(product_id) != cs.pack):
            outcome = "rejected_product_mismatch"
        elif order.get("status") not in (None, "paid"):
            outcome = "rejected_unpaid"
        else:
            pack = CREDIT_PACKS[cs.pack]
            _, created = credits.grant(s, cs.user_id, pack["credits"], key=f"creem-grant:{cs.id}",
                                       payment_ref=str(order.get("id") or obj.get("id")), note=f"pack {cs.pack}")
            cs.status, cs.provider_checkout_id = "completed", cs.provider_checkout_id or obj.get("id")
            outcome = "granted" if created else "duplicate_checkout"
    try:
        with s.begin_nested():
            s.add(PaymentEvent(provider_event_id=eid, event_type=etype, verified=verified, outcome=outcome,
                               payload={"id": eid, "eventType": etype, "object_id": obj.get("id")}))
    except IntegrityError:
        return {"outcome": "duplicate"}
    return {"outcome": outcome}
