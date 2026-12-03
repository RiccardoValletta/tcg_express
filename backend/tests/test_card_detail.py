"""R-05b: GET /v1/cards/{card_id} -> one C1 CanonicalCard."""
from app import contracts as C

H = {"X-Demo-User": "r05b"}


def test_known_card_is_a_canonical_card(client):
    r = client.get("/v1/cards/sv3pt5-6", headers=H)
    assert r.status_code == 200
    card = C.CanonicalCard.model_validate(r.json()).model_dump()
    assert (card["card_id"], card["card_id_issuer"], card["name"], card["set_id"], card["number"], card["printed_total"]) == \
        ("sv3pt5-6", "pokemontcg.io", "Charizard ex", "sv3pt5", "6", 165)
    assert card["identifiers"] == [{"kind": "manufacturer", "issuer": "pokemon", "value": "MEW 006/165", "url": None}]
    assert "quantity" not in r.json() and "reference_prices" not in r.json()     # identity only


def test_any_card_in_the_local_database_works(client):
    r = client.get("/v1/cards/base1-4", headers=H)
    assert r.status_code == 200 and r.json()["name"] == "Charizard" and r.json()["set_name"] == "Base"


def test_unknown_card_is_404_and_routes_dont_collide(client):
    assert client.get("/v1/cards/nope-999", headers=H).status_code == 404
    assert client.get("/v1/cards/search", params={"q": "pik"}, headers=H).status_code == 200   # still the search route
    assert client.get("/v1/cards/demo-catalog", headers=H).status_code == 200
