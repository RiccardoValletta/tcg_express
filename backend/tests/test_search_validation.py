"""R-09: search + deck validation — ambiguous names, printings/variants, catalog failure, latency budget.
(Duplicate add in the UI: frontend/tests/deck_add.test.js, run by test_frontend_js.py.)"""
import dataclasses
import time

import pytest

from app import contracts as C
from app.api import card_search, routes
from app.config import settings
from app.integrations import catalog

H = {"X-Demo-User": "r09"}


@pytest.fixture()
def live(client, monkeypatch):
    monkeypatch.setattr(routes, "settings", dataclasses.replace(settings, use_mocks=False))
    monkeypatch.setattr(catalog, "_get", lambda *a, **k: pytest.fail("unexpected upstream catalog call"))
    return client


def parse(client, text):
    return client.post("/v1/deck/parse", json={"text": text}, headers=H).json()["items"]


def test_ambiguous_name_lists_every_printing_and_the_number_settles_it(live):
    cands = live.get("/v1/cards/search", params={"q": "Charizard ex"}, headers=H).json()["candidates"]
    ids = [c["catalog_id"] for c in cands]
    assert len(ids) == len(set(ids)) >= 3                                         # distinct printings, no dupes
    assert {"sv3pt5-6", "sv3-125"} <= set(ids) and len({c["set_name"] for c in cands}) >= 3
    exact = live.get("/v1/cards/search", params={"q": "Charizard ex (MEW) 6"}, headers=H).json()["candidates"]
    assert [c["catalog_id"] for c in exact] == ["sv3pt5-6"]


def test_deck_check_flags_ambiguous_lines_and_resolves_exact_ones(live):
    loose, exact, unknown = parse(live, "2 Charizard ex\n2 Charizard ex (MEW) 6\n1 Notacard zzz")
    assert loose["ambiguous"] is True and len(loose["candidates"]) >= 3          # user must pick the printing
    assert exact["ambiguous"] is False and exact["candidates"][0]["catalog_id"] == "sv3pt5-6"
    assert unknown["candidates"] == [] and unknown["ambiguous"] is True           # never a guessed card


def test_variants_are_not_invented(live):
    """The catalog has one entry per card number (no holo/reverse-holo split): variant stays null, never guessed."""
    card = live.get("/v1/cards/sv3pt5-6", headers=H).json()
    assert card["variant"] is None
    C.CanonicalCard.model_validate({**card, "variant": "reverseHolofoil"})       # the contract can carry one later


def test_catalog_down_in_deck_check_is_labeled(live, monkeypatch):
    monkeypatch.setattr(card_search, "available", lambda: False)                  # no local database...

    def down(*a, **k):
        raise RuntimeError("catalog unavailable: 502")
    monkeypatch.setattr(catalog, "search_cards", down)                            # ...and the upstream API is down
    known, unknown = parse(live, "2 Charizard ex (MEW) 6\n1 Venusaur")
    assert "catalog unavailable" in known["warning"] and "sv3pt5-6" in [c["catalog_id"] for c in known["candidates"]]
    assert unknown["candidates"] == [] and "catalog unavailable" in unknown["warning"]


def test_search_latency_budget(live):
    live.get("/v1/cards/search", params={"q": "warm up"}, headers=H)            # first call loads the database
    for q in ("pik", "charizard ex", "Charizard ex 199/165", "mew ex", "iono", "Pidgeot ex (OBF) 164"):
        t = time.perf_counter()
        assert live.get("/v1/cards/search", params={"q": q}, headers=H).status_code == 200
        assert time.perf_counter() - t < 1.0, q                                  # budget: < 1 s per search
