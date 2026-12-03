"""R-12: the optional pokemontcg.io API key is sent as X-Api-Key only when configured."""
import dataclasses

import httpx

from app.config import settings
from app.integrations import catalog


def _capture(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, headers=None, **kw):
            seen["headers"] = dict(headers or {})

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, params=None):
            return httpx.Response(200, json={"data": []}, request=httpx.Request("GET", url))
    monkeypatch.setattr(catalog.httpx, "Client", FakeClient)
    return seen


def test_key_sent_when_configured(monkeypatch):
    seen = _capture(monkeypatch)
    monkeypatch.setattr(catalog, "settings", dataclasses.replace(settings, pokemontcg_api_key="test-key-123"))
    catalog.search_cards("Pikachu")
    assert seen["headers"]["X-Api-Key"] == "test-key-123"


def test_keyless_when_unset(monkeypatch):
    seen = _capture(monkeypatch)
    monkeypatch.setattr(catalog, "settings", dataclasses.replace(settings, pokemontcg_api_key=""))
    catalog.search_cards("Pikachu")
    assert "X-Api-Key" not in seen["headers"] and seen["headers"]["User-Agent"]
