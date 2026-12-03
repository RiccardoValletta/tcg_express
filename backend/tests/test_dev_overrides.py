"""DEV_TOKENS / DEV_PRO (testing shortcuts, owner: Jaime): off by default, labeled when on, never a payment."""


def _get(client, path, user):
    return client.get(path, headers={"X-Demo-User": user}).json()


def test_off_by_default(client):
    c = _get(client, "/v1/credits", "dev_off")
    p = _get(client, "/v1/billing/plan", "dev_off")
    assert c["available"] == 0 and p["plan"] == "free" and p["dev"] is None


def test_dev_tokens_tops_up_existing_users(client, monkeypatch):
    _get(client, "/v1/credits", "dev_tok")                 # user exists with 0 tokens
    monkeypatch.setenv("DEV_TOKENS", "200")
    assert _get(client, "/v1/credits", "dev_tok")["available"] == 200
    assert _get(client, "/v1/credits", "dev_tok")["available"] == 200   # a top-up, not a grant per request
    p = _get(client, "/v1/billing/plan", "dev_tok")
    assert p["plan"] == "free" and p["dev"] == {"pro": False, "tokens": 200}
    r = client.post("/v1/research", headers={"X-Demo-User": "dev_tok"}, json={
        "mode": "card", "items": [{"catalog_id": "sv3pt5-199", "quantity": 1}], "max_credits": 150,
        "idempotency_key": "dev-tokens-1"})
    assert r.status_code == 202, r.text                    # research runs without buying anything


def test_dev_tokens_rows_are_labeled_not_payments(client, monkeypatch):
    from app.db import SessionLocal
    from app.models.orm import CreditLedger
    monkeypatch.setenv("DEV_TOKENS", "50")
    _get(client, "/v1/credits", "dev_label")
    with SessionLocal() as s:
        rows = s.query(CreditLedger).filter(CreditLedger.idempotency_key.like("dev-topup:%")).all()
    assert rows and all(r.payment_ref is None and "testing only" in (r.note or "") for r in rows)


def test_dev_pro_gives_the_window_without_a_subscription(client, monkeypatch):
    monkeypatch.setenv("DEV_PRO", "true")
    p = _get(client, "/v1/billing/plan", "dev_pro")
    c = _get(client, "/v1/credits", "dev_pro")
    assert p["plan"] == "pro" and p["subscription"]["status"] == "dev_override" and p["dev"]["pro"] is True
    assert c["plan"] == "pro" and c["window"]["remaining"] == 60 and c["spendable"] == 60
