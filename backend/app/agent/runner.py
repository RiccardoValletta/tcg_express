"""Bounded research worker (owner: Bassel; credit hooks: Jaime).

Loop (spec §6): job is already reserved -> resolve cards -> policy picks next action -> budget/time/cancel
checks -> execute tool (fixture fallback labeled mocked) -> consume credits only for successful actions ->
record event -> stop -> deterministic ranking/optimization -> persist report -> settle (release unused).
If the job fails before a report exists, consumed credits are re-granted (no charge for failed work).
"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from sqlalchemy import func, select

from ..config import settings
from ..db import SessionLocal, session_scope
from ..models.orm import Evidence, JobEvent, Listing, Report, ResearchJob
from ..optimizer import basket, ranking
from ..services import credits
from ..services.normalize import dedupe
from . import policy, tools
from .augmented import _reference_minor

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "demo_fixtures.json"
REPLAY = Path(__file__).resolve().parents[2] / "fixtures" / "replay_deck.json"  # B-10a: captured live run
MAX_ACTIONS = 60
_executor = ThreadPoolExecutor(max_workers=settings.max_concurrent_jobs, thread_name_prefix="research")


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _fixtures() -> dict:
    """Fixture cards for offline mode and labeled fallback. A captured live replay (replay_deck.json, made by
    `python -m app.agent.capture_replay`) wins over the synthetic demo fixtures for the cards it covers."""
    cards = dict(_load(FIXTURES).get("cards") or {})
    cards.update(replay_cards())
    return cards


def replay_cards() -> dict:
    """Only complete entries (a card identity was captured); anything else keeps the demo fixture."""
    return {cid: v for cid, v in (_load(REPLAY).get("cards") or {}).items() if v.get("card")}


def replay_meta() -> dict:
    return _load(REPLAY).get("_meta") or {}


class Ctx:
    def __init__(self, job_id: str, session_factory):
        self.job_id = job_id
        self.sf = session_factory
        self.seq = 0
        self.lock = threading.Lock()
        self.fixtures = _fixtures()
        self.mocked_steps = 0
        self.live_steps = 0

    def event(self, action: str, status: str, message: str = "", reason: str | None = None,
              credits_: int = 0, mocked: bool = False, data: dict | None = None) -> None:
        with self.lock:
            self.seq += 1
            seq = self.seq
        with session_scope(self.sf) as s:
            s.add(JobEvent(job_id=self.job_id, seq=seq, action=action, status=status, reason_code=reason,
                           message=message, credits=credits_, mocked=mocked, data=data))


def submit(job_id: str, session_factory=None) -> None:
    _executor.submit(run_job, job_id, session_factory or SessionLocal)


def _call(ctx: Ctx, fn: Callable, fixture_fn: Callable[[], object] | None):
    """USE_MOCKS -> fixture, no network. Otherwise live; on error fall back to fixture (labeled) if one exists."""
    if settings.use_mocks:
        if fixture_fn is None:
            raise RuntimeError("no fixture for this call")
        return fixture_fn(), True, None
    try:
        return fn(), False, None
    except Exception as e:  # noqa: BLE001 - every live failure is reported in the event log
        if fixture_fn is not None:
            try:
                return fixture_fn(), True, f"live call failed ({type(e).__name__}: {str(e)[:160]}); using labeled fixture"
            except KeyError:
                pass
        raise


def run_job(job_id: str, session_factory=None) -> None:
    sf = session_factory or SessionLocal
    ctx = Ctx(job_id, sf)
    t0 = time.monotonic()
    with session_scope(sf) as s:
        job = s.get(ResearchJob, job_id)
        if job is None or job.status != "queued":
            return
        job.status, job.started_at = "running", datetime.now(timezone.utc)
        user_id, mode, budget = job.user_id, job.mode, job.budget_credits
        items, cons = job.input["items"], dict(job.constraints or {})
    ctx.event("start", "done", f"budget {budget} credits, mode {mode}")
    try:
        report = _research(ctx, user_id, mode, budget, items, cons, t0)
        with session_scope(sf) as s:
            report["metrics"]["latency_s"] = round(time.monotonic() - t0, 2)
            s.add(Report(job_id=job_id, body=report))
            job = s.get(ResearchJob, job_id)
            job.status = "cancelled" if report.get("cancelled") else "succeeded"
            job.stop_reason = report["stop_reason"]
            job.finished_at = datetime.now(timezone.utc)
            released = credits.settle(s, user_id, job_id)
        ctx.event("finish_report", "done", f"report ready; released {released} unused credits")
    except Exception as e:  # noqa: BLE001
        with session_scope(sf) as s:
            job = s.get(ResearchJob, job_id)
            job.status, job.error, job.finished_at = "failed", f"{type(e).__name__}: {e}"[:2000], datetime.now(timezone.utc)
            credits.settle(s, user_id, job_id)
            used = job.used_credits
            if used:
                credits.grant(s, user_id, used, key=f"failed-job-reimburse:{job_id}", note="job failed: no charge")
        ctx.event("finish_report", "error", f"job failed, all credits returned: {type(e).__name__}")


def _cancel_requested(sf, job_id: str) -> bool:
    with session_scope(sf) as s:
        return bool(s.get(ResearchJob, job_id).cancel_requested)


def _research(ctx: Ctx, user_id: str, mode: str, budget: int, items: list[dict], cons: dict, t0: float) -> dict:
    sf = ctx.sf
    cards: dict[str, policy.CardState] = {}
    # resolve_card (free; identities were confirmed by the user before paying)
    for it in items:
        cid = it["catalog_id"]
        card, mocked, note = _call(ctx, lambda cid=cid: tools.resolve_card(cid),
                                   (lambda cid=cid: ctx.fixtures[cid]["card"]) if cid in ctx.fixtures else None)
        cards[cid] = policy.CardState(
            card=card, quantity=int(it.get("quantity", 1)), currency=(cons.get("currency") or "USD"),
            estimate_shipping=(cons.get("shipping_unknown") == "estimate"
                               and cons.get("shipping_estimate_minor") is not None))
        if mocked:  # a fixture card identity makes the report mixed/fixture, never "live"
            ctx.mocked_steps += 1
        ctx.event("resolve_card", "done", note or f"{tools.card_label(card)}", "initial_discovery", 0, mocked,
                  {"catalog_id": cid})
    used, n_actions, stop = 0, 0, None
    deadline = t0 + settings.job_timeout_s
    while True:
        decision = policy.next_action(cards, mode)
        if isinstance(decision, policy.Stop):
            stop = decision.reason
            break
        a = decision
        if _cancel_requested(sf, ctx.job_id):
            stop = "cancelled"
            break
        if a.cost > budget - used:
            stop = "budget_exhausted"
            break
        if n_actions >= MAX_ACTIONS:
            stop = "action_limit"
            break
        if time.monotonic() > deadline:
            stop = "deadline"
            break
        n_actions += 1
        st = cards[a.card_id]
        ok, mocked, note, summary = _execute(ctx, a, st)
        cost = a.cost if ok else 0
        if cost:
            with session_scope(sf) as s:
                credits.consume(s, user_id, ctx.job_id, cost, key=f"consume:{ctx.job_id}:{n_actions}", note=a.name)
                s.get(ResearchJob, ctx.job_id).used_credits = used + cost
            used += cost
        if mocked:
            ctx.mocked_steps += 1
        elif ok:
            ctx.live_steps += 1
        ctx.event(a.name, "done" if ok else "error", (note + " | " if note else "") + summary, a.reason_code,
                  cost, mocked, {"card_id": a.card_id})
    ctx.event("stop", "done", f"stopped: {stop} after {n_actions} actions, {used}/{budget} credits", stop)

    # persist offers + evidence
    all_offers = []
    for cid, st in cards.items():
        st.offers = dedupe(st.offers)
        all_offers.extend(st.offers)
    _persist_offers(sf, ctx.job_id, all_offers)
    cons.setdefault("currency", "USD")
    body: dict = {
        "mode": mode, "stop_reason": stop, "cancelled": stop == "cancelled",
        "cards": {cid: {"card": st.card, "quantity": st.quantity, "comparables": st.comparables,
                        "reference_prices": st.card.get("reference_prices", [])} for cid, st in cards.items()},
        "offers": all_offers,
        "limitations": _limitations(cards, cons) + _replay_note(ctx, cards),
        "metrics": {"actions": n_actions, "credits_used": used, "credits_budget": budget,
                    "live_steps": ctx.live_steps, "mocked_steps": ctx.mocked_steps,
                    "llm_tokens": sum(((o.get("llm_usage") or {}).get("input_tokens", 0)
                                       + (o.get("llm_usage") or {}).get("output_tokens", 0)) for o in all_offers)},
        "data_label": "fixture" if ctx.live_steps == 0 else ("mixed" if ctx.mocked_steps else "live"),
    }
    if mode == "card":
        (cid, st), = cards.items()
        body["ranking"] = ranking.rank_offers(st.offers, cons, reference_minor=_reference_minor(st.card, cons["currency"]))
    else:
        demand = {cid: st.quantity for cid, st in cards.items()}
        sol = basket.solve(demand, all_offers, cons)
        base = basket.baseline_cheapest_per_card(demand, all_offers, cons)
        body["basket"] = sol
        body["baseline"] = base
        body["savings_minor"] = (base["total_minor"] - sol["total_minor"]
                                 if base.get("total_minor") is not None and sol.get("total_minor") is not None
                                 and not sol.get("partial") else None)
        ctx.event("optimize_basket", "done",
                  f"solver {sol['status']}; total {sol.get('total_minor')} vs baseline {base.get('total_minor')}",
                  None, 0, False)
    return body


def _execute(ctx: Ctx, a: policy.Action, st: policy.CardState) -> tuple[bool, bool, str | None, str]:
    fx = ctx.fixtures.get(a.card_id)
    try:
        if a.name == "search_listings":
            variant = a.args["variant"]
            res, mocked, note = _call(ctx, lambda: tools.search_listings(st.card, variant),
                                      (lambda: fx["search"][variant]) if fx else None)
            st.searches_done.add(variant)
            known = {c["url"] for c in st.candidates}
            st.candidates.extend(c for c in res if c["url"] not in known)
            return True, mocked, note, f"{len(res)} candidate listings ({variant})"
        if a.name == "extract_listing":
            cand = a.args["candidate"]
            st.extracted_urls.add(cand["url"])

            def fixture():
                e = fx["extractions"][cand["url"]]
                return tools.build_offer(st.card, cand, dict(e["ex"]), e["page_text"], retrieved_via="fixture")

            offer, mocked, note = _call(ctx, lambda: tools.extract_listing(st.card, cand), fixture if fx else None)
            offer["mocked"] = mocked
            st.offers.append(offer)
            p = offer.get("price_minor")
            return True, mocked, note, (f"{offer['source']}: {p / 100 if p is not None else '?'} {offer.get('currency') or ''}"
                                        f" match={offer['match_confidence']}")
        if a.name == "investigate_seller":
            st.investigated.add(a.args["offer_id"])
            offer = next(o for o in st.offers if o["offer_id"] == a.args["offer_id"])
            res, mocked, note = _call(ctx, lambda: tools.investigate_seller(offer),
                                      (lambda: fx["sellers"].get(offer["offer_id"]) or
                                       {"offer_id": offer["offer_id"], "evidence": [], "summary": "fixture: no seller data"})
                                      if fx else None)
            offer.setdefault("seller_investigation", res)
            return True, mocked, note, res.get("summary", "")
        if a.name == "find_comparables":
            st.comparables_done = True
            res, mocked, note = _call(ctx, lambda: tools.find_comparables(st.card),
                                      (lambda: fx["comparables"]) if fx else None)
            st.comparables = res
            return True, mocked, note, f"{len(res)} price-guide pages (aggregates, not completed sales)"
        raise ValueError(f"unknown action {a.name}")
    except Exception as e:  # noqa: BLE001 - a failed action is free and visible
        if a.name == "search_listings":
            st.searches_done.add(a.args["variant"])
        if a.name == "find_comparables":
            st.comparables_done = True
        return False, False, None, f"failed: {type(e).__name__}: {str(e)[:200]}"


def _limitations(cards: dict[str, policy.CardState], cons: dict) -> list[str]:
    out = ["Prices are asking prices observed on listing pages, not completed-sale history.",
           "Some eBay data comes from Keenable's indexed copies; the listing may have changed or ended. Check the link.",
           "Seller assessment uses public feedback evidence only; no authenticity verification is performed."]
    if any(o.get("shipping_minor") is None for st in cards.values() for o in st.offers):
        out.append("Some offers have unknown shipping; they are excluded or shown with a labeled estimate.")
    if any(o.get("quantity") is None for st in cards.values() for o in st.offers):
        out.append("Stock is unknown for some offers; the optimizer assumes 1 available copy.")
    return out


def _replay_note(ctx: Ctx, cards: dict[str, policy.CardState]) -> list[str]:
    """Say so when mocked steps replayed a captured live run (not live, but recorded real evidence)."""
    if not ctx.mocked_steps or not any(cid in replay_cards() for cid in cards):
        return []
    at = replay_meta().get("captured_at") or "unknown time"
    return [f"Replay: offers were recorded from a live Keenable run at {at}; prices and stock may have changed since."]


def _persist_offers(sf, job_id: str, offers: list[dict]) -> None:
    with session_scope(sf) as s:
        for o in offers:
            ev_ids = []
            for ev in o.get("evidence", []):
                e = Evidence(job_id=job_id, url=ev["url"], field=ev["field"], value=ev["value"],
                             source_type=ev["source_type"], confidence=ev["confidence"])
                s.add(e)
                s.flush()
                ev_ids.append(e.id)
            obs = o.get("observed_at")
            s.add(Listing(job_id=job_id, card_catalog_id=o["card_id"], source=o["source"], seller_key=o.get("seller_key"),
                          url=o["url"], external_id=o["external_id"], price_minor=o.get("price_minor"),
                          currency=o.get("currency"), condition=o.get("condition"), grade=o.get("grade"),
                          language=o.get("language"), quantity=o.get("quantity"), shipping_minor=o.get("shipping_minor"),
                          match_confidence=o.get("match_confidence", 0),
                          observed_at=datetime.fromisoformat(obs.replace("Z", "+00:00")) if obs else None,
                          evidence_ids=ev_ids))


def next_seq(s, job_id: str) -> int:  # pragma: no cover - helper for API pagination
    return s.execute(select(func.max(JobEvent.seq)).where(JobEvent.job_id == job_id)).scalar() or 0
