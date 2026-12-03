"""R-10: local card database search (no network)."""
import dataclasses

import pytest

from app.api import card_search as cs
from app.api import routes
from app.config import settings
from app.integrations import catalog

H = {"X-Demo-User": "r10"}


def ids(q, n=5):
    return [c["catalog_id"] for c in cs.search(q, n)["candidates"]]


def test_database_is_complete_and_identity_only():
    m = cs.meta()
    assert m["cards"] > 20000 and m["sets"] > 170
    c = cs.get("sv3pt5-6")
    assert (c["name"], c["set_code"], c["collector_number"], c["printed_total"]) == ("Charizard ex", "MEW", "6", 165)
    assert c["reference_prices"] == [] and c["image_url"].startswith("https://images.pokemontcg.io/")


def test_partial_names_and_ranking():
    assert all(cs.get(i)["name"] == "Pikachu" for i in ids("pik"))           # prefix search
    assert ids("Charizard ex 199/165") == ["sv3pt5-199"]                    # exact printing by number
    assert ids("Charmander (MEW) 4") == ["sv3pt5-4"]                         # printed set code
    assert "sv3pt5-151" in ids("mew 151")
    assert cs.get(ids("mew ex", 1)[0])["name"] == "Mew ex"                   # whole word before "Mewtwo ex"
    assert cs.get(ids("flabebe", 1)[0])["name"] == "Flabébé"                 # accents ignored
    assert all(i.startswith("sv3-") for i in ids("charizard obf"))          # set code as a word
    assert ids("zzzz") == []
    exes = ids("charizard ex", 10)
    assert len(exes) == len(set(exes)) >= 3                                  # distinct printings kept


@pytest.fixture()
def live(client, monkeypatch):
    # live mode with a 1-search upstream quota: the local DB must not hit the network nor spend that quota
    monkeypatch.setattr(routes, "settings", dataclasses.replace(settings, use_mocks=False, free_daily_searches=1))
    monkeypatch.setattr(catalog, "_get", lambda *a, **k: pytest.fail("no upstream catalog call expected"))
    return client


def test_search_endpoint_uses_local_db_without_quota(live):
    for q in ("pi", "pik", "pika", "pikac"):  # search-as-you-type isn't blocked by the upstream quota
        r = live.get("/v1/cards/search", params={"q": q}, headers=H)
        assert r.status_code == 200
        body = r.json()
        assert body["source"] == "local_catalog" and body["mocked"] is False and body["candidates"]


def test_beginner_deck_resolves_locally(live):
    text = "\n".join(["4 Charmander (MEW) 4", "2 Charmeleon (MEW) 5", "3 Charizard ex (OBF) 125",
                      "2 Pidgey (MEW) 16", "1 Pidgeotto (MEW) 17", "2 Pidgeot ex (OBF) 164"])
    items = live.post("/v1/deck/parse", json={"text": text}, headers=H).json()["items"]
    assert [i["candidates"][0]["catalog_id"] for i in items] == \
        ["sv3pt5-4", "sv3pt5-5", "sv3-125", "sv3pt5-16", "sv3pt5-17", "sv3-164"]
    assert not any(i["ambiguous"] for i in items)
