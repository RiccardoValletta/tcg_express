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


def test_cached_cards_feed_the_deck_browser(client, monkeypatch, tmp_path):
    for cid in ("me6-135", "sv3pt5-4", "sv3pt5-199"):
        (tmp_path / f"{cid}.png").write_bytes(b"\x89PNG")
    (tmp_path / "empty-1.png").write_bytes(b"")
    monkeypatch.setattr(card_images, "CACHE_DIR", tmp_path)
    d = client.get("/v1/cards/cached").json()  # public
    ids = [c["catalog_id"] for c in d["cards"]]
    assert d["total"] == 3 and ids[:2] == ["sv3pt5-199", "sv3pt5-4"]  # demo cards first, in demo order
    assert ids[2] == "me6-135" and all(c["image"].endswith("/image") for c in d["cards"])


def test_deck_page_has_browser_pager_and_deck_panel(client):
    html = client.get("/app/flow.html").text
    for el in ('class="builder"', 'class="deckpanel"', 'id="pager"', 'id="pgPrev"', 'id="pgNext"', 'id="results"'):
        assert el in html, el
    js = client.get("/app/flow.js").text
    assert "/v1/cards/chase?limit=60" in js and "Type a card name above" in js  # fallbacks, never a bare "No card found"
    assert "PAGE_SIZE = 15" in js and "/v1/cards/cached" in js and 'class="trash"' in js and ">Remove<" not in js


def test_landing_cards_add_to_deck(client):
    """J-32: landing cards link to the deck builder with ?add=<id>; flow.js adds that card once and cleans the URL."""
    js = client.get("/app/landing.js").text
    assert "flow.html?add=" in js and 'sessionStorage.setItem("cs_add"' in js
    assert 'class="fan-link"' in client.get("/app/landing.html").text
    flow = client.get("/app/flow.js").text
    assert 'params.get("add")' in flow and "/v1/cards/${encodeURIComponent(addId)}" in flow
    # the fallback lookup used when sessionStorage is empty returns the fields the deck needs
    r = client.get("/v1/cards/sv3pt5-199", headers={"X-Demo-User": "landing"})
    assert r.status_code == 200 and r.json()["card_id"] == "sv3pt5-199" and r.json()["name"]


def test_nav_hides_live_mode_and_region_chip_but_keeps_demo_warning(client):
    """J-40: no 'Pokémon · US · USD' chip; the mode pill is hidden in live mode, shown for demo data / API offline."""
    for page in ("landing.html", "flow.html", "index.html"):
        assert "Pokémon · US · USD" not in client.get(f"/app/{page}").text, page
    js = client.get("/app/flow.js").text
    assert '(h.use_mocks ? "warn" : "muted hidden")' in js and '"demo data · simulated payments"' in js
    assert '$("mode").textContent = "API offline"; $("mode").className = "pill warn";' in js


def test_header_name_has_tcg_in_capitals_without_streak_cut(client):
    """J-40: header reads 'TCG express' (TCG in capitals) and the name has no mask cut."""
    for page in ("landing.html", "flow.html", "index.html", "card.html"):
        assert '<span class="brand-name"><span class="caps">TCG</span> Express</span>' in client.get(f"/app/{page}").text, page
    css = client.get("/app/styles.css").text
    assert ".brand-name .caps { text-transform: uppercase; }" in css and ".brand-name { -webkit-mask: none; mask: none; }" in css
