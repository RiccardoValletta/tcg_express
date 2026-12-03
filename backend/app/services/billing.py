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

Per-card source unlock (J-18, D-10 revised; takes precedence over the per-basket gate when PAY_PER_CARD=true):
prices are free for everyone (price, shipping, condition, freshness, totals), but the *source* of a card (seller
identity, listing URL, eBay item id, evidence links, seller investigation) is paid. Pro subscribers see every
source; free users unlock the sources of chosen cards in one CREEM checkout (CARD_UNLOCK_FEE_MINOR per card,
total >= 100 minor). The signed webhook unlocks exactly those cards of that job once (PK job_id + card_id).
Access levels add "per_card" (free plan, some cards may be unlocked).

All settings are read from the environment at call time (tests flip them with monkeypatch).
"""
from __future__ import annotations

import copy
import os
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..db import Base
from ..models.orm import CheckoutSession, ResearchJob, now

KIND_OPTIMIZATION = "deck_optimization"   # CheckoutSession.pack value
KIND_SUBSCRIPTION = "pro_subscription"
KIND_CARD_UNLOCK = "card_unlock"
CREEM_MIN_PRICE_MINOR = 100  # CREEM custom_price minimum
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


class CardUnlock(Base):
    """One row per (job, card) whose sources were bought: the composite primary key makes it exactly-once."""
    __tablename__ = "card_unlocks"
    job_id: Mapped[str] = mapped_column(ForeignKey("research_jobs.id"), primary_key=True)
    card_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    via: Mapped[str] = mapped_column(String(16))  # payment | mock_payment
    checkout_session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    payment_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    unlocked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CardUnlockCheckout(Base):
    """Links a CREEM checkout session to the job + cards it unlocks and the fee quoted for it."""
    __tablename__ = "card_unlock_checkouts"
    checkout_session_id: Mapped[str] = mapped_column(ForeignKey("checkout_sessions.id"), primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("research_jobs.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    card_ids: Mapped[list] = mapped_column(JSON)
    fee_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))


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


def pay_per_report() -> bool:
    return _flag("PAY_PER_REPORT", False)


def optimization_product_id() -> str:
    return os.getenv("CREEM_PRODUCT_OPTIMIZATION", "")


def subscription_product_id() -> str:
    return os.getenv("CREEM_PRODUCT_SUBSCRIPTION", "")


def mock_payments() -> bool:
    """Simulated checkouts (mock-pay route). Defaults to USE_MOCKS; MOCK_PAYMENTS=false keeps fixture research
    but sends real CREEM test-mode checkouts (run.py --mock --creem): test the payment on known data."""
    from ..config import settings
    return _flag("MOCK_PAYMENTS", settings.use_mocks)


def pay_per_card() -> bool:
    return _flag("PAY_PER_CARD", False)


def card_unlock_product_id() -> str:
    return os.getenv("CREEM_PRODUCT_CARD_UNLOCK", "")


def research_is_free(mode: str) -> bool:
    """Research runs on a job-only allowance (no purchased credits) when we sell the result, not the steps."""
    return pay_per_card() or (pay_per_report() and mode == "deck")


def card_fee_config() -> dict:
    return {"per_card_minor": max(_int("CARD_UNLOCK_FEE_MINOR", 100), 1),
            "currency": (os.getenv("FEE_CURRENCY") or "USD").upper()}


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
def plan(s: Session, user_id: str) -> dict:
    sub = s.get(Subscription, user_id)
    active = bool(sub and sub.status in ACTIVE_SUB_STATUSES)
    return {"plan": "pro" if active else "free",
            "subscription": None if sub is None else {"status": sub.status, "current_period_end": sub.current_period_end}}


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


def quote_card_fee(n_cards: int, plan_name: str) -> dict:
    cfg = card_fee_config()
    base = {"model": "per_card", "per_card_minor": cfg["per_card_minor"], "cards": n_cards, "currency": cfg["currency"]}
    if plan_name == "pro":
        return {**base, "fee_minor": 0, "waived": True, "why": "Pro plan: every source included"}
    raw = cfg["per_card_minor"] * n_cards
    fee = max(raw, CREEM_MIN_PRICE_MINOR) if n_cards else 0
    why = f"{cfg['per_card_minor']} per card x {n_cards}" + (
        f" (CREEM minimum charge {CREEM_MIN_PRICE_MINOR})" if fee > raw else "")
    return {**base, "fee_minor": int(fee), "waived": False, "why": why}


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
    }


# ---------- gating ----------
def _unlock_row(s: Session, job_id: str) -> JobUnlock | None:
    return s.get(JobUnlock, job_id)


def unlocked_cards(s: Session, job_id: str) -> set[str]:
    return set(s.execute(select(CardUnlock.card_id).where(CardUnlock.job_id == job_id)).scalars())


def access_level(s: Session, job: ResearchJob, user_id: str) -> str:
    if pay_per_card():
        return "full" if plan(s, user_id)["plan"] == "pro" else "per_card"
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


_SOURCE_FIELDS = ("url", "seller_key", "seller_name", "external_id", "seller_reputation")


def _source_family(host: str | None) -> str:
    return "ebay" if host and "ebay." in host else "shop"


def _hide_source(offer: dict) -> dict:
    """Keep the price facts, drop who sells it and where (any link anywhere in the offer). The shop host is
    replaced by its family ("ebay" | "shop") so the source can't be looked up."""
    o = {k: v for k, v in offer.items() if k not in ("evidence", "seller_investigation")}
    if "source" in o:
        o["source"] = _source_family(o.get("source"))
    for k in _SOURCE_FIELDS:
        if k in o:
            o[k] = None
    o = _strip_links(o)
    o["evidence"] = []
    o["source_locked"] = True
    return o


def gate_report_per_card(s: Session, job: ResearchJob, user_id: str, body: dict, level: str) -> dict:
    pl = plan(s, user_id)
    cards = list((body.get("cards") or {}).keys())
    out = copy.deepcopy(body)
    if level == "full":
        locked: set[str] = set()
        unlocked = set(cards)
    else:
        unlocked = unlocked_cards(s, job.id) & set(cards)
        locked = set(cards) - unlocked
    card_of = {o.get("offer_id"): o.get("card_id") for o in body.get("offers") or []}
    if locked:
        out["offers"] = [_hide_source(o) if o.get("card_id") in locked else o for o in out.get("offers") or []]
        rk = out.get("ranking")
        if rk:
            rk["ranked"] = [_hide_source(o) if o.get("card_id") in locked else o for o in rk.get("ranked") or []]
            rk["excluded"] = [{**e, "url": None} if card_of.get(e.get("offer_id")) in locked else e
                              for e in rk.get("excluded") or []]
        b = out.get("basket")
        if b:
            for g in b.get("basket") or []:
                lines = g.get("lines") or []
                for ln in lines:
                    if ln.get("card_id") in locked:
                        ln["url"], ln["source_locked"] = None, True
                if lines and all(ln.get("card_id") in locked for ln in lines):
                    g["seller_key"], g["source_locked"] = None, True
        for cid in locked:  # price guides / reference pages are buy sources too; the catalog image stays
            entry = out["cards"][cid]
            image = (entry.get("card") or {}).get("image_url")
            entry = _strip_links(entry)
            if isinstance(entry.get("card"), dict):
                entry["card"]["image_url"] = image
            out["cards"][cid] = entry
    out.update({
        "locked": bool(locked),
        "preview": build_preview(body),  # link-free totals (the flow page renders these)
        "access": {"level": level, "plan": pl["plan"], "unlocked_cards": sorted(unlocked),
                   "locked_cards": sorted(locked), "card_fee": quote_card_fee(1, pl["plan"]),
                   "fee": quote_card_fee(len(locked), pl["plan"])},
    })
    return out


_URL = re.compile(r"https?://\S+")
_HOST = re.compile(r"\b(?:[a-z0-9-]+\.)+[a-z]{2,}\b", re.I)


def gate_events(s: Session, job: ResearchJob, user_id: str, events: list[dict], body: dict | None) -> list[dict]:
    """Progress messages name the shop host of each extracted listing. While any card of the job is still
    locked (or the report isn't ready yet), replace links with "[link hidden]" and hosts with their family."""
    if not pay_per_card() or access_level(s, job, user_id) == "full":
        return events
    cards = set((body or {}).get("cards") or {})
    if body is not None and cards and not (cards - unlocked_cards(s, job.id)):
        return events
    hide = lambda m: _HOST.sub(lambda h: _source_family(h.group(0).lower()), _URL.sub("[link hidden]", m))  # noqa: E731
    return [{**ev, "message": hide(ev.get("message") or "")} for ev in events]


def gate_report(s: Session, job: ResearchJob, user_id: str, body: dict | None) -> dict | None:
    """Return the report as the caller may see it. `open` returns the stored body unchanged."""
    if body is None:
        return None
    level = access_level(s, job, user_id)
    if level == "open":
        return body
    if pay_per_card():
        return gate_report_per_card(s, job, user_id, body, level)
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


def unlock_cards(s: Session, job_id: str, card_ids: list[str], user_id: str, via: str,
                 checkout_session_id: str | None = None, payment_ref: str | None = None) -> int:
    """Exactly once per (job, card). Returns how many cards this call unlocked."""
    created = 0
    for cid in card_ids:
        if s.get(CardUnlock, (job_id, cid)):
            continue
        try:
            with s.begin_nested():
                s.add(CardUnlock(job_id=job_id, card_id=cid, user_id=user_id, via=via,
                                 checkout_session_id=checkout_session_id, payment_ref=payment_ref))
            created += 1
        except IntegrityError:
            pass
    return created


def prepare_card_checkout(s: Session, user_id: str, job: ResearchJob | None, report_body: dict | None,
                          card_ids: list[str] | None) -> dict:
    """Validate and quote a per-card source unlock. `card_ids` None = every still-locked card.
    Returns {fee, card_ids, product_id}. Raises BillingError."""
    if job is None or job.user_id != user_id:
        raise BillingError(404, "not_found", "research job not found")
    if job.status != "succeeded" or report_body is None:
        raise BillingError(409, "not_ready", "the research is not finished yet", status=job.status)
    pl = plan(s, user_id)
    if pl["plan"] == "pro":
        raise BillingError(409, "already_unlocked", "Pro plan: every source is already included")
    cards = list((report_body.get("cards") or {}).keys())
    wanted = cards if card_ids is None else list(dict.fromkeys(card_ids))
    unknown = [c for c in wanted if c not in cards]
    if unknown:
        raise BillingError(400, "unknown_card", "card not in this research job", card_ids=unknown)
    done = unlocked_cards(s, job.id)
    todo = [c for c in wanted if c not in done]
    if not todo:
        raise BillingError(409, "already_unlocked", "these sources are already unlocked")
    return {"fee": quote_card_fee(len(todo), pl["plan"]), "card_ids": todo, "product_id": card_unlock_product_id()}


def record_card_checkout(s: Session, cs: CheckoutSession, job_id: str, card_ids: list[str], fee: dict) -> None:
    s.add(CardUnlockCheckout(checkout_session_id=cs.id, job_id=job_id, user_id=cs.user_id, card_ids=card_ids,
                             fee_minor=fee["fee_minor"], currency=fee["currency"]))


# ---------- webhook handling ----------
def _id(x: Any) -> str | None:
    if isinstance(x, dict):
        return x.get("id")
    return str(x) if x else None


def handle_checkout_completed(s: Session, cs: CheckoutSession, obj: dict, mocked: bool) -> str | None:
    """Returns an outcome for our kinds, or None for credit packs (handled by the caller)."""
    if cs.pack not in (KIND_OPTIMIZATION, KIND_SUBSCRIPTION, KIND_CARD_UNLOCK):
        return None
    product_id = _id(obj.get("product"))
    order = obj.get("order") or {}
    expected = {KIND_OPTIMIZATION: optimization_product_id(), KIND_SUBSCRIPTION: subscription_product_id(),
                KIND_CARD_UNLOCK: card_unlock_product_id()}[cs.pack]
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
    if cs.pack == KIND_CARD_UNLOCK:
        cc = s.get(CardUnlockCheckout, cs.id)
        if cc is None:
            return "rejected_unknown_checkout"
        n = unlock_cards(s, cc.job_id, list(cc.card_ids), cs.user_id, "mock_payment" if mocked else "payment",
                         cs.id, str(order.get("id") or obj.get("id")))
        return "unlocked" if n else "duplicate_unlock"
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
