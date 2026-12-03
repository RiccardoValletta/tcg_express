"""R-11: card image cache — pokemontcg.io first, TCGdex fallback, served from our disk; no real network in tests."""
import httpx
import pytest

from app.api import card_images

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 100
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"y" * 100
TCGDEX_SETS = [{"id": "sv03.5", "name": "151", "cardCount": {"total": 207, "official": 165}},
               {"id": "sv03", "name": "Obsidian Flames", "cardCount": {"total": 230, "official": 197}}]
TCGDEX_151 = {"id": "sv03.5", "cards": [{"id": "sv03.5-006", "localId": "006", "name": "Charizard ex",
                                         "image": "https://assets.tcgdex.net/en/sv/sv03.5/006"}]}


def resp(url, status=200, content=b"", ctype="image/png", json=None):
    req = httpx.Request("GET", url)
    if json is not None:
        return httpx.Response(status, json=json, request=req)
    return httpx.Response(status, content=content, headers={"content-type": ctype}, request=req)


@pytest.fixture()
def net(tmp_path, monkeypatch):
    """Fake internet: `net.routes[url] = response factory`; `net.calls` records every URL fetched."""
    monkeypatch.setattr(card_images, "CACHE_DIR", tmp_path / "img")

    class Net:
        routes, calls = {}, []

        def get(self, url, timeout=10.0):
            self.calls.append(url)
            if url in self.routes:
                return self.routes[url](url)
            raise httpx.ConnectError("offline", request=httpx.Request("GET", url))
    n = Net()
    n.routes, n.calls = {}, []
    monkeypatch.setattr(card_images, "_http_get", n.get)
    return n


POKE_6 = "https://images.pokemontcg.io/sv3pt5/6.png"
TCG_6 = "https://assets.tcgdex.net/en/sv/sv03.5/006/low.webp"


def test_first_request_downloads_then_serves_from_disk(client, net):
    net.routes[POKE_6] = lambda u: resp(u, content=PNG)
    r = client.get("/v1/cards/sv3pt5-6/image")
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    assert "max-age" in r.headers["cache-control"]
    net.routes.clear()  # upstream gone: the cached copy still serves
    r2 = client.get("/v1/cards/sv3pt5-6/image")
    assert r2.status_code == 200 and r2.content == PNG and net.calls == [POKE_6]


def test_tcgdex_fallback_when_pokemontcg_fails(client, net):
    net.routes[POKE_6] = lambda u: resp(u, status=503, content=b"down", ctype="text/html")
    net.routes[card_images.TCGDEX + "/sets"] = lambda u: resp(u, json=TCGDEX_SETS)
    net.routes[card_images.TCGDEX + "/sets/sv03.5"] = lambda u: resp(u, json=TCGDEX_151)
    net.routes[TCG_6] = lambda u: resp(u, content=WEBP, ctype="image/webp")
    r = client.get("/v1/cards/sv3pt5-6/image")
    assert r.status_code == 200 and r.content == WEBP and r.headers["content-type"] == "image/webp"
    assert net.calls[-1] == TCG_6


def test_non_image_answer_is_not_cached(client, net):
    net.routes[POKE_6] = lambda u: resp(u, content=b"<html>blocked</html>", ctype="text/html")
    assert client.get("/v1/cards/sv3pt5-6/image").status_code == 404  # TCGdex is "offline" here too
    assert card_images.cached_path("sv3pt5-6") is None


def test_unknown_or_malformed_ids_never_hit_the_network(client, net):
    for cid in ("nope-999999", "..%2F..%2Fetc", "a" * 60):
        assert client.get(f"/v1/cards/{cid}/image").status_code == 404
    assert net.calls == []


def test_endpoint_is_public_for_img_tags(client, net):
    net.routes[POKE_6] = lambda u: resp(u, content=PNG)
    assert client.get("/v1/cards/sv3pt5-6/image", headers={}).status_code == 200  # no X-Demo-User header


# ---------- R-11a: preload the top cards at startup ----------
def test_preload_mix_is_demo_then_newest_then_chases():
    from app.api import card_search
    ids = card_images.preload_ids(1000)
    assert len(ids) == len(set(ids)) == 1000
    assert ids[:10] == card_images.DEMO_IDS                                   # demo cards first
    newest = max(card_search.get(i)["release_date"] for i in ids)
    assert card_search.get(ids[10])["release_date"] == newest                 # then the newest set
    chase = {r for tier in card_images.CHASE_TIERS for r in tier}
    assert all(card_search.get(i)["rarity"] in chase for i in ids[800:])      # last 20%: chase rarities
    assert card_images.preload_ids(0) == [] and len(card_images.preload_ids(50)) == 50


def test_prefetch_skips_cached_and_reports(net):
    net.routes[POKE_6] = lambda u: resp(u, content=PNG)
    first = card_images.prefetch(["sv3pt5-6", "nope-1"], workers=2)
    assert (first["fetched"], first["failed"]) == (1, 1)
    again = card_images.prefetch(["sv3pt5-6"], workers=2)
    assert (again["already_cached"], again["fetched"]) == (1, 0) and net.calls.count(POKE_6) == 1


def test_background_preload_off_when_zero_and_never_crashes(net, monkeypatch):
    assert card_images.start_background_preload(0) is None                    # tests pin PRELOAD_CARD_IMAGES=0
    monkeypatch.setattr(card_images, "preload_ids", lambda n: (_ for _ in ()).throw(RuntimeError("boom")))
    t = card_images.start_background_preload(5)
    t.join(5)
    assert not t.is_alive()                                                    # error logged, app unaffected
