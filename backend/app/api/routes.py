"""HTTP API v1 (contract: docs/contracts.md). Owner: Riccardo (billing/webhook handlers: Jaime)."""
from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor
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
from ..services import billing, credits
from ..services.deck_parser import SET_CODES, parse_deck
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
    s.commit()  # don't hold the DB lock during the (slow) catalog call
    v = fn()
    e = s.get(CacheEntry, key)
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


@router.get("/cards/demo-catalog")
def demo_catalog(_u: User = Depends(current_user)):
    """The local demo card set (every card that has replay offers). Only in fixture mode; the UI filters it locally,
    so search-as-you-type doesn't spend the free catalog-search quota. Live mode: use /v1/cards/search."""
    if not settings.use_mocks:
        _err(404, "not_found", "demo catalog is only available with USE_MOCKS=true")
    return {"cards": [c["card"] for c in runner._fixtures().values()], "mocked": True}


@router.post("/deck/parse")
def deck_parse(body: schemas.DeckParseRequest, _u: User = Depends(current_user)):
    """Validate lines and list catalog candidates per line. The user confirms identities before paying."""
    parsed = parse_deck(body.text)
    items = parsed["items"]

    def key_of(it):
        set_id = SET_CODES.get((it["set"] or "").upper(), it["set"])
        q = {"name": it["name"], "set": set_id, "number": it["number"]}
        return set_id, "deckcards:" + json.dumps(q, sort_keys=True).lower()

    results: dict[int, tuple[list, str | None]] = {}
    if settings.use_mocks:
        results = {i: (_fixture_candidates(it["name"]), None) for i, it in enumerate(items)}
    else:
        # 1) cache read (short transaction), 2) catalog lookups in parallel with no DB lock held, 3) cache write
        cached: dict[int, list] = {}
        with session_scope() as s:
            for i, it in enumerate(items):
                e = s.get(CacheEntry, key_of(it)[1])
                if e and (datetime.now(timezone.utc) - e.stored_at.replace(tzinfo=timezone.utc)).total_seconds() < settings.cache_ttl_s:
                    cached[i] = e.value["v"]
        todo = [i for i in range(len(items)) if i not in cached]

        def lookup(i):
            it = items[i]
            try:
                return i, catalog.search_cards(it["name"], key_of(it)[0], it["number"], limit=5), None
            except Exception as e:  # noqa: BLE001
                return i, _fixture_candidates(it["name"]), f"catalog unavailable: {type(e).__name__}"

        with ThreadPoolExecutor(max_workers=6) as pool:
            fetched = list(pool.map(lookup, todo))
        with session_scope() as s:
            for i, cands, warn in fetched:
                if warn is None:
                    k = key_of(items[i])[1]
                    e = s.get(CacheEntry, k)
                    if e:
                        e.value, e.stored_at = {"v": cands}, datetime.now(timezone.utc)
                    else:
                        s.add(CacheEntry(key=k, value={"v": cands}))
        results = {i: (c, None) for i, c in cached.items()} | {i: (c, w) for i, c, w in fetched}
    out = []
    for i, it in enumerate(items):
        cands, warn = results[i]
        if it["number"]:  # exact printing first
            cands = sorted(cands, key=lambda c: str(c.get("collector_number")) != str(it["number"]))
        row = {**it, "candidates": cands, "ambiguous": len(cands) != 1}
        if warn:
            row["warning"] = warn
        out.append(row)
    return {"items": out, "errors": parsed["errors"]}


# ---------- research ----------
@router.post("/research", response_model=schemas.ResearchCreated, status_code=202,
             dependencies=[Depends(rate_limit("research", 20, 3600))])
def create_research(body: schemas.ResearchRequest, s: Session = Depends(get_session), u: User = Depends(current_user)):
    existing = s.execute(select(ResearchJob).where(ResearchJob.user_id == u.id,
                                                   ResearchJob.idempotency_key == body.idempotency_key)).scalar_one_or_none()
    if existing:
        return schemas.ResearchCreated(job_id=existing.id, status=existing.status, credits_reserved=existing.budget_credits,
                                       locked=billing.research_is_free(existing.mode))
    job = ResearchJob(user_id=u.id, mode=body.mode, input={"items": [i.model_dump() for i in body.items]},
                      constraints=body.constraints.model_dump(), budget_credits=body.max_credits,
                      idempotency_key=body.idempotency_key)
    s.add(job)
    s.flush()
    sponsored = billing.research_is_free(body.mode)
    try:
        if sponsored:  # pay-per-card / per-optimization: research is free and bounded; we sell the result, not the steps
            credits.sponsor_research(s, u.id, job.id, body.max_credits)
        else:
            credits.reserve(s, u.id, job.id, body.max_credits)
    except credits.InsufficientCredits as e:
        s.rollback()
        _err(402, "insufficient_credits", "not enough credits for this research budget",
             available=e.available, requested=e.requested)
    s.commit()
    runner.submit(job.id, SessionLocal)
    return schemas.ResearchCreated(job_id=job.id, status=job.status, credits_reserved=body.max_credits, locked=sponsored)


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
        "events": billing.gate_events(s, job, u.id, [
            {"seq": e.seq, "action": e.action, "status": e.status, "reason_code": e.reason_code,
             "message": e.message, "credits": e.credits, "mocked": e.mocked, "ts": e.ts.isoformat()}
            for e in events], report.body if report else None),
        "report": billing.gate_report(s, job, u.id, report.body if report else None),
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
            "report": billing.gate_report(s, job, u.id, rep.body)}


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
         "available": bool(settings.creem_product_id(k)) or billing.mock_payments()} for k, v in CREDIT_PACKS.items()]}


@router.post("/billing/checkout", dependencies=[Depends(rate_limit("checkout", 10, 3600))])
def billing_checkout(body: schemas.CheckoutRequest, s: Session = Depends(get_session), u: User = Depends(current_user)):
    if body.job_id and billing.pay_per_card():
        return _card_unlock_checkout(s, u, body.job_id, body.card_ids, body.ui)
    if body.job_id:
        return _optimization_checkout(s, u, body.job_id, body.ui)
    if body.pack not in CREDIT_PACKS:
        _err(400, "unknown_pack", "unknown credit pack")
    product_id = settings.creem_product_id(body.pack)
    cs = CheckoutSession(user_id=u.id, pack=body.pack, product_id=product_id or "mock", mocked=billing.mock_payments())
    s.add(cs)
    s.flush()
    if billing.mock_payments():
        # Mock checkout points at our own route; credits are granted only via the (mock-signed) webhook path.
        return {"checkout_id": cs.id, "checkout_url": f"{settings.public_base_url}/v1/billing/mock-pay/{cs.id}", "mocked": True}
    if not product_id:
        _err(503, "billing_not_configured", f"{CREDIT_PACKS[body.pack]['env']} is not set")
    res = creem.create_checkout(product_id, request_id=cs.id,
                                success_url=f"{settings.public_base_url}/v1/billing/return",
                                metadata={"user_id": u.id, "checkout_session_id": cs.id, "pack": body.pack})
    cs.provider_checkout_id = res["provider_checkout_id"]
    return {"checkout_id": cs.id, "checkout_url": res["checkout_url"], "mocked": False}


def _billing_error(e: billing.BillingError):
    _err(e.status, e.code, e.message, **e.details)


def _success_url(kind: str, job_id: str | None = None, ui: str | None = None) -> str:
    q = f"?kind={kind}" + (f"&job_id={job_id}" if job_id else "") + (f"&ui={ui}" if ui else "")
    return f"{settings.public_base_url}/v1/billing/return{q}"


def _optimization_checkout(s: Session, u: User, job_id: str, ui: str | None = None) -> dict:
    job = s.get(ResearchJob, job_id)
    rep = s.execute(select(Report).where(Report.job_id == job_id)).scalar_one_or_none() if job else None
    try:
        q = billing.prepare_optimization_checkout(s, u.id, job, rep.body if rep else None)
    except billing.BillingError as e:
        _billing_error(e)
    fee, product_id = q["fee"], q["product_id"]
    if not billing.mock_payments() and not product_id:
        _err(503, "billing_not_configured", "CREEM_PRODUCT_OPTIMIZATION is not set")
    cs = CheckoutSession(user_id=u.id, pack=billing.KIND_OPTIMIZATION, product_id=product_id or "mock",
                         mocked=billing.mock_payments())
    s.add(cs)
    s.flush()
    billing.record_optimization_checkout(s, cs, job_id, fee)
    out = {"checkout_id": cs.id, "job_id": job_id, "fee": fee, "mocked": billing.mock_payments()}
    if billing.mock_payments():
        return {**out, "checkout_url": f"{settings.public_base_url}/v1/billing/mock-pay/{cs.id}"}
    res = creem.create_checkout(product_id, request_id=cs.id, success_url=_success_url("optimization", job_id, ui),
                                metadata={"user_id": u.id, "checkout_session_id": cs.id, "job_id": job_id,
                                          "kind": billing.KIND_OPTIMIZATION},
                                custom_price=billing.custom_price_for(fee))
    cs.provider_checkout_id = res["provider_checkout_id"]
    return {**out, "checkout_url": res["checkout_url"]}


def _card_unlock_checkout(s: Session, u: User, job_id: str, card_ids: list[str] | None, ui: str | None = None) -> dict:
    """Per-card source unlock (Jaime, J-18): one CREEM checkout for the chosen cards' seller + link."""
    job = s.get(ResearchJob, job_id)
    rep = s.execute(select(Report).where(Report.job_id == job_id)).scalar_one_or_none() if job else None
    try:
        q = billing.prepare_card_checkout(s, u.id, job, rep.body if rep else None, card_ids)
    except billing.BillingError as e:
        _billing_error(e)
    fee, product_id, cards = q["fee"], q["product_id"], q["card_ids"]
    if not billing.mock_payments() and not product_id:
        _err(503, "billing_not_configured", "CREEM_PRODUCT_CARD_UNLOCK is not set")
    cs = CheckoutSession(user_id=u.id, pack=billing.KIND_CARD_UNLOCK, product_id=product_id or "mock",
                         mocked=billing.mock_payments())
    s.add(cs)
    s.flush()
    billing.record_card_checkout(s, cs, job_id, cards, fee)
    out = {"checkout_id": cs.id, "job_id": job_id, "card_ids": cards, "fee": fee, "mocked": billing.mock_payments()}
    if billing.mock_payments():
        return {**out, "checkout_url": f"{settings.public_base_url}/v1/billing/mock-pay/{cs.id}"}
    res = creem.create_checkout(product_id, request_id=cs.id, success_url=_success_url("optimization", job_id, ui),
                                metadata={"user_id": u.id, "checkout_session_id": cs.id, "job_id": job_id,
                                          "kind": billing.KIND_CARD_UNLOCK, "cards": str(len(cards))},
                                custom_price=billing.custom_price_for(fee))
    cs.provider_checkout_id = res["provider_checkout_id"]
    return {**out, "checkout_url": res["checkout_url"]}


@router.get("/billing/plan")
def billing_plan(s: Session = Depends(get_session), u: User = Depends(current_user)):
    """Caller's plan (free | pro) and how the service fee is computed."""
    cfg = billing.fee_config()
    return {**billing.plan(s, u.id), "pay_per_report": billing.pay_per_report(), "pay_per_card": billing.pay_per_card(),
            "card_fee": billing.quote_card_fee(1, billing.plan(s, u.id)["plan"]),
            "fee": {k: cfg[k] for k in ("model", "flat_minor", "percent", "min_minor", "max_minor", "currency")},
            "subscription_available": bool(billing.subscription_product_id()) or billing.mock_payments()}


@router.post("/billing/subscribe", dependencies=[Depends(rate_limit("checkout", 10, 3600))])
def billing_subscribe(ui: str | None = Query(None, pattern="^(app|flow)$"), s: Session = Depends(get_session),
                      u: User = Depends(current_user)):
    """CREEM checkout for the Pro subscription (no service fee, every source link)."""
    if billing.plan(s, u.id)["plan"] == "pro":
        _err(409, "already_subscribed", "you already have an active Pro plan")
    product_id = billing.subscription_product_id()
    if not billing.mock_payments() and not product_id:
        _err(503, "billing_not_configured", "CREEM_PRODUCT_SUBSCRIPTION is not set")
    cs = CheckoutSession(user_id=u.id, pack=billing.KIND_SUBSCRIPTION, product_id=product_id or "mock",
                         mocked=billing.mock_payments())
    s.add(cs)
    s.flush()
    if billing.mock_payments():
        return {"checkout_id": cs.id, "checkout_url": f"{settings.public_base_url}/v1/billing/mock-pay/{cs.id}", "mocked": True}
    res = creem.create_checkout(product_id, request_id=cs.id, success_url=_success_url("subscription", ui=ui),
                                metadata={"user_id": u.id, "checkout_session_id": cs.id, "kind": billing.KIND_SUBSCRIPTION})
    cs.provider_checkout_id = res["provider_checkout_id"]
    return {"checkout_id": cs.id, "checkout_url": res["checkout_url"], "mocked": False}


@router.get("/billing/return", include_in_schema=False)
def billing_return(kind: str | None = Query(None, pattern="^(optimization|subscription|credits)$"),
                   job_id: str | None = Query(None, pattern=r"^[A-Za-z0-9\-]{1,64}$"),
                   ui: str | None = Query(None, pattern="^(app|flow)$")):
    """Redirect target (also inside the embedded checkout iframe). NOT proof of payment: the UI polls
    GET /v1/research/{id} (unlock) or GET /v1/billing/plan / GET /v1/credits until the webhook lands."""
    from fastapi.responses import RedirectResponse

    q = "?checkout=returned" + (f"&kind={kind}" if kind else "") + (f"&job_id={job_id}" if job_id else "")
    return RedirectResponse(("/app/flow.html" if ui == "flow" else "/app/") + q)


@router.post("/billing/mock-pay/{checkout_id}")
def mock_pay(checkout_id: str, s: Session = Depends(get_session)):
    if not billing.mock_payments():
        _err(404, "not_found", "mock payments are disabled")
    cs = s.get(CheckoutSession, checkout_id)
    if cs is None or not cs.mocked:
        _err(404, "not_found", "unknown mock checkout")
    event = {"id": f"evt_mock_{checkout_id}", "eventType": "checkout.completed",
             "object": {"id": f"ch_mock_{checkout_id}", "request_id": checkout_id, "status": "completed",
                        "product": {"id": cs.product_id}, "order": {"id": f"ord_mock_{checkout_id}", "status": "paid"},
                        "metadata": {"user_id": cs.user_id, "checkout_session_id": cs.id}}}
    if cs.pack == billing.KIND_SUBSCRIPTION:
        event["object"]["subscription"] = {"id": f"sub_mock_{checkout_id}", "status": "active"}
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
        elif (mine := billing.handle_checkout_completed(s, cs, obj, mocked)) is not None:
            outcome = mine  # pay-per-optimization unlock or Pro subscription (Jaime)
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
    elif etype.startswith("subscription."):
        outcome = billing.handle_subscription_event(s, etype, obj)
    try:
        with s.begin_nested():
            s.add(PaymentEvent(provider_event_id=eid, event_type=etype, verified=verified, outcome=outcome,
                               payload={"id": eid, "eventType": etype, "object_id": obj.get("id")}))
    except IntegrityError:
        return {"outcome": "duplicate"}
    return {"outcome": outcome}
