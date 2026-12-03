"""R-05a: GET /v1/cards/search — hit, empty, validation, rate limits, demo mode, catalog-down fallback (labeled)."""
import dataclasses
import time

import pytest

from app.api import card_search, deps, routes
from app.config import settings
from app.integrations import catalog


def H(user):
    return {"X-Demo-User": user}


def search(client, q, user):
    return client.get("/v1/cards/search", params={"q": q}, headers=H(user))


@pytest.fixture()
def live(client, monkeypatch):
    """Live mode (USE_MOCKS=false) with the local card database; any upstream catalog call fails the test."""
    monkeypatch.setattr(routes, "settings", dataclasses.replace(settings, use_mocks=False, free_daily_searches=2))
    monkeypatch.setattr(catalog, "_get", lambda *a, **k: pytest.fail("unexpected upstream catalog call"))
    return client


@pytest.fixture()
def no_local_db(live, monkeypatch):
    """The local database file is missing: the endpoint falls back to the upstream API (mocked here)."""
    monkeypatch.setattr(card_search, "available", lambda: False)
    return live


def test_hit_returns_the_exact_printing(live):
    r = search(live, "Charizard ex 199/165", "s_hit")
    assert r.status_code == 200
    b = r.json()
    assert b["query"] == {"name": "Charizard ex", "number": "199", "set": None}
    assert [c["catalog_id"] for c in b["candidates"]] == ["sv3pt5-199"]
    assert (b["mocked"], b["source"]) == (False, "local_catalog") and b["catalog_built_at"]
    c = b["candidates"][0]
    assert c["image_url"].startswith("https://") and c["reference_prices"] == []  # identity only, prices come from research


def test_empty_result_is_200_with_no_candidates(live):
    r = search(live, "zzzz nothing", "s_empty")
    assert r.status_code == 200 and r.json()["candidates"] == [] and r.json()["mocked"] is False


def test_query_too_short_is_a_validation_error(live):
    r = search(live, "a", "s_short")
    assert r.status_code == 422 and r.json()["error"] == "validation_error"


def test_local_search_has_its_own_generous_limit(live):
    for q in ("pi", "pik", "pika"):  # above the upstream quota (2): local search doesn't spend it
        assert search(live, q, "s_local").status_code == 200
    now = time.monotonic()
    deps.limiter.hits[("search_local", "s_local")].extend([now] * 600)  # simulate 600 searches this hour
    r = search(live, "pikac", "s_local")
    assert r.status_code == 429 and "rate_limited" in r.text


def test_demo_mode_searches_only_cards_with_demo_offers(client):
    b = search(client, "pik", "s_demo").json()
    assert b["mocked"] is True and [c["catalog_id"] for c in b["candidates"]] == ["sv3pt5-25"]


def test_without_local_db_the_upstream_result_is_live_and_cached(no_local_db, monkeypatch):
    calls = []
    monkeypatch.setattr(catalog, "search_cards",
                        lambda name, set_hint=None, number=None, limit=10: calls.append(name) or [card_search.get("sv3pt5-6")])
    first = search(no_local_db, "Charizard ex #6", "s_up").json()
    again = search(no_local_db, "Charizard ex #6", "s_up").json()
    assert first["mocked"] is False and first["cached"] is False and again["cached"] is True and len(calls) == 1


def test_without_local_db_the_upstream_quota_applies(no_local_db, monkeypatch):
    monkeypatch.setattr(catalog, "search_cards", lambda *a, **k: [])
    assert [search(no_local_db, q, "s_quota").status_code for q in ("aa", "bb", "cc")] == [200, 200, 429]


def test_catalog_down_falls_back_to_labeled_demo_cards(no_local_db, monkeypatch):
    def down(*a, **k):
        raise RuntimeError("catalog unavailable: 502")
    monkeypatch.setattr(catalog, "search_cards", down)
    b = search(no_local_db, "Charizard ex", "s_down").json()
    assert b["mocked"] is True and "catalog unavailable" in b["warning"]
    assert {c["catalog_id"] for c in b["candidates"]} >= {"sv3pt5-6", "sv3pt5-199"}
    r = search(no_local_db, "Venusaur", "s_down")  # nothing in the demo cards either -> honest error, not fake data
    assert r.status_code == 502 and r.json()["error"] == "catalog_unavailable"
