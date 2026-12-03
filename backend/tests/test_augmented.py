"""B-09: research job -> C2 AugmentedBasket (owner: Bassel). Builder: app/agent/augmented.py, rules: D-15."""
import json
import uuid
from pathlib import Path
from types import SimpleNamespace

from app import contracts as C
from app.agent.augmented import build_augmented_basket, offer_to_listing

H = lambda user: {"X-Demo-User": user}  # noqa: E731
FIX = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "demo_fixtures.json").read_text(encoding="utf-8"))
DECK = [{"catalog_id": "sv3pt5-4", "quantity": 4}, {"catalog_id": "sv3pt5-5", "quantity": 3},
        {"catalog_id": "sv3pt5-6", "quantity": 2}]


def _run(client, user, items, budget=40, **cons):
    r = client.post("/v1/research", headers=H(user), json={"mode": "deck" if len(items) > 1 else "card",
                    "items": items, "max_credits": budget, "idempotency_key": uuid.uuid4().hex, "constraints": cons})
    assert r.status_code == 202, r.text
    return r.json()["job_id"]


def test_deck_job_returns_valid_c2(client, grant_credits):
    grant_credits("aug-ann", 60, "g-aug-ann")
    jid = _run(client, "aug-ann", DECK, shipping_unknown="estimate", shipping_estimate_minor=499)
    r = client.get(f"/v1/research/{jid}/augmented", headers=H("aug-ann"))
    assert r.status_code == 200, r.text
    c2 = C.AugmentedBasket.model_validate(r.json())
    assert c2.research_job_id == jid and c2.currency == "USD" and c2.data_label == "fixture"
    # card_id + quantity preserved, in request order (G3 hand-off invariant)
    assert [(i.card_id, i.quantity) for i in c2.items] == [(d["catalog_id"], d["quantity"]) for d in DECK]
    for it in c2.items:
        assert it.listings and all(li.mocked for li in it.listings)  # fixture data stays labeled
        assert it.research.status in ("complete", "partial")
        assert it.best_listing is not None and it.best_listing.listing_url
        assert it.research.average_asking_price_minor is not None
        if it.research.status == "complete":
            assert it.best_listing_covers_quantity is True
        assert any("fixture" in n for n in it.research.notes)


def test_augmented_is_owner_scoped(client, grant_credits):
    grant_credits("aug-bob", 20, "g-aug-bob")
    jid = _run(client, "aug-bob", [{"catalog_id": "sv3pt5-199", "quantity": 1}], budget=6)
    assert client.get(f"/v1/research/{jid}/augmented", headers=H("aug-mallory")).status_code == 404
    assert client.get(f"/v1/research/{jid}/augmented", headers=H("aug-bob")).status_code == 200


def test_locked_report_has_no_c2(client, grant_credits, monkeypatch):
    monkeypatch.setenv("PAY_PER_REPORT", "true")
    grant_credits("aug-cat", 60, "g-aug-cat")
    jid = _run(client, "aug-cat", DECK)
    r = client.get(f"/v1/research/{jid}/augmented", headers=H("aug-cat"))
    assert r.status_code == 402 and r.json()["error"] == "report_locked"


# ---------------------------------------------------------------- builder rules (D-15), no API
def _offer(oid, price, card_id="sv3pt5-199", **kw):
    base = {"offer_id": oid, "card_id": card_id, "source": "shop.example", "seller_key": "shop.example:Shop",
            "seller_name": "Shop", "url": f"https://shop.example/{oid}", "external_id": f"https://shop.example/{oid}",
            "price_minor": price, "currency": "USD", "shipping_minor": None, "shipping_scope": "unknown",
            "quantity": 1, "condition": "NM", "observed_at": "2026-12-03T12:00:00Z", "match_confidence": 1.0,
            "match_reasons": [], "caveats": [], "mocked": False}
    return {**base, **kw}


def test_offer_mapping_follows_d15():
    assert offer_to_listing(_offer("a", None)) is None                       # no confirmed price
    assert offer_to_listing(_offer("b", 100, match_confidence=0.0)) is None  # not clearly this card
    assert offer_to_listing(_offer("c", 100, currency="CAD")) is None        # currency C2 can't carry
    ebay = offer_to_listing(_offer("d", 30000, source="ebay", seller_key=None, seller_name=None,
                                   url="https://ebay.com/itm/157736338056", external_id="ebay:157736338056",
                                   shipping_scope="per_order", caveats=["indexed_copy_2026-11-20"],
                                   observed_at="2026-11-20T10:00:00Z", quantity=None))
    assert ebay["vendor_id"] == "ebay:item:157736338056" and ebay["vendor_product_id"] == "157736338056"
    assert ebay["shipping_scope"] == "unknown"           # null shipping can't claim a scope
    assert ebay["page_acquired_at"] == "2026-11-20T10:00:00Z" and ebay["availability"] == "unverified"
    shop = offer_to_listing(_offer("e", 100, quantity=0))
    assert shop["availability"] == "out_of_stock" and shop["vendor_product_id"] is None
    C.Listing.model_validate(ebay)


def _job(items, **cons):
    return SimpleNamespace(id="job-test-0001", input={"items": items}, constraints={"currency": "USD", **cons},
                           finished_at=None)


def test_wrong_item_stays_visible_but_never_best():
    card = FIX["cards"]["sv3pt5-199"]["card"]
    ref = next(r["market_minor"] for r in card["reference_prices"] if r["currency"] == "USD")
    offers = [_offer("fake", int(ref * 0.2), quantity=10), _offer("real", ref, quantity=1),
              _offer("noprice", None)]
    c2 = build_augmented_basket(_job([{"catalog_id": "sv3pt5-199", "quantity": 1}]),
                                {"cards": {"sv3pt5-199": {"card": card, "quantity": 1}}, "offers": offers,
                                 "data_label": "live"})
    it = c2["items"][0]
    assert it["best_listing"]["listing_id"] == "real" and it["research"]["status"] == "complete"
    assert {li["listing_id"] for li in it["listings"]} == {"fake", "real"}  # outlier visible, unpriced not
    assert it["research"]["comparable_listing_count"] == 1 and it["research"]["excluded_listing_count"] == 2
    assert it["research"]["average_asking_price_minor"] == ref


def test_card_without_offers_is_reported_per_item_not_as_failure():
    cards = {cid: {"card": FIX["cards"][cid]["card"], "quantity": q} for cid, q in (("sv3pt5-4", 4), ("sv3pt5-6", 2))}
    offers = [_offer("ch", 25, card_id="sv3pt5-4", quantity=4)]
    c2 = build_augmented_basket(_job([{"catalog_id": "sv3pt5-4", "quantity": 4},
                                      {"catalog_id": "sv3pt5-6", "quantity": 2}]),
                                {"cards": cards, "offers": offers, "data_label": "live", "cancelled": True})
    by = {i["card_id"]: i for i in c2["items"]}
    assert by["sv3pt5-6"]["research"]["status"] == "no_offers" and by["sv3pt5-6"]["best_listing"] is None
    assert by["sv3pt5-6"]["research"]["average_asking_price_minor"] is None
    assert by["sv3pt5-4"]["research"]["status"] == "partial"  # covered, but the job was cancelled early


def test_unfinished_or_reportless_job_is_409(client, grant_credits, monkeypatch):
    from app.agent import runner
    monkeypatch.setattr(runner, "submit", lambda job_id, sf=None: None)  # leave the job queued
    grant_credits("aug-dan", 20, "g-aug-dan")
    jid = _run(client, "aug-dan", [{"catalog_id": "sv3pt5-199", "quantity": 1}], budget=6)
    r = client.get(f"/v1/research/{jid}/augmented", headers=H("aug-dan"))
    assert r.status_code == 409 and r.json()["error"] == "research_not_finished"
    assert r.json()["details"]["job_status"] == "queued"


def test_paid_unlock_opens_c2_and_card_pages(client, grant_credits, monkeypatch):
    """Riccardo's repro: PAY_PER_REPORT=true, deck job -> checkout -> mock-pay -> card page used to be 402
    (a paid free-plan unlock is access level "basket", and the routes only allowed open/full)."""
    monkeypatch.setenv("PAY_PER_REPORT", "true")
    monkeypatch.delenv("FREE_UNLOCK_SHOWS_LINKS", raising=False)
    grant_credits("aug-paid", 60, "g-aug-paid")
    jid = _run(client, "aug-paid", DECK, shipping_unknown="estimate", shipping_estimate_minor=499)
    assert client.get(f"/v1/research/{jid}/cards/sv3pt5-4", headers=H("aug-paid")).status_code == 402  # unpaid
    cid = client.post("/v1/billing/checkout", headers=H("aug-paid"), json={"job_id": jid}).json()["checkout_id"]
    assert client.post(f"/v1/billing/mock-pay/{cid}").json()["outcome"] == "unlocked"
    assert client.get(f"/v1/research/{jid}/augmented", headers=H("aug-paid")).status_code == 200
    for d in DECK:
        r = client.get(f"/v1/research/{jid}/cards/{d['catalog_id']}", headers=H("aug-paid"))
        assert r.status_code == 200, r.text
        C.CardResearchPage.model_validate(r.json())
    # the fee config can hide links after a free-plan unlock: then C2/C2b (which carry links) stay locked
    monkeypatch.setenv("FREE_UNLOCK_SHOWS_LINKS", "false")
    assert client.get(f"/v1/research/{jid}/cards/sv3pt5-4", headers=H("aug-paid")).status_code == 402
