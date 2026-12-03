"""Pay-per-optimization unlock + Pro plan + fee engine (owner: Jaime). Fixture mode, mock checkout, signed webhooks."""
import hashlib
import hmac
import json
import uuid

import pytest

H = lambda user: {"X-Demo-User": user}  # noqa: E731
DECK = [{"catalog_id": "sv3pt5-4", "quantity": 4}, {"catalog_id": "sv3pt5-5", "quantity": 3},
        {"catalog_id": "sv3pt5-6", "quantity": 2}]


@pytest.fixture(autouse=True)
def _ppr(monkeypatch):
    monkeypatch.setenv("PAY_PER_REPORT", "true")
    for k in ("FEE_MODEL", "FEE_FLAT_MINOR", "FEE_PERCENT", "FEE_MIN_MINOR", "FEE_MAX_MINOR", "FREE_UNLOCK_SHOWS_LINKS"):
        monkeypatch.delenv(k, raising=False)


def _signed(ev):
    raw = json.dumps(ev).encode()
    return raw, {"creem-signature": hmac.new(b"whsec_test_secret", raw, hashlib.sha256).hexdigest(),
                 "content-type": "application/json"}


def _deck_job(client, user, max_credits=40):
    r = client.post("/v1/research", headers=H(user), json={
        "mode": "deck", "items": DECK, "max_credits": max_credits, "idempotency_key": uuid.uuid4().hex,
        "constraints": {"shipping_unknown": "estimate", "shipping_estimate_minor": 499}})
    assert r.status_code == 202, r.text
    assert r.json()["locked"] is True
    return r.json()["job_id"]


def _urls(obj):
    s = json.dumps(obj)
    return "http://" in s or "https://" in s


def test_deck_research_is_free_and_returns_locked_preview(client):
    jid = _deck_job(client, "ppr_ann")  # no credits granted: must still run
    j = client.get(f"/v1/research/{jid}", headers=H("ppr_ann")).json()
    assert j["status"] == "succeeded"
    rep = j["report"]
    assert rep["locked"] is True and rep["access"]["level"] == "preview"
    no_images = [{k: v for k, v in ln.items() if k != "image_url"} for ln in rep["preview"]["lines"]]
    assert "basket" not in rep and "offers" not in rep and not _urls(no_images)  # catalog image is not a source
    assert "seller" not in json.dumps(no_images)
    p = rep["preview"]
    assert p["basket_total_minor"] and p["baseline_total_minor"] and p["savings_minor"] is not None
    assert p["basket_total_minor"] == p["items_minor"] + p["delivery_minor"]
    assert {ln["card_id"] for ln in p["lines"]} == {d["catalog_id"] for d in DECK}
    assert all(ln["best_unit_minor"] is not None for ln in p["lines"])
    assert rep["access"]["fee"] == {"fee_minor": 199, "currency": "USD", "model": "flat", "waived": False,
                                    "why": "flat service fee per optimized basket"}
    # research allowance can't be spent elsewhere: nothing left available afterwards
    bal = client.get("/v1/credits", headers=H("ppr_ann")).json()
    assert bal["available"] == 0 and bal["reserved"] == 0
    # latest-result endpoint is gated the same way
    assert client.get("/v1/research-latest?mode=deck", headers=H("ppr_ann")).json()["report"]["locked"] is True


def test_pay_unlocks_exactly_once(client):
    jid = _deck_job(client, "ppr_bob")
    c1 = client.post("/v1/billing/checkout", headers=H("ppr_bob"), json={"job_id": jid}).json()
    c2 = client.post("/v1/billing/checkout", headers=H("ppr_bob"), json={"job_id": jid}).json()  # abandoned/retried
    assert c1["mocked"] is True and c1["fee"]["fee_minor"] == 199
    assert client.post(f"/v1/billing/mock-pay/{c1['checkout_id']}").json()["outcome"] == "unlocked"
    assert client.post(f"/v1/billing/mock-pay/{c1['checkout_id']}").json()["outcome"] == "duplicate"
    assert client.post(f"/v1/billing/mock-pay/{c2['checkout_id']}").json()["outcome"] == "duplicate_unlock"
    rep = client.get(f"/v1/research/{jid}", headers=H("ppr_bob")).json()["report"]
    assert rep["locked"] is False and rep["access"]["level"] == "basket" and rep["unlocked_at"]
    assert rep["basket"]["basket"] and all(ln["url"] for g in rep["basket"]["basket"] for ln in g["lines"])
    in_basket = {ln["offer_id"] for g in rep["basket"]["basket"] for ln in g["lines"]}
    assert {o["offer_id"] for o in rep["offers"]} == in_basket  # full source list is Pro-only
    r = client.post("/v1/billing/checkout", headers=H("ppr_bob"), json={"job_id": jid})
    assert r.status_code == 409 and r.json()["error"] == "already_unlocked"


def test_signed_webhook_resend_does_not_double_unlock(client):
    from app.db import session_scope
    from app.services.billing import JobUnlock
    from sqlalchemy import func, select

    jid = _deck_job(client, "ppr_cy")
    cid = client.post("/v1/billing/checkout", headers=H("ppr_cy"), json={"job_id": jid}).json()["checkout_id"]
    ev = {"id": "evt_ppr_1", "eventType": "checkout.completed",
          "object": {"id": "ch_x", "request_id": cid, "product": {"id": "mock"}, "order": {"id": "o1", "status": "paid"}}}
    # in fixture mode the session's product is "mock"; a real event must also carry the configured product id
    import os
    os.environ["CREEM_PRODUCT_OPTIMIZATION"] = "mock"
    try:
        raw, hd = _signed(ev)
        assert client.post("/v1/webhooks/creem", content=raw, headers=hd).json()["outcome"] == "unlocked"
        raw2, hd2 = _signed(dict(ev, id="evt_ppr_manual_resend"))
        assert client.post("/v1/webhooks/creem", content=raw2, headers=hd2).json()["outcome"] == "duplicate_unlock"
        bad = dict(ev, id="evt_ppr_wrong_product", object=dict(ev["object"], product={"id": "prod_other"}))
        raw3, hd3 = _signed(bad)
        assert client.post("/v1/webhooks/creem", content=raw3, headers=hd3).json()["outcome"] == "rejected_product_mismatch"
    finally:
        del os.environ["CREEM_PRODUCT_OPTIMIZATION"]
    with session_scope() as s:
        assert s.execute(select(func.count()).select_from(JobUnlock).where(JobUnlock.job_id == jid)).scalar() == 1


def test_other_user_cannot_buy_or_read(client):
    jid = _deck_job(client, "ppr_dan")
    r = client.post("/v1/billing/checkout", headers=H("ppr_mallory"), json={"job_id": jid})
    assert r.status_code == 404
    assert client.get(f"/v1/research/{jid}", headers=H("ppr_mallory")).status_code == 404


def test_pro_plan_waives_fee_and_sees_all_sources_then_cancel(client):
    assert client.get("/v1/billing/plan", headers=H("ppr_eve")).json()["plan"] == "free"
    sub = client.post("/v1/billing/subscribe", headers=H("ppr_eve")).json()
    assert client.post(f"/v1/billing/mock-pay/{sub['checkout_id']}").json()["outcome"] == "subscribed"
    assert client.get("/v1/billing/plan", headers=H("ppr_eve")).json()["plan"] == "pro"
    assert client.post("/v1/billing/subscribe", headers=H("ppr_eve")).status_code == 409
    jid = _deck_job(client, "ppr_eve")
    rep = client.get(f"/v1/research/{jid}", headers=H("ppr_eve")).json()["report"]
    assert rep["locked"] is False and rep["access"]["level"] == "full"
    assert rep["access"]["fee"]["waived"] is True and rep["access"]["fee"]["fee_minor"] == 0
    assert len(rep["offers"]) == rep["preview"]["offers_found"]  # every source, not just the basket
    r = client.post("/v1/billing/checkout", headers=H("ppr_eve"), json={"job_id": jid})
    assert r.status_code == 409
    raw, hd = _signed({"id": "evt_sub_cancel", "eventType": "subscription.canceled",
                       "object": {"id": f"sub_mock_{sub['checkout_id']}", "status": "canceled"}})
    assert client.post("/v1/webhooks/creem", content=raw, headers=hd).json()["outcome"] == "subscription_updated"
    assert client.get("/v1/billing/plan", headers=H("ppr_eve")).json()["plan"] == "free"
    assert client.get(f"/v1/research/{jid}", headers=H("ppr_eve")).json()["report"]["locked"] is True


def test_not_ready_and_card_mode(client, grant_credits):
    grant_credits("ppr_fay", 20, "ppr-fay-grant")
    r = client.post("/v1/research", headers=H("ppr_fay"), json={
        "mode": "card", "items": [{"catalog_id": "sv3pt5-199"}], "max_credits": 4, "idempotency_key": uuid.uuid4().hex})
    jid = r.json()["job_id"]
    assert r.json()["locked"] is False  # card mode unchanged: credits, open report
    assert client.get(f"/v1/research/{jid}", headers=H("ppr_fay")).json()["report"].get("locked") is None
    r = client.post("/v1/billing/checkout", headers=H("ppr_fay"), json={"job_id": jid})
    assert r.status_code == 400 and r.json()["error"] == "not_a_deck_job"


def test_fee_engine_is_switchable(monkeypatch):
    from app.services.billing import quote_fee

    p = {"savings_minor": 2000, "currency": "USD"}
    assert quote_fee(p, "free")["fee_minor"] == 199
    assert quote_fee(p, "pro") == {"fee_minor": 0, "currency": "USD", "model": "flat", "waived": True,
                                   "why": "Pro plan: no service fee"}
    monkeypatch.setenv("FEE_MODEL", "percent_of_savings")
    monkeypatch.setenv("FEE_PERCENT", "20")
    assert quote_fee(p, "free")["fee_minor"] == 400
    assert quote_fee({"savings_minor": 100, "currency": "USD"}, "free")["fee_minor"] == 100    # min (CREEM >= 100)
    assert quote_fee({"savings_minor": 99999, "currency": "USD"}, "free")["fee_minor"] == 1999  # max
    assert quote_fee({"savings_minor": None, "currency": "USD"}, "free")["fee_minor"] == 100
    assert quote_fee({"savings_minor": 5000, "currency": "EUR"}, "free")["fee_minor"] == 100    # no FX guessing


def test_free_unlock_can_hide_links(client, monkeypatch):
    monkeypatch.setenv("FREE_UNLOCK_SHOWS_LINKS", "false")
    jid = _deck_job(client, "ppr_gus")
    cid = client.post("/v1/billing/checkout", headers=H("ppr_gus"), json={"job_id": jid}).json()["checkout_id"]
    client.post(f"/v1/billing/mock-pay/{cid}")
    rep = client.get(f"/v1/research/{jid}", headers=H("ppr_gus")).json()["report"]
    assert rep["locked"] is False and not _urls(rep["basket"]) and not _urls(rep["offers"])


def test_demo_catalog_lists_every_replay_card(client):
    cards = client.get("/v1/cards/demo-catalog", headers=H("ppr_cat")).json()["cards"]
    assert len(cards) >= 10 and {"sv3pt5-25", "sv3pt5-151", "sv3pt5-6"} <= {c["catalog_id"] for c in cards}


def test_token_mode_deck_report_is_open_with_price_summary(client, monkeypatch):
    """D-14: with PAY_PER_REPORT off, a deck report is never locked, keeps every link, and carries the preview table."""
    monkeypatch.setenv("PAY_PER_REPORT", "false")
    import dataclasses
    from app.api import deps
    monkeypatch.setattr(deps, "settings", dataclasses.replace(deps.settings, signup_bonus_credits=100))
    h = {"X-Demo-User": "tok_user"}
    client.get("/v1/credits", headers=h)
    r = client.post("/v1/research", headers=h, json={"mode": "deck", "items": [{"catalog_id": "sv3pt5-4", "quantity": 2}],
                    "constraints": {"currency": "USD", "shipping_unknown": "estimate", "shipping_estimate_minor": 499},
                    "max_credits": 20, "idempotency_key": "tokenmode-1"})
    assert r.status_code == 202, r.text
    import time
    for _ in range(100):
        j = client.get(f"/v1/research/{r.json()['job_id']}", headers=h).json()
        if j["status"] in ("succeeded", "failed"):
            break
        time.sleep(0.05)
    rep = j["report"]
    assert j["status"] == "succeeded" and rep["locked"] is False and "access" not in rep
    assert rep["preview"]["lines"] and rep["preview"]["basket_total_minor"] is not None
    assert any(ln.get("url") for g in rep["basket"]["basket"] for ln in g["lines"])  # buy links are public
