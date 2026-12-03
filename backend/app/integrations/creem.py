"""CREEM adapter (owner: Jaime). Test mode only.

Verified 2026-12-03 against docs.creem.io (docs/sponsors.md):
- Sandbox without account: POST https://test-api.creem.io/v1/sandboxes -> {apiKey, storeId, claimToken, expiresAt}.
- Auth header x-api-key. Base https://test-api.creem.io (test) / https://api.creem.io (live, refused here).
- POST /v1/checkouts {product_id, request_id, units, success_url, metadata} -> CheckoutEntity {id, checkout_url, status, ...}
- Webhook: header `creem-signature` = hex HMAC-SHA256(raw body, webhook secret). Retries keep event `id`;
  manual resends get a new `id` -> grant idempotency must key on the checkout/order, not only the event id.
- Redirect query params (checkout_id, order_id, signature...) are NOT proof of payment for us (spec §9).
- Native Customer Credits (/v1/customer-credits/accounts, credit/debit with idempotency_key) exist, but no
  reserve/hold primitive -> internal ledger is authoritative (docs/decisions.md ADR-004).
"""
from __future__ import annotations

import hashlib
import hmac
from typing import Any

import httpx

from ..config import USER_AGENT, settings


class CreemConfigError(RuntimeError):
    pass


def _client() -> httpx.Client:
    if not settings.creem_api_key:
        raise CreemConfigError("CREEM_API_KEY is not set (run scripts/sponsor_check.py creem --create-sandbox)")
    if not settings.creem_allow_live and not settings.creem_api_key.startswith("creem_test_"):
        raise CreemConfigError("refusing a non-test CREEM key: test mode only")
    return httpx.Client(
        base_url=settings.creem_base_url,
        headers={"x-api-key": settings.creem_api_key, "User-Agent": USER_AGENT},
        timeout=settings.http_timeout_s,
    )


def create_checkout(product_id: str, request_id: str, success_url: str, metadata: dict[str, Any],
                    custom_price: int | None = None) -> dict:
    """Returns {provider_checkout_id, checkout_url}. `custom_price` (minor units, >= 100, one-time products only)
    overrides the product price for this checkout: used for the service fee engine."""
    body: dict[str, Any] = {"product_id": product_id, "request_id": request_id, "units": 1,
                            "success_url": success_url, "metadata": metadata}
    if custom_price is not None:
        body["custom_price"] = int(custom_price)
    with _client() as c:
        r = c.post("/v1/checkouts", json=body)
        if r.status_code >= 400:
            raise RuntimeError(f"creem checkout {r.status_code}: {r.text[:300]}")
        body = r.json()
        return {"provider_checkout_id": body.get("id"), "checkout_url": body.get("checkout_url")}


def get_checkout(provider_checkout_id: str) -> dict:
    """Reconciliation (J-28): GET /v1/checkouts?checkout_id=... on the test API, server-side with our key.
    Verified live 2026-12-03 15:50: returns {id, status: "completed", request_id, mode: "test",
    order: {id, status: "paid", amount, currency}, product, metadata}."""
    with _client() as c:
        r = c.get("/v1/checkouts", params={"checkout_id": provider_checkout_id})
        if r.status_code >= 400:
            raise RuntimeError(f"creem get checkout {r.status_code}: {r.text[:300]}")
        return r.json()


def verify_signature(raw_body: bytes, signature_header: str | None, secret: str | None = None) -> bool:
    secret = secret if secret is not None else settings.creem_webhook_secret
    if not secret or not signature_header:
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())
