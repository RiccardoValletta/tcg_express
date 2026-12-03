"""End-to-end in fixture mode: research flow, budgets, ownership, webhook exactly-once, cancellation."""
import hashlib
import hmac
import json
import uuid

H = lambda user: {"X-Demo-User": user}  # noqa: E731


def research(client, user, mode, items, max_credits, **cons):
    return client.post("/v1/research", headers=H(user), json={
        "mode": mode, "items": items, "max_credits": max_credits,
        "idempotency_key": uuid.uuid4().hex, "constraints": cons})


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["use_mocks"] is True


def test_insufficient_credits_402(client):
    r = research(client, "poor", "card", [{"catalog_id": "sv3pt5-199"}], 5)
    assert r.status_code == 402 and r.json()["error"] == "insufficient_credits"


def test_single_card_report(client, grant_credits):
    grant_credits("alice", 20, "g-alice")
    r = research(client, "alice", "card", [{"catalog_id": "sv3pt5-199"}], 12)
    assert r.status_code == 202
    job = client.get(f"/v1/research/{r.json()['job_id']}", headers=H("alice")).json()
    assert job["status"] == "succeeded"
    rep = job["report"]
    assert rep["data_label"] == "fixture"
    assert all(e["mocked"] for e in job["events"] if e["action"] in ("search_listings", "extract_listing"))
    assert rep["ranking"]["ranked"], "expected ranked offers"
    assert any(x["reason"] == "landed_cost_unknown" for x in rep["ranking"]["excluded"])  # unknown shipping
    assert rep["limitations"]
    assert job["credits"]["used"] <= 12
    bal = client.get("/v1/credits", headers=H("alice")).json()
    assert bal["reserved"] == 0 and bal["available"] == 20 - job["credits"]["used"]


def test_budget_changes_action_count(client, grant_credits):
    grant_credits("bob", 100, "g-bob")
    counts = {}
    for budget in (3, 12):
        r = research(client, "bob", "card", [{"catalog_id": "sv3pt5-199"}], budget)
        job = client.get(f"/v1/research/{r.json()['job_id']}", headers=H("bob")).json()
        counts[budget] = job["report"]["metrics"]["actions"]
        assert job["credits"]["used"] <= budget
        if budget == 3:
            assert job["stop_reason"] == "budget_exhausted"
    assert counts[3] < counts[12]


def test_deck_optimization_and_savings(client, grant_credits):
    grant_credits("carol", 60, "g-carol")
    items = [{"catalog_id": "sv3pt5-4", "quantity": 4}, {"catalog_id": "sv3pt5-5", "quantity": 3},
             {"catalog_id": "sv3pt5-6", "quantity": 2}]
    r = research(client, "carol", "deck", items, 40)
    job = client.get(f"/v1/research/{r.json()['job_id']}", headers=H("carol")).json()
    rep = job["report"]
    assert rep["basket"]["status"] == "optimal" and rep["basket"]["partial"] is False
    assert rep["savings_minor"] is not None and rep["savings_minor"] >= 0
    assert rep["basket"]["total_minor"] <= rep["baseline"]["total_minor"]


def test_other_users_cannot_read_job(client, grant_credits):
    grant_credits("dave", 10, "g-dave")
    r = research(client, "dave", "card", [{"catalog_id": "sv3pt5-199"}], 3)
    jid = r.json()["job_id"]
    assert client.get(f"/v1/research/{jid}", headers=H("mallory")).status_code == 404
    assert client.post(f"/v1/research/{jid}/cancel", headers=H("mallory")).status_code == 404


def test_idempotent_research_request(client, grant_credits):
    grant_credits("erin", 10, "g-erin")
    body = {"mode": "card", "items": [{"catalog_id": "sv3pt5-199"}], "max_credits": 4, "idempotency_key": "same-key-123"}
    a = client.post("/v1/research", headers=H("erin"), json=body).json()
    b = client.post("/v1/research", headers=H("erin"), json=body).json()
    assert a["job_id"] == b["job_id"]


def _signed(body: dict, secret="whsec_test_secret"):
    raw = json.dumps(body).encode()
    return raw, {"creem-signature": hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(),
                 "content-type": "application/json"}


def test_webhook_signature_and_exactly_once(client):
    from app.config import settings
    from app.db import session_scope
    from app.models.orm import CheckoutSession, User
    from sqlalchemy import select

    client.get("/v1/credits", headers=H("frank"))
    with session_scope() as s:
        uid = s.execute(select(User.id).where(User.auth_subject == "dev:frank")).scalar_one()
        cs = CheckoutSession(user_id=uid, pack="credits_small", product_id="prod_test_small")
        s.add(cs)
        s.flush()
        csid = cs.id
    import os
    os.environ["CREEM_PRODUCT_CREDITS_SMALL"] = "prod_test_small"
    assert settings.pack_for_product("prod_test_small") == "credits_small"
    ev = {"id": "evt_1", "eventType": "checkout.completed",
          "object": {"id": "ch_1", "request_id": csid, "product": {"id": "prod_test_small"},
                     "order": {"id": "ord_1", "status": "paid"}, "metadata": {"user_id": uid}}}
    raw, hdrs = _signed(ev)
    assert client.post("/v1/webhooks/creem", content=raw, headers={**hdrs, "creem-signature": "00"}).status_code == 401
    assert client.post("/v1/webhooks/creem", content=raw, headers=hdrs).json()["outcome"] == "granted"
    assert client.post("/v1/webhooks/creem", content=raw, headers=hdrs).json()["outcome"] == "duplicate"
    resend = dict(ev, id="evt_manual_resend")  # manual resend: new event id, same checkout
    raw2, hdrs2 = _signed(resend)
    assert client.post("/v1/webhooks/creem", content=raw2, headers=hdrs2).json()["outcome"] == "duplicate_checkout"
    assert client.get("/v1/credits", headers=H("frank")).json()["available"] == 50


def test_mock_checkout_flow(client):
    r = client.post("/v1/billing/checkout", headers=H("gina"), json={"pack": "credits_small"}).json()
    assert r["mocked"] is True
    cid = r["checkout_id"]
    assert client.post(f"/v1/billing/mock-pay/{cid}").json()["outcome"] == "granted"
    assert client.post(f"/v1/billing/mock-pay/{cid}").json()["outcome"] == "duplicate"
    assert client.get("/v1/credits", headers=H("gina")).json()["available"] == 50


def test_cancel_queued_job_releases(client, grant_credits, monkeypatch):
    from app.agent import runner

    monkeypatch.setattr(runner, "submit", lambda job_id, sf=None: None)  # keep it queued
    grant_credits("hank", 10, "g-hank")
    jid = research(client, "hank", "card", [{"catalog_id": "sv3pt5-199"}], 8).json()["job_id"]
    assert client.get("/v1/credits", headers=H("hank")).json()["reserved"] == 8
    assert client.post(f"/v1/research/{jid}/cancel", headers=H("hank")).json()["status"] == "cancelled"
    b = client.get("/v1/credits", headers=H("hank")).json()
    assert b == {**b, "available": 10, "reserved": 0}


def test_failed_job_charges_nothing(client, grant_credits, monkeypatch):
    from app.optimizer import ranking

    def boom(*a, **k):
        raise RuntimeError("ranking crashed")

    monkeypatch.setattr(ranking, "rank_offers", boom)
    grant_credits("ivy", 10, "g-ivy")
    jid = research(client, "ivy", "card", [{"catalog_id": "sv3pt5-199"}], 6).json()["job_id"]
    job = client.get(f"/v1/research/{jid}", headers=H("ivy")).json()
    assert job["status"] == "failed"
    b = client.get("/v1/credits", headers=H("ivy")).json()
    assert b["available"] == 10 and b["reserved"] == 0


def test_latest_research_is_owner_scoped(client, grant_credits):
    assert client.get("/v1/research-latest?mode=deck", headers=H("nobody")).status_code == 404
    grant_credits("lara", 60, "g-lara")
    jid = research(client, "lara", "deck", [{"catalog_id": "sv3pt5-4", "quantity": 2}], 10).json()["job_id"]
    r = client.get("/v1/research-latest?mode=deck", headers=H("lara")).json()
    assert r["job_id"] == jid and r["report"]["mode"] == "deck"
    assert client.get("/v1/research-latest?mode=deck", headers=H("mallory")).status_code == 404
