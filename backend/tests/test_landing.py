"""Landing page (J-26, owner: Jaime): GET /v1/cards/chase + root redirect + static page."""
import pytest

from app.api import card_images, card_search

pytestmark = pytest.mark.skipif(not card_search.available(), reason="local card database missing")


def test_chase_cards_are_rarest_tier_varied_and_labeled(client):
    d = client.get("/v1/cards/chase?limit=24").json()  # public: no user header
    cards = d["cards"]
    assert d["basis"] == "rarity" and "no prices" in d["note"] and len(cards) == 24
    names = [c["name"] for c in cards]
    assert len(names) == len(set(names))  # one printing per card name
    per_set = {}
    for c in cards:
        sid = c["catalog_id"].rsplit("-", 1)[0]
        per_set[sid] = per_set.get(sid, 0) + 1
        assert c["rarity"] in card_images.CHASE_TIERS[c["chase_tier"] - 1]
        assert c["image"] == f"/v1/cards/{c['catalog_id']}/image" and c["reference_prices"] == []
    assert max(per_set.values()) <= 3


def test_cached_art_comes_first(client, monkeypatch):
    first = client.get("/v1/cards/chase?limit=60").json()["cards"]
    pick = first[-1]["catalog_id"]  # pretend only the last card's art is cached
    monkeypatch.setattr(card_images, "cached_path", lambda cid: object() if cid == pick else None)
    cards = client.get("/v1/cards/chase?limit=60").json()["cards"]
    assert cards[0]["catalog_id"] == pick and cards[0]["cached"] is True
    assert all(c["cached"] is False for c in cards[1:])


def test_root_opens_landing_page(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/app/landing.html"
    page = client.get("/app/landing.html")
    assert page.status_code == 200 and 'href="flow.html"' in page.text and 'id="cta"' in page.text


def test_logo_links_to_landing_on_every_page(client):
    for page in ("landing.html", "flow.html", "card.html", "index.html"):
        html = client.get(f"/app/{page}").text
        assert '<a class="brand" href="landing.html"' in html, page
