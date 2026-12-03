"""J-31: booster contents for the research animation: slots by rarity from the deck card's own set."""
from app.api import card_images, routes


def test_pack_pool_slots_come_from_the_set(client, monkeypatch):
    warmed = []
    monkeypatch.setattr(card_images, "prefetch", lambda ids, **kw: warmed.append(ids))
    monkeypatch.setattr(routes, "_PACK_WARMED", set())
    d = client.get("/v1/cards/pack-pool?set_id=sv3pt5").json()
    assert d["set_id"] == "sv3pt5"
    assert len(d["common"]) >= 4 and len(d["uncommon"]) >= 3 and len(d["energy"]) >= 1
    assert all(c["catalog_id"].startswith("sv3pt5-") and c["rarity"] == "Common" for c in d["common"])
    assert d["rare"] and all(c["rarity"] not in ("Common", "Uncommon") for c in d["rare"])
    assert all(c["rarity"] == "Uncommon" for c in d["uncommon"])
    assert all("Energy" in c["name"] for c in d["energy"])
    assert all(c["image"] == f"/v1/cards/{c['catalog_id']}/image" for c in d["common"])
    # cached art first
    flags = [c["cached"] for c in d["common"]]
    assert flags == sorted(flags, reverse=True)


def test_unknown_set_falls_back_and_bad_input_is_rejected(client, monkeypatch):
    monkeypatch.setattr(card_images, "prefetch", lambda ids, **kw: None)
    assert client.get("/v1/cards/pack-pool?set_id=nosuchset").json()["set_id"] == "sv3pt5"
    assert client.get("/v1/cards/pack-pool?set_id=../etc").status_code == 422


def test_pack_has_tcg_express_back_and_suspense_before_the_hit(client):
    """J-33: TCG Express card back; the card covering the hit hovers/trembles and peeks before the reveal;
    reduced motion turns those animations off."""
    js = client.get("/app/motion.js").text
    css = client.get("/app/theme.css").text
    assert '<b class="ae-word ae-top">tcg</b><b class="ae-word ae-bot">express</b>' in js and "<span>tcg</span> express" in js and "<span>CS</span>" not in js
    assert 'classList.add("pk-tease")' in js and js.index('classList.add("pk-tease")') < js.index('hit.classList.add("shine")')
    assert "pk-peek" not in js and "pk-peek" not in css  # no glow before the reveal (J-33b)
    assert "@keyframes pk-tease" in css and 'url("img/card-back-arctic.webp")' in css and 'url("img/pack-arctic.webp")' in css
    assert ".pk-card.pk-tease { animation: none !important; }" in css


def test_tcg_in_capitals_and_white_card_back_lettering(client):
    """J-39: TCG in capitals on the pack and the card back; back lettering white with the navy outline."""
    css = client.get("/app/theme.css").text
    assert ".pk-foil .ae-word span, .pk-back .ae-top { text-transform: uppercase; }" in css
    assert "-webkit-text-fill-color: #ffffff" in css.split("J-39")[1]
