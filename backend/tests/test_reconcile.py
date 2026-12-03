"""J-28: a paid CREEM checkout whose webhook never arrived is granted when the user's balance is read
(server-side GET of the checkout from CREEM's test API), exactly once, and a late webhook is then a no-op."""
import hashlib
import hmac
import json

import pytest

from app.services import billing

H = lambda user: {"X-Demo-User": user}  # noqa: E731
PRODUCT = "prod_test_pack"


def _signed(ev):
    raw = json.dumps(ev).encode()
    return raw, {"creem-signature": hmac.new(b"whsec_test_secret", raw, hashlib.sha256).hexdigest(),
                 "content-type": "application/json"}


@pytest.fixture()
def real_checkout(monkeypatch, client, grant_credits):
    """A pending, non-mocked pack checkout as if created against CREEM test mode."""
    from app.db import session_scope
    from app.models.orm import CheckoutSession

    monkeypatch.setenv("MOCK_PAYMENTS", "false")
    monkeypatch.setenv("CREEM_PRODUCT_CREDITS_SMALL", PRODUCT)
    monkeypatch.setattr(billing, "RECONCILE_EVERY_S", 0)

    def make(user, provider_id):
        uid = grant_credits(user, 1, f"seed-{user}-{provider_id}")
        with session_scope() as s:
            cs = CheckoutSession(user_id=uid, pack="credits_small", product_id=PRODUCT, mocked=False,
                                 provider_checkout_id=provider_id)
            s.add(cs)
            s.flush()
            return cs.id
    return make


def _creem_says(monkeypatch, state: dict):
    from app.integrations import creem
    calls = []

    def fake(provider_id):
        calls.append(provider_id)
        return state[provider_id]
    monkeypatch.setattr(creem, "get_checkout", fake)
    return calls


def _paid(provider_id, cs_id):
    return {"id": provider_id, "status": "completed", "mode": "test", "request_id": cs_id,
            "product": {"id": PRODUCT}, "order": {"id": "ord_1", "status": "paid", "amount": 499, "currency": "EUR"}}


def test_paid_checkout_without_webhook_is_granted_once(client, real_checkout, monkeypatch):
    cs_id = real_checkout("rec-ann", "ch_lost_webhook")
    _creem_says(monkeypatch, {"ch_lost_webhook": _paid("ch_lost_webhook", cs_id)})
    assert client.get("/v1/credits", headers=H("rec-ann")).json()["available"] == 1 + 50
    assert client.get("/v1/credits", headers=H("rec-ann")).json()["available"] == 51  # no double grant
    # the webhook arrives late: same checkout -> no second grant
    raw, hdrs = _signed({"id": "evt_late", "eventType": "checkout.completed", "object": _paid("ch_lost_webhook", cs_id)})
    r = client.post("/v1/webhooks/creem", content=raw, headers=hdrs)
    assert r.json()["outcome"] in ("duplicate_checkout", "duplicate")
    assert client.get("/v1/credits", headers=H("rec-ann")).json()["available"] == 51


def test_unpaid_checkout_grants_nothing(client, real_checkout, monkeypatch):
    cs_id = real_checkout("rec-bob", "ch_open")
    _creem_says(monkeypatch, {"ch_open": {"id": "ch_open", "status": "pending", "mode": "test", "request_id": cs_id}})
    assert client.get("/v1/credits", headers=H("rec-bob")).json()["available"] == 1


def test_checkout_for_another_session_is_ignored(client, real_checkout, monkeypatch):
    real_checkout("rec-cat", "ch_mixup")
    _creem_says(monkeypatch, {"ch_mixup": _paid("ch_mixup", "someone-elses-session")})
    assert client.get("/v1/credits", headers=H("rec-cat")).json()["available"] == 1


def test_creem_errors_dont_break_the_balance(client, real_checkout, monkeypatch):
    from app.integrations import creem
    real_checkout("rec-dan", "ch_down")

    def boom(_):
        raise RuntimeError("creem down")
    monkeypatch.setattr(creem, "get_checkout", boom)
    assert client.get("/v1/credits", headers=H("rec-dan")).status_code == 200


def test_mock_payments_never_call_creem(client, real_checkout, monkeypatch):
    real_checkout("rec-eve", "ch_mock")
    calls = _creem_says(monkeypatch, {})
    monkeypatch.setenv("MOCK_PAYMENTS", "true")
    client.get("/v1/credits", headers=H("rec-eve"))
    assert calls == []
