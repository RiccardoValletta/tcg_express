"""Pay-per-optimization unlock, plans and the service-fee engine (owner: Jaime). Contract: docs/contracts.md
→ "Pay-per-optimization unlock".

Flow: deck research is free and bounded (a per-job research allowance, never spendable elsewhere) → the report
is returned as a locked preview (real computed totals, no sellers/URLs) → the user pays one optimization fee
via CREEM → the signed `checkout.completed` webhook unlocks that job exactly once (PK on job_id) → full basket.
Plans: "free" pays the fee per basket; "pro" (CREEM subscription) pays no fee and sees every source.
Access levels: "open" (feature off / card mode: report unchanged) · "preview" · "basket" (fee paid) · "full" (pro).

Fee engine is switchable by env: FEE_MODEL=flat|percent_of_savings (FEE_FLAT_MINOR, FEE_PERCENT, FEE_MIN_MINOR,
FEE_MAX_MINOR, FEE_CURRENCY). CREEM charges the fee via the product price or `custom_price` (>= 100 minor).
CREEM can't sell the cards themselves (physical goods/marketplaces are prohibited for CREEM merchants), so the
user buys at each seller from the unlocked, seller-grouped basket.

All settings are read from the environment at call time (tests flip them with monkeypatch).
"""
from __future__ import annotations

import copy
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..db import Base
from ..models.orm import CheckoutSession, ResearchJob, now

KIND_OPTIMIZATION = "deck_optimization"   # CheckoutSession.pack value
KIND_SUBSCRIPTION = "pro_subscription"
ACTIVE_SUB_STATUSES = {"active", "paid", "trialing", "scheduled_cancel"}  # scheduled_cancel = active until period end


class BillingError(Exception):
    def __init__(self, status: int, code: str, message: str, **details):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


# ---------- tables (new tables only, so existing SQLite DBs get them from create_all; no migration) ----------
class JobUnlock(Base):
    """One row per unlocked job: the primary key makes the unlock exactly-once."""
    __tablename__ = "job_unlocks"
    job_id: Mapped[str] = mapped_column(ForeignKey("research_jobs.id"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    via: Mapped[str] = mapped_column(String(16))  # payment | mock_payment
    checkout_session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    payment_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    fee_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    unlocked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class OptimizationCheckout(Base):
    """Links a CREEM checkout session to the job it unlocks and the fee quoted for it."""
    __tablename__ = "optimization_checkouts"
    checkout_session_id: Mapped[str] = mapped_column(ForeignKey("checkout_sessions.id"), primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("research_jobs.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    fee_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    fee_model: Mapped[str] = mapped_column(String(32))


class Subscription(Base):
    __tablename__ = "subscriptions"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(32))
    provider_subscription_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    provider_customer_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    product_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_period_end: Mapped[str | None] = mapped_column(String(64), nullable=True)  # as sent by CREEM (ISO)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


# ---------- settings ----------
def _flag(name: str, default: bool) -> bool:
    v = os.getenv(name, "")
    return default if v == "" else v.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    v = os.getenv(name, "")
    return default if v == "" else int(v)


def mock_payments() -> bool:
    """Simulated checkouts (mock-pay route). Defaults to USE_MOCKS; MOCK_PAYMENTS=false keeps fixture research
    but sends real CREEM test-mode checkouts (run.py --mock --creem): test the payment on known data."""
    from ..config import settings
    return _flag("MOCK_PAYMENTS", settings.use_mocks)


def window_config() -> dict:
    """Subscription token window (D-14): WINDOW_TOKENS per rolling WINDOW_HOURS, spent before purchased tokens."""
    return {"limit": max(_int("WINDOW_TOKENS", 60), 0), "hours": max(_int("WINDOW_HOURS", 5), 1)}


def pay_per_report() -> bool:
    return _flag("PAY_PER_REPORT", False)


def optimization_product_id() -> str:
    return os.getenv("CREEM_PRODUCT_OPTIMIZATION", "")


def subscription_product_id() -> str:
    return os.getenv("CREEM_PRODUCT_SUBSCRIPTION", "")


def fee_config() -> dict:
    return {
        "model": os.getenv("FEE_MODEL") or "flat",            # flat | percent_of_savings
        "flat_minor": _int("FEE_FLAT_MINOR", 199),
        "percent": _int("FEE_PERCENT", 20),
        "min_minor": max(_int("FEE_MIN_MINOR", 100), 100),     # CREEM custom_price minimum is 100
        "max_minor": _int("FEE_MAX_MINOR", 1999),
        "currency": (os.getenv("FEE_CURRENCY") or "USD").upper(),
        "free_unlock_shows_links": _flag("FREE_UNLOCK_SHOWS_LINKS", True),
    }


# ---------- plans ----------
def dev_pro() -> bool:
    """DEV_PRO=true (testing only): every user is treated as a Pro subscriber, without a CREEM subscription."""
    return _flag("DEV_PRO", False)


def dev_overrides() -> dict | None:
    """What the UI must label as not paid. None when no dev override is on."""
    from app.services import credits
    d = {"pro": dev_pro(), "tokens": credits.dev_tokens()}
    return d if (d["pro"] or d["tokens"]) else None


def plan(s: Session, user_id: str) -> dict:
    if dev_pro():
        return {"plan": "pro", "subscription": {"status": "dev_override", "current_period_end": None}, "dev": dev_overrides()}
    sub = s.get(Subscription, user_id)
    active = bool(sub and sub.status in ACTIVE_SUB_STATUSES)
    return {"plan": "pro" if active else "free",
            "subscription": None if sub is None else {"status": sub.status, "current_period_end": sub.current_period_end},
            "dev": dev_overrides()}


# ---------- fee engine ----------
def quote_fee(preview: dict | None, plan_name: str) -> dict:
    cfg = fee_config()
    cur = cfg["currency"]
    if plan_name == "pro":
        return {"fee_minor": 0, "currency": cur, "model": cfg["model"], "waived": True, "why": "Pro plan: no service fee"}
    if cfg["model"] == "percent_of_savings":
        savings = (preview or {}).get("savings_minor")
        if savings is None or savings <= 0 or (preview or {}).get("currency") != cur:
            fee, why = cfg["min_minor"], "minimum fee (no measurable saving in the fee currency)"
        else:
            fee = min(max(round(savings * cfg["percent"] / 100), cfg["min_minor"]), cfg["max_minor"])
            why = f"{cfg['percent']}% of the measured saving (min {cfg['min_minor']}, max {cfg['max_minor']})"
    else:
        fee, why = cfg["flat_minor"], "flat service fee per optimized basket"
    return {"fee_minor": int(fee), "currency": cur, "model": cfg["model"], "waived": False, "why": why}


# ---------- preview (what the user sees before paying: real totals, no sellers or URLs) ----------
def _market_unit(card_entry: dict, currency: str, offers: list[dict], card_id: str) -> tuple[int | None, str | None]:
    for rp in card_entry.get("reference_prices") or []:
        if rp.get("currency") == currency and rp.get("market_minor") is not None:
            return int(rp["market_minor"]), rp.get("source")
    prices = [o["price_minor"] for o in offers if o.get("card_id") == card_id and o.get("price_minor") is not None
              and (o.get("currency") or "").upper() == currency and o.get("quantity") != 0]
    if prices:
        return round(sum(prices) / len(prices)), "average_of_offers_found"
    return None, None


def build_preview(report: dict) -> dict:
    b = report.get("basket") or {}
    base = report.get("baseline") or {}
    cur = b.get("currency") or "USD"
    groups = b.get("basket") or []
    offers = report.get("offers") or []
    per_card: dict[str, dict] = {}
    items_minor = delivery_minor = 0
    estimated = False
    for g in groups:
        delivery_minor += g.get("order_shipping_minor") or 0
        for ln in g.get("lines") or []:
            pc = per_card.setdefault(ln["card_id"], {"qty": 0, "items": 0, "best": None})
            pc["qty"] += ln["quantity"]
            pc["items"] += ln["quantity"] * ln["unit_price_minor"]
            pc["best"] = ln["unit_price_minor"] if pc["best"] is None else min(pc["best"], ln["unit_price_minor"])
            items_minor += ln["quantity"] * ln["unit_price_minor"]
            delivery_minor += ln["quantity"] * (ln.get("item_shipping_minor") or 0)
            estimated = estimated or bool(ln.get("shipping_estimated"))
    missing = {u["card_id"]: u["missing"] for u in b.get("unfulfilled") or []}
    lines, market_total, market_complete = [], 0, True
    for cid, entry in (report.get("cards") or {}).items():
        card = entry.get("card") or {}
        qty = int(entry.get("quantity") or 0)
        mu, msrc = _market_unit(entry, cur, offers, cid)
        if mu is None:
            market_complete = False
        else:
            market_total += mu * qty
        pc = per_card.get(cid, {"qty": 0, "items": 0, "best": None})
        lines.append({"card_id": cid, "name": card.get("name"), "set_name": card.get("set_name"),
                      "collector_number": card.get("collector_number"), "image_url": card.get("image_url"),
                      "quantity": qty, "market_unit_minor": mu, "market_source": msrc,
                      "best_unit_minor": pc["best"],
                      "avg_unit_minor": round(pc["items"] / pc["qty"]) if pc["qty"] else None,
                      "items_minor": pc["items"] if pc["qty"] else None,
                      "fulfilled": pc["qty"], "missing": missing.get(cid, 0)})
    total = b.get("total_minor")
    comparison, not_found = _comparison(report, lines, cur)
    return {
        "cards": len(lines), "offers_found": len(offers), "sellers": len(groups), "currency": cur,
        "lines": lines,
        "items_minor": items_minor if groups else None,
        "delivery_minor": delivery_minor if groups else None,
        "shipping_estimated": estimated,
        "basket_total_minor": total,
        "baseline_total_minor": base.get("total_minor"),
        "baseline_name": base.get("name"),
        "savings_minor": report.get("savings_minor"),
        "market_total_minor": market_total if market_complete and lines else None,
        "unfulfilled": b.get("unfulfilled") or [],
        "solver_status": b.get("status"), "partial": bool(b.get("partial")),
        "comparison": comparison,
        "not_found": not_found,
    }


def _fmt(minor: int, cur: str) -> str:
    return f"{'$' if cur == 'USD' else ''}{minor / 100:.2f}{'' if cur == 'USD' else ' ' + cur}"


def _research_numbers(card_entry: dict, card_id: str, quantity: int, offers: list[dict], currency: str) -> dict:
    """Per card, from the same rules as the C2 endpoint (D-15, Bassel's B-06/B-07): research average asking price
    and best qualifying price. Imported lazily so billing has no hard import cycle with the agent package."""
    from ..agent.augmented import offer_to_listing
    from ..services.normalize import average_asking_price, best_qualifying_listing
    listings = [li for li in (offer_to_listing(o) for o in offers if o.get("card_id") == card_id) if li]
    ref = next((int(r["market_minor"]) for r in (card_entry.get("card") or {}).get("reference_prices") or []
                if (r.get("currency") or "").upper() == currency and r.get("market_minor")), None)
    nums = average_asking_price(listings, currency, None, ref)
    best, covers = best_qualifying_listing(listings, max(quantity, 1), currency, None, ref)
    cheapest, _ = best_qualifying_listing(listings, 10**9, currency, None, ref)  # J-35: cheapest qualifying, any stock
    return {"avg": nums["average_asking_price_minor"], "count": nums["comparable_listing_count"],
            "best": best["unit_price_minor"] if best else None, "covers": covers,
            "cheapest": cheapest["unit_price_minor"] if cheapest else None}


def _comparison(report: dict, lines: list[dict], cur: str) -> tuple[dict, list[dict]]:
    """D-16 saving (Jaime, 15:10): cards only, over the cards the research priced.
    market = Σ qty × research average asking price; ours = Σ qty × best price found; saving = market − ours.
    Delivery is shown apart (it is in the basket total the user actually pays). Cards without comparable
    listings are listed in `not_found` instead of silently dropping the whole comparison."""
    offers = report.get("offers") or []
    cards = report.get("cards") or {}
    market = ours = compared = 0
    not_found = []
    for ln in lines:
        cid, qty = ln["card_id"], ln["quantity"]
        r = _research_numbers(cards.get(cid) or {}, cid, qty, offers, cur)
        ln.update({"research_avg_unit_minor": r["avg"], "research_best_unit_minor": r["best"],
                   "best_covers_quantity": r["covers"], "comparable_listings": r["count"],
                   "best_line_minor": r["best"] * qty if r["best"] is not None else None, "stock_note": None,
                   "cheapest_unit_minor": r["cheapest"], "best_note": None})
        if r["avg"] is None or r["best"] is None:
            not_found.append({"card_id": cid, "name": ln.get("name"), "quantity": qty,
                              "reason": "no comparable listing found (none priced in " + cur + " for this exact card)"})
            continue
        compared += 1
        if r["covers"] and r["cheapest"] is not None and r["cheapest"] < r["best"]:
            # J-35: the best offer is the cheapest listing with enough stated stock, so it can sit above cheaper
            # listings (and even above the average): say why instead of looking like a bug.
            ln["best_note"] = (f"Cheapest listing that states at least {qty} in stock. Cheaper listings "
                               f"(from {_fmt(r['cheapest'], cur)} each) state less stock or don't say.")
        market += r["avg"] * qty
        ours += r["best"] * qty
        if ln["missing"]:
            not_found.append({"card_id": cid, "name": ln.get("name"), "quantity": ln["missing"],
                              "reason": f"only {ln['fulfilled']} of {qty} copies found in stock"})
        if ln["fulfilled"] and ln["items_minor"] is not None and ln["items_minor"] > r["best"] * ln["fulfilled"]:
            ln["stock_note"] = ("The best price doesn't cover every copy (a listing that doesn't state its stock "
                                "counts as 1 copy), so the other copies come from the next cheapest listings.")
    comparison = {
        "basis": "research_average_vs_best_price", "cards_only": True, "currency": cur,
        "cards_compared": compared, "cards_total": len(lines),
        "market_minor": market if compared else None,
        "ours_minor": ours if compared else None,
        "savings_minor": market - ours if compared else None,
    }
    return comparison, not_found


# ---------- gating ----------
def _unlock_row(s: Session, job_id: str) -> JobUnlock | None:
    return s.get(JobUnlock, job_id)


def access_level(s: Session, job: ResearchJob, user_id: str) -> str:
    if not pay_per_report() or job.mode != "deck":
        return "open"
    if plan(s, user_id)["plan"] == "pro":
        return "full"
    return "basket" if _unlock_row(s, job.id) else "preview"


def _strip_links(obj: Any) -> Any:
    """Remove every source link (any http(s) string, evidence lists) while keeping the shape."""
    if isinstance(obj, dict):
        return {k: _strip_links(v) for k, v in obj.items() if k != "evidence"}
    if isinstance(obj, list):
        return [_strip_links(x) for x in obj]
    if isinstance(obj, str) and obj.startswith(("http://", "https://")):
        return None
    return obj


def gate_report(s: Session, job: ResearchJob, user_id: str, body: dict | None) -> dict | None:
    """Return the report as the caller may see it. `open` returns the stored body unchanged."""
    if body is None:
        return None
    level = access_level(s, job, user_id)
    if level == "open":
        # Token model (D-14): nothing is hidden. Deck reports also get the per-card price summary the UI tabulates.
        if job.mode == "deck" and body.get("basket") is not None and "preview" not in body:
            return {**body, "locked": False, "preview": build_preview(body)}
        return body
    pl = plan(s, user_id)
    preview = build_preview(body)
    fee = quote_fee(preview, pl["plan"])
    access = {"level": level, "plan": pl["plan"], "fee": fee}
    if level == "preview":
        return {"locked": True, "mode": body.get("mode"), "data_label": body.get("data_label"),
                "stop_reason": body.get("stop_reason"), "metrics": body.get("metrics"),
                "limitations": body.get("limitations"), "preview": preview, "access": access}
    out = copy.deepcopy(body)
    unlock = _unlock_row(s, job.id)
    out.update({"locked": False, "unlocked_at": unlock.unlocked_at.isoformat() if unlock else None,
                "preview": preview, "access": access})
    if level == "basket":  # fee paid on the free plan: this basket only; the full source list is a Pro feature
        in_basket = {ln["offer_id"] for g in (out.get("basket") or {}).get("basket", []) for ln in g["lines"]}
        out["offers"] = [o for o in out.get("offers") or [] if o.get("offer_id") in in_basket]
        out["offers_hidden"] = len(body.get("offers") or []) - len(out["offers"])
        if not fee_config()["free_unlock_shows_links"]:
            out["basket"] = _strip_links(out.get("basket"))
            out["offers"] = _strip_links(out["offers"])
    return out


# ---------- unlock / checkout ----------
def unlock(s: Session, job_id: str, user_id: str, via: str, checkout_session_id: str | None = None,
           payment_ref: str | None = None, fee_minor: int | None = None, currency: str | None = None) -> bool:
    """Exactly once per job. Returns True if this call unlocked it."""
    if _unlock_row(s, job_id):
        return False
    try:
        with s.begin_nested():
            s.add(JobUnlock(job_id=job_id, user_id=user_id, via=via, checkout_session_id=checkout_session_id,
                            payment_ref=payment_ref, fee_minor=fee_minor, currency=currency))
    except IntegrityError:
        return False
    return True


def prepare_optimization_checkout(s: Session, user_id: str, job: ResearchJob | None, report_body: dict | None) -> dict:
    """Validate and quote. Returns {fee, product_id}. Raises BillingError."""
    if job is None or job.user_id != user_id:
        raise BillingError(404, "not_found", "research job not found")
    if job.mode != "deck":
        raise BillingError(400, "not_a_deck_job", "only deck optimizations are sold per report")
    if job.status != "succeeded" or report_body is None:
        raise BillingError(409, "not_ready", "the optimization is not finished yet", status=job.status)
    if _unlock_row(s, job.id):
        raise BillingError(409, "already_unlocked", "this optimization is already unlocked")
    pl = plan(s, user_id)
    if pl["plan"] == "pro":
        raise BillingError(409, "already_unlocked", "Pro plan: this optimization is already included")
    fee = quote_fee(build_preview(report_body), pl["plan"])
    return {"fee": fee, "product_id": optimization_product_id()}


def record_optimization_checkout(s: Session, cs: CheckoutSession, job_id: str, fee: dict) -> None:
    s.add(OptimizationCheckout(checkout_session_id=cs.id, job_id=job_id, user_id=cs.user_id,
                               fee_minor=fee["fee_minor"], currency=fee["currency"], fee_model=fee["model"]))


def custom_price_for(fee: dict) -> int:
    """Always charge exactly the quoted fee (CREEM `custom_price`, one-time products, >= 100 minor)."""
    return max(int(fee["fee_minor"]), 100)


# ---------- webhook handling ----------
def _id(x: Any) -> str | None:
    if isinstance(x, dict):
        return x.get("id")
    return str(x) if x else None


def handle_checkout_completed(s: Session, cs: CheckoutSession, obj: dict, mocked: bool) -> str | None:
    """Returns an outcome for our kinds, or None for credit packs (handled by the caller)."""
    if cs.pack not in (KIND_OPTIMIZATION, KIND_SUBSCRIPTION):
        return None
    product_id = _id(obj.get("product"))
    order = obj.get("order") or {}
    expected = optimization_product_id() if cs.pack == KIND_OPTIMIZATION else subscription_product_id()
    if not mocked and (not expected or product_id != expected or product_id != cs.product_id):
        return "rejected_product_mismatch"
    if order.get("status") not in (None, "paid"):
        return "rejected_unpaid"
    cs.status = "completed"
    cs.provider_checkout_id = cs.provider_checkout_id or obj.get("id")
    if cs.pack == KIND_OPTIMIZATION:
        oc = s.get(OptimizationCheckout, cs.id)
        if oc is None:
            return "rejected_unknown_checkout"
        created = unlock(s, oc.job_id, cs.user_id, "mock_payment" if mocked else "payment", cs.id,
                         str(order.get("id") or obj.get("id")), oc.fee_minor, oc.currency)
        return "unlocked" if created else "duplicate_unlock"
    sub_obj = obj.get("subscription")
    sub_id = _id(sub_obj) or (f"sub_mock_{cs.id}" if mocked else None)
    sub = s.get(Subscription, cs.user_id)
    if sub is None:
        sub = Subscription(user_id=cs.user_id, status="active")
        s.add(sub)
    sub.status = "active"
    sub.provider_subscription_id = sub_id
    sub.provider_customer_id = _id(obj.get("customer")) or sub.provider_customer_id
    sub.product_id = product_id or cs.product_id
    if isinstance(sub_obj, dict):
        sub.current_period_end = sub_obj.get("current_period_end_date") or sub.current_period_end
    return "subscribed"


_EVENT_STATUS = {"subscription.canceled": "canceled", "subscription.expired": "expired",
                 "subscription.paused": "paused", "subscription.past_due": "past_due",
                 "subscription.unpaid": "unpaid", "subscription.paid": "active", "subscription.active": "active",
                 "subscription.trialing": "trialing", "subscription.scheduled_cancel": "scheduled_cancel"}


def handle_subscription_event(s: Session, etype: str, obj: dict) -> str:
    sub_id = obj.get("id")
    sub = None
    if sub_id:
        sub = s.execute(select(Subscription).where(Subscription.provider_subscription_id == sub_id)).scalar_one_or_none()
    if sub is None and (cust := _id(obj.get("customer"))):
        sub = s.execute(select(Subscription).where(Subscription.provider_customer_id == cust)).scalar_one_or_none()
    if sub is None and (uid := (obj.get("metadata") or {}).get("user_id")):
        sub = s.get(Subscription, str(uid))
    if sub is None:
        return "ignored_unknown_subscription"
    expected = subscription_product_id()
    if expected and _id(obj.get("product")) not in (None, expected):
        return "rejected_product_mismatch"
    status = _EVENT_STATUS.get(etype) or obj.get("status") or sub.status
    if etype == "subscription.update" and obj.get("status"):
        status = obj["status"]
    sub.status = status
    sub.provider_subscription_id = sub.provider_subscription_id or sub_id
    sub.current_period_end = obj.get("current_period_end_date") or sub.current_period_end
    return "subscription_updated"


# ---------- reconciliation (J-28) ----------
# A webhook can be lost (forwarder down, wrong signing secret, server restarted). While a real CREEM checkout is
# pending, ask CREEM's test API whether it was paid; a paid one goes through the same exactly-once grant as the
# webhook (ledger key per checkout), so a late webhook afterwards is a no-op ("duplicate_checkout").
RECONCILE_EVERY_S = 5
RECONCILE_WINDOW = timedelta(hours=24)
_last_reconcile: dict[str, float] = {}


def reconcile_candidates(s: Session, user_id: str) -> list[dict]:
    """Paid CREEM checkouts of this user that our DB still has as pending. Network: one GET per pending checkout,
    at most every RECONCILE_EVERY_S seconds each. Errors are swallowed (the webhook path still works)."""
    if mock_payments():
        return []
    from ..integrations import creem
    cutoff = datetime.now(timezone.utc) - RECONCILE_WINDOW
    rows = s.execute(select(CheckoutSession).where(CheckoutSession.user_id == user_id,
                                                   CheckoutSession.status == "pending",
                                                   CheckoutSession.provider_checkout_id.is_not(None))).scalars().all()
    paid = []
    for cs in rows:
        created = cs.created_at if cs.created_at.tzinfo else cs.created_at.replace(tzinfo=timezone.utc)
        if cs.mocked or created < cutoff:
            continue
        t = time.monotonic()
        if t - _last_reconcile.get(cs.id, -1e9) < RECONCILE_EVERY_S:
            continue
        _last_reconcile[cs.id] = t
        try:
            obj = creem.get_checkout(cs.provider_checkout_id)
        except Exception:  # noqa: BLE001 - reconciliation is best effort
            continue
        if (obj.get("status") == "completed" and (obj.get("order") or {}).get("status") == "paid"
                and str(obj.get("request_id") or "") == cs.id and obj.get("mode", "test") == "test"):
            paid.append(obj)
    return paid
