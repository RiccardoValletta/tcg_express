"""Per-card source unlock (J-18, owner: Jaime). Fixture mode, mock checkout, signed webhooks.

Free users see every price but no seller identity or listing link until they unlock that card via CREEM;
Pro sees every source. CREEM only sells this digital access, never the cards (D-07)."""
import hashlib
import hmac
import json
import os
import uuid

import pytest

H = lambda user: {"X-Demo-User": user}  # noqa: E731
DECK = [{"catalog_id": "sv3pt5-4", "quantity": 4}, {"catalog_id": "sv3pt5-5", "quantity": 3},
        {"catalog_id": "sv3pt5-6", "quantity": 2}]
SOURCE_KEYS = ("url", "seller_key", "seller_name", "external_id", "seller_reputation")


@pytest.fixture(autouse=True)
def _ppc(monkeypatch):
    monkeypatch.setenv("PAY_PER_CARD", "true")
    for k in ("CARD_UNLOCK_FEE_MINOR", "FEE_CURRENCY", "CREEM_PRODUCT_CARD_UNLOCK"):
        monkeypatch.delenv(k, raising=False)


def _signed(ev):
    raw = json.dumps(ev).encode()
    return raw, {"creem-signature": hmac.new(b"whsec_test_secret", raw, hashlib.sha256).hexdigest(),
                 "content-type": "application/json"}


def _job(client, user, mode="deck", items=DECK, max_credits=40):
    r = client.post("/v1/research", headers=H(user), json={
        "mode": mode, "items": items, "max_credits": max_credits, "idempotency_key": uuid.uuid4().hex,
        "constraints": {"shipping_unknown": "estimate", "shipping_estimate_minor": 499}})
    assert r.status_code == 202, r.text  # no credits granted: research must still run
    assert r.json()["locked"] is True
    return r.json()["job_id"]


def _report(client, user, jid):
    j = client.get(f"/v1/research/{jid}", headers=H(user)).json()
    assert j["status"] == "succeeded", j
    return j


def _has_link(obj):
    s = json.dumps(obj)
    return "http://" in s or "https://" in s


def _offers_of(rep, card_id):
    return [o for o in rep["offers"] if o["card_id"] == card_id]


def test_free_user_sees_prices_but_no_sources(client):
    jid = _job(client, "ppc_ann")
    j = _report(client, "ppc_ann", jid)
    rep = j["report"]
    assert rep["locked"] is True and rep["access"]["level"] == "per_card" and rep["access"]["plan"] == "free"
    assert rep["access"]["locked_cards"] == sorted(d["catalog_id"] for d in DECK)
    assert rep["access"]["unlocked_cards"] == []
    assert rep["access"]["fee"]["fee_minor"] == 300 and rep["access"]["card_fee"]["fee_minor"] == 100
    # prices stay visible
    assert rep["offers"] and all(o["price_minor"] is not None for o in rep["offers"])
    assert rep["basket"]["total_minor"] and rep["savings_minor"] is not None
    # sources are gone everywhere: offers, basket lines, seller groups, reference/comparable pages, events
    for o in rep["offers"]:
        assert all(o[k] is None for k in SOURCE_KEYS if k in o) and o["evidence"] == [] and o["source_locked"]
        assert o["source"] in ("ebay", "shop") and "seller_investigation" not in o
    assert not _has_link(rep["offers"]) and not _has_link(rep["basket"])
    assert all(g["seller_key"] is None for g in rep["basket"]["basket"])
    for entry in rep["cards"].values():
        img = entry["card"].pop("image_url")
        assert img  # the catalog art is not a source and stays visible
        assert not _has_link(entry)
    hosts = {".example", "ebay.com"}
    assert not any(h in e["message"] for e in j["events"] for h in hosts) and not _has_link(j["events"])


def test_unlock_one_card_exactly_once(client):
    jid = _job(client, "ppc_bob")
    c1 = client.post("/v1/billing/checkout", headers=H("ppc_bob"), json={"job_id": jid, "card_ids": ["sv3pt5-4"]}).json()
    assert c1["mocked"] is True and c1["card_ids"] == ["sv3pt5-4"]
    assert c1["fee"]["fee_minor"] == 100 and c1["fee"]["model"] == "per_card"
    c2 = client.post("/v1/billing/checkout", headers=H("ppc_bob"), json={"job_id": jid, "card_ids": ["sv3pt5-4"]}).json()
    assert client.post(f"/v1/billing/mock-pay/{c1['checkout_id']}").json()["outcome"] == "unlocked"
    assert client.post(f"/v1/billing/mock-pay/{c1['checkout_id']}").json()["outcome"] == "duplicate"
    assert client.post(f"/v1/billing/mock-pay/{c2['checkout_id']}").json()["outcome"] == "duplicate_unlock"
    j = _report(client, "ppc_bob", jid)
    rep = j["report"]
    assert rep["access"]["unlocked_cards"] == ["sv3pt5-4"] and rep["locked"] is True
    assert rep["access"]["fee"]["fee_minor"] == 200  # two cards still locked
    assert all(o["url"] and o["evidence"] for o in _offers_of(rep, "sv3pt5-4"))
    assert all(o["url"] is None for o in _offers_of(rep, "sv3pt5-5") + _offers_of(rep, "sv3pt5-6"))
    lines = [ln for g in rep["basket"]["basket"] for ln in g["lines"]]
    assert all(bool(ln["url"]) == (ln["card_id"] == "sv3pt5-4") for ln in lines)
    r = client.post("/v1/billing/checkout", headers=H("ppc_bob"), json={"job_id": jid, "card_ids": ["sv3pt5-4"]})
    assert r.status_code == 409 and r.json()["error"] == "already_unlocked"
    # paying for "the rest" (no card_ids) quotes only the still-locked cards, then the report is fully open
    c3 = client.post("/v1/billing/checkout", headers=H("ppc_bob"), json={"job_id": jid}).json()
    assert sorted(c3["card_ids"]) == ["sv3pt5-5", "sv3pt5-6"] and c3["fee"]["fee_minor"] == 200
    assert client.post(f"/v1/billing/mock-pay/{c3['checkout_id']}").json()["outcome"] == "unlocked"
    j = _report(client, "ppc_bob", jid)
    assert j["report"]["locked"] is False and all(o["url"] for o in j["report"]["offers"])
    assert any(".example" in e["message"] for e in j["events"])  # events are no longer redacted


def test_signed_webhook_resend_and_wrong_product(client, monkeypatch):
    from sqlalchemy import func, select

    from app.db import session_scope
    from app.services.billing import CardUnlock

    monkeypatch.setenv("CREEM_PRODUCT_CARD_UNLOCK", "prod_card_test")
    jid = _job(client, "ppc_cy")
    cid = client.post("/v1/billing/checkout", headers=H("ppc_cy"),
                      json={"job_id": jid, "card_ids": ["sv3pt5-5", "sv3pt5-6"]}).json()["checkout_id"]
    ev = {"id": "evt_ppc_1", "eventType": "checkout.completed",
          "object": {"id": "ch_c", "request_id": cid, "product": {"id": "prod_card_test"},
                     "order": {"id": "o_c", "status": "paid"}}}
    bad = dict(ev, id="evt_ppc_wrong", object=dict(ev["object"], product={"id": "prod_other"}))
    raw, hd = _signed(bad)
    assert client.post("/v1/webhooks/creem", content=raw, headers=hd).json()["outcome"] == "rejected_product_mismatch"
    raw, hd = _signed(ev)
    assert client.post("/v1/webhooks/creem", content=raw, headers=hd).json()["outcome"] == "unlocked"
    raw, hd = _signed(dict(ev, id="evt_ppc_manual_resend"))  # CREEM manual resend: new event id
    assert client.post("/v1/webhooks/creem", content=raw, headers=hd).json()["outcome"] == "duplicate_unlock"
    unpaid = dict(ev, id="evt_ppc_unpaid", object=dict(ev["object"], order={"id": "o2", "status": "pending"}))
    raw, hd = _signed(unpaid)
    assert client.post("/v1/webhooks/creem", content=raw, headers=hd).json()["outcome"] == "rejected_unpaid"
    with session_scope() as s:
        assert s.execute(select(func.count()).select_from(CardUnlock).where(CardUnlock.job_id == jid)).scalar() == 2


def test_unsigned_webhook_unlocks_nothing(client):
    jid = _job(client, "ppc_dee")
    cid = client.post("/v1/billing/checkout", headers=H("ppc_dee"), json={"job_id": jid}).json()["checkout_id"]
    ev = json.dumps({"id": "evt_forged", "eventType": "checkout.completed",
                     "object": {"id": "ch_f", "request_id": cid, "order": {"status": "paid"}}}).encode()
    r = client.post("/v1/webhooks/creem", content=ev, headers={"creem-signature": "00" * 32})
    assert r.status_code == 401
    assert _report(client, "ppc_dee", jid)["report"]["access"]["unlocked_cards"] == []
    # the success redirect is not proof of payment either
    client.get(f"/v1/billing/return?kind=optimization&job_id={jid}", follow_redirects=False)
    assert _report(client, "ppc_dee", jid)["report"]["access"]["unlocked_cards"] == []


def test_other_user_cannot_buy_or_read(client):
    jid = _job(client, "ppc_eli")
    assert client.post("/v1/billing/checkout", headers=H("ppc_mallory"), json={"job_id": jid}).status_code == 404
    assert client.get(f"/v1/research/{jid}", headers=H("ppc_mallory")).status_code == 404


def test_unknown_card_rejected(client):
    jid = _job(client, "ppc_fay")
    r = client.post("/v1/billing/checkout", headers=H("ppc_fay"), json={"job_id": jid, "card_ids": ["sv3pt5-199"]})
    assert r.status_code == 400 and r.json()["error"] == "unknown_card"


def test_card_mode_ranking_is_gated(client):
    jid = _job(client, "ppc_gus", mode="card", items=[{"catalog_id": "sv3pt5-199", "quantity": 1}], max_credits=12)
    rep = _report(client, "ppc_gus", jid)["report"]
    assert rep["locked"] is True and rep["ranking"]["ranked"]
    assert not _has_link(rep["ranking"]) and all(o["source_locked"] for o in rep["ranking"]["ranked"])
    assert all(o["landed_minor"] is not None for o in rep["ranking"]["ranked"])  # landed price still shown
    c = client.post("/v1/billing/checkout", headers=H("ppc_gus"), json={"job_id": jid}).json()
    assert c["fee"]["fee_minor"] == 100  # one card: per-card fee, at CREEM's 100 minimum
    client.post(f"/v1/billing/mock-pay/{c['checkout_id']}")
    rep = _report(client, "ppc_gus", jid)["report"]
    assert rep["locked"] is False and all(o["url"] for o in rep["ranking"]["ranked"])


def test_fee_respects_creem_minimum(client, monkeypatch):
    from app.services import billing

    monkeypatch.setenv("CARD_UNLOCK_FEE_MINOR", "49")
    q = billing.quote_card_fee(1, "free")
    assert q["fee_minor"] == 100 and "minimum" in q["why"]
    assert billing.quote_card_fee(3, "free")["fee_minor"] == 147
    assert billing.quote_card_fee(3, "pro") == {**billing.quote_card_fee(3, "pro"), "fee_minor": 0, "waived": True}


def test_pro_sees_every_source(client):
    sub = client.post("/v1/billing/subscribe", headers=H("ppc_hal")).json()
    assert client.post(f"/v1/billing/mock-pay/{sub['checkout_id']}").json()["outcome"] == "subscribed"
    jid = _job(client, "ppc_hal")
    j = _report(client, "ppc_hal", jid)
    rep = j["report"]
    assert rep["locked"] is False and rep["access"]["level"] == "full" and rep["access"]["fee"]["waived"]
    assert all(o["url"] for o in rep["offers"]) and any(".example" in e["message"] for e in j["events"])
    r = client.post("/v1/billing/checkout", headers=H("ppc_hal"), json={"job_id": jid})
    assert r.status_code == 409 and r.json()["error"] == "already_unlocked"
    plan = client.get("/v1/billing/plan", headers=H("ppc_hal")).json()
    assert plan["pay_per_card"] is True and plan["card_fee"]["waived"] is True


def test_real_creem_checkout_on_replay_data(client, monkeypatch):
    """run.py --mock --creem: fixture research, but a real CREEM test checkout (no mock-pay shortcut)."""
    from app.integrations import creem

    calls = []
    monkeypatch.setenv("MOCK_PAYMENTS", "false")
    monkeypatch.setenv("CREEM_PRODUCT_CARD_UNLOCK", "prod_card_test")
    monkeypatch.setattr(creem, "create_checkout", lambda *a, **kw: calls.append((a, kw)) or
                        {"provider_checkout_id": "ch_real", "checkout_url": "https://checkout.creem.io/ch_real"})
    jid = _job(client, "ppc_ivy")
    c = client.post("/v1/billing/checkout", headers=H("ppc_ivy"), json={"job_id": jid, "card_ids": ["sv3pt5-4"]}).json()
    assert c["mocked"] is False and c["checkout_url"].startswith("https://checkout.creem.io/")
    (args, kw), = calls
    assert args[0] == "prod_card_test" and kw["custom_price"] == 100 and kw["request_id"] == c["checkout_id"]
    assert kw["metadata"]["kind"] == "card_unlock" and kw["metadata"]["job_id"] == jid
    assert client.post(f"/v1/billing/mock-pay/{c['checkout_id']}").status_code == 404  # only the webhook unlocks
    ev = {"id": "evt_ppc_real", "eventType": "checkout.completed",
          "object": {"id": "ch_real", "request_id": c["checkout_id"], "product": {"id": "prod_card_test"},
                     "order": {"id": "o_real", "status": "paid"}}}
    raw, hd = _signed(ev)
    assert client.post("/v1/webhooks/creem", content=raw, headers=hd).json()["outcome"] == "unlocked"
    assert _report(client, "ppc_ivy", jid)["report"]["access"]["unlocked_cards"] == ["sv3pt5-4"]
