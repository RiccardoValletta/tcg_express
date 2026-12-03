"""R-02: the real C1 producer (catalog CardCandidate -> CanonicalBasket) emits exactly the signed-off contract."""
import json
from pathlib import Path

from app import contracts as C
from app.api.canonical import basket_item_from_candidate, canonical_basket

FIXTURE = json.loads((Path(__file__).resolve().parents[2] / "contracts/fixtures/canonical_basket.demo.json").read_text())
KEYS = ("card_id", "card_id_issuer", "identifiers", "name", "set_id", "set_name", "number", "printed_total",
        "language", "rarity", "image_url", "quantity")


def _cards(client):
    return {c["catalog_id"]: c for c in client.get("/v1/cards/demo-catalog", headers={"X-Demo-User": "r02"}).json()["cards"]}


def test_every_demo_catalog_card_maps_to_a_valid_basket_item(client):
    cards = _cards(client)
    assert len(cards) >= 10
    for cid, cand in cards.items():
        item = basket_item_from_candidate(cand, 2)
        C.BasketItem.model_validate(item)
        assert (item["card_id"], item["quantity"], item["card_id_issuer"]) == (cid, 2, "pokemontcg.io")
        assert cid == f"{item['set_id']}-{item['number']}"        # set_id is the catalog set id, number has no '/165'


def test_demo_deck_matches_the_c1_fixture(client):
    cards = _cards(client)
    basket = canonical_basket([(cards[i["card_id"]], i["quantity"]) for i in FIXTURE["items"]])
    C.CanonicalBasket.model_validate(basket)
    assert [{k: i[k] for k in KEYS} for i in basket["items"]] == [{k: i[k] for k in KEYS} for i in FIXTURE["items"]]


def test_live_catalog_shape_gives_the_same_identity():
    # live pokemontcg.io puts the printed code ("MEW") in set_code; the demo catalog puts the set id there
    demo = {"catalog_id": "sv3pt5-6", "name": "Charizard ex", "set_name": "151", "set_code": "sv3pt5",
            "collector_number": "6", "printed_total": 165, "rarity": "Double Rare", "language": "en", "image_url": None}
    live = {**demo, "set_code": "MEW"}
    a, b = basket_item_from_candidate(demo, 1), basket_item_from_candidate(live, 1)
    assert a == b
    assert a["set_id"] == "sv3pt5"
    assert a["identifiers"] == [{"kind": "manufacturer", "issuer": "pokemon", "value": "MEW 006/165", "url": None}]


def test_unknown_printed_code_gives_no_invented_alias():
    cand = {"catalog_id": "xy1-1", "name": "Venusaur-EX", "set_name": "XY", "set_code": "xy1",
            "collector_number": "1", "printed_total": 146}
    item = basket_item_from_candidate(cand, 1)
    assert item["set_id"] == "xy1" and item["identifiers"] == []


def test_repeat_add_merges_quantities():
    cand = {"catalog_id": "sv3pt5-4", "name": "Charmander", "set_code": "sv3pt5", "collector_number": "4",
            "printed_total": 165}
    basket = canonical_basket([(cand, 3), (cand, 1)])
    assert [(i["card_id"], i["quantity"]) for i in basket["items"]] == [("sv3pt5-4", 4)]
