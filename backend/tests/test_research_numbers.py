"""B-06 average asking price + B-07 best qualifying listing (owner: Bassel). Rules: contracts/README.md → C2."""
import copy
import json
from pathlib import Path

import pytest

from app import contracts as C
from app.services.normalize import average_asking_price, best_qualifying_listing

FX = json.loads((Path(__file__).resolve().parents[2] / "contracts" / "fixtures" / "augmented_basket.demo.json")
                .read_text(encoding="utf-8"))
ITEMS = {it["card_id"]: it for it in FX["items"]}
FX_DEMO = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "demo_fixtures.json").read_text(encoding="utf-8"))["cards"]


def _li(lid, price, **kw):
    base = {"listing_id": lid, "card_id": "sv3pt5-199", "vendor_id": f"{lid}.example:{lid}", "source": f"{lid}.example",
            "listing_url": f"https://{lid}.example/p", "match_confidence": 1.0, "unit_price_minor": price,
            "currency": "USD", "condition": "NM", "quantity_available": 1, "shipping_minor": None,
            "shipping_scope": "unknown", "availability": "in_stock", "observed_at": "2026-12-03T12:00:00Z"}
    return {**base, **kw}


@pytest.mark.parametrize("card_id", sorted(ITEMS))
def test_reproduces_contract_fixture(card_id):
    it = ITEMS[card_id]
    got = average_asking_price(it["listings"], "USD")
    for k in ("average_asking_price_minor", "comparable_listing_count", "excluded_listing_count", "conditions_included"):
        assert got[k] == it["research"][k], k
    best, covers = best_qualifying_listing(it["listings"], it["quantity"], "USD")
    assert (best["listing_id"], covers) == (it["best_listing"]["listing_id"], it["best_listing_covers_quantity"])


def test_charmander_best_is_shop_a_not_cheaper_ebay_without_stock():
    """B-07 acceptance: 4× Charmander → ShopA 25 (stock 4), not eBay 20 (stock 2)."""
    best, covers = best_qualifying_listing(ITEMS["sv3pt5-4"]["listings"], 4, "USD")
    assert best["listing_id"] == "fx-sv3pt5-4-shopa" and best["unit_price_minor"] == 25 and covers is True
    # nobody has 5: lowest overall, flagged as not covering the quantity
    best, covers = best_qualifying_listing(ITEMS["sv3pt5-4"]["listings"], 5, "USD")
    assert best["listing_id"] == "fx-sv3pt5-4-ebay" and covers is False


def test_exclusions_are_counted_and_explained():
    ls = [_li("a", 30000), _li("b", 32000, condition=None),
          _li("eur", 25000, currency="EUR"), _li("gone", 20000, availability="out_of_stock"),
          _li("zero", 21000, quantity_available=0), _li("jp", 900, match_confidence=0.0),
          _li("noprice", None), _li("fake", 6620)]
    got = average_asking_price(ls, "USD", reference_minor=30000)
    assert got["comparable_listing_count"] == 2 and got["excluded_listing_count"] == 6
    assert got["average_asking_price_minor"] == 31000
    assert got["conditions_included"] == ["NM"]
    text = " ".join(got["notes"])
    for phrase in ("another currency", "sold-out", "not clearly this exact card", "without a confirmed price",
                   "suspected wrong items", "don't state a condition", "not completed sales"):
        assert phrase in text, phrase


def test_suspected_wrong_item_is_never_best():
    """Live case 12:24: eBay Charizard ex 199/165 at $66.20 vs ~$300 reference."""
    ls = [_li("fake", 6620, quantity_available=10), _li("shop", 31800)]
    best, covers = best_qualifying_listing(ls, 1, "USD", reference_minor=30000)
    assert best["listing_id"] == "shop" and covers is True
    # without a reference price there's no outlier rule: the cheap listing wins (and stays visible elsewhere)
    assert best_qualifying_listing(ls, 1, "USD")[0]["listing_id"] == "fake"


def test_unit_price_decides_shipping_breaks_ties():
    ls = [_li("cheap_ship_unknown", 1000), _li("pricier_free_ship", 1100, shipping_minor=0, shipping_scope="per_order"),
          _li("same_price_known_ship", 1000, shipping_minor=99, shipping_scope="per_order")]
    best, _ = best_qualifying_listing(ls, 1, "USD")
    assert best["listing_id"] == "same_price_known_ship"  # same unit price: known shipping first


def test_condition_filter_keeps_unknown_condition():
    ls = [_li("nm", 1000), _li("lp", 800, condition="LP"), _li("unk", 900, condition=None)]
    got = average_asking_price(ls, "USD", conditions=["NM"])
    assert got["comparable_listing_count"] == 2 and got["average_asking_price_minor"] == 950
    assert best_qualifying_listing(ls, 1, "USD", conditions=["NM"])[0]["listing_id"] == "unk"


def test_nothing_qualifies_gives_nulls_that_fit_the_contract():
    ls = [_li("eur", 1000, currency="EUR")]
    got = average_asking_price(ls, "USD")
    assert got["average_asking_price_minor"] is None and got["comparable_listing_count"] == 0
    assert best_qualifying_listing(ls, 1, "USD") == (None, None)
    C.Research.model_validate({**got, "status": "no_offers", "currency": "USD",
                               "researched_at": "2026-12-03T12:00:00Z"})


def test_output_validates_as_contract_research():
    got = average_asking_price(ITEMS["sv3pt5-6"]["listings"], "USD")
    C.Research.model_validate({**got, "status": "complete", "currency": "USD", "researched_at": "2026-12-03T12:00:00Z"})


def test_rounding_is_half_up_in_integer_cents():
    assert average_asking_price([_li("a", 1), _li("b", 2)], "USD")["average_asking_price_minor"] == 2   # 1.5 → 2
    assert average_asking_price([_li("a", 1), _li("b", 1), _li("c", 2)], "USD")["average_asking_price_minor"] == 1


def test_inputs_are_not_mutated():
    ls = [_li("a", 1000), _li("b", 1200)]
    before = copy.deepcopy(ls)
    average_asking_price(ls, "USD", reference_minor=1100)
    best_qualifying_listing(ls, 1, "USD", reference_minor=1100)
    assert ls == before


# ---------------------------------------------------------------- median fallback for cheap cards (fix after #56)
def test_cheap_card_keeps_its_genuine_cheapest_offer_without_reference():
    """Live Charmander prices (23c PokePursuit with 11 in stock, 99c, $1.00), no catalog reference: the median is 99c.
    A 0.3x low cutoff would drop the real 23c offer; under a $5 median only the high side is checked."""
    from app.services.normalize import effective_reference
    ls = [_li("pokepursuit", 23, quantity_available=11), _li("b", 99), _li("c", 100)]
    assert effective_reference(ls, "USD", None, None) == (99, "median_high_only")
    got = average_asking_price(ls, "USD")
    assert got["comparable_listing_count"] == 3 and got["excluded_listing_count"] == 0
    assert got["average_asking_price_minor"] == 74
    best, covers = best_qualifying_listing(ls, 4, "USD")
    assert best["listing_id"] == "pokepursuit" and covers is True


def test_cheap_card_still_drops_an_inflated_listing():
    ls = [_li("a", 50), _li("b", 60), _li("c", 70), _li("silly", 5000)]   # $50 for a 60c card
    got = average_asking_price(ls, "USD")
    assert got["excluded_listing_count"] == 1 and got["average_asking_price_minor"] == 60
    assert any("median of the listings found" in n for n in got["notes"])


def test_expensive_card_without_reference_keeps_both_sides():
    from app.services.normalize import effective_reference
    ls = [_li("fake", 6620), _li("x", 30000), _li("y", 31000)]           # $66.20 for a ~$300 card
    assert effective_reference(ls, "USD", None, None) == (30000, "median")
    assert best_qualifying_listing(ls, 1, "USD")[0]["listing_id"] == "x"
    assert average_asking_price(ls, "USD")["excluded_listing_count"] == 1


def test_c2_and_research_page_agree_for_a_cheap_card_without_reference():
    from types import SimpleNamespace
    from app.agent.augmented import build_augmented_basket, build_card_research_page
    card = {**FX_DEMO["sv3pt5-4"]["card"], "reference_prices": []}
    offer = lambda oid, p, q: {"offer_id": oid, "card_id": "sv3pt5-4", "source": "shop.example",  # noqa: E731
                               "seller_key": f"shop.example:{oid}", "seller_name": oid, "url": f"https://shop.example/{oid}",
                               "external_id": f"https://shop.example/{oid}", "price_minor": p, "currency": "USD",
                               "shipping_minor": None, "shipping_scope": "unknown", "quantity": q, "condition": "NM",
                               "observed_at": "2026-12-03T12:00:00Z", "match_confidence": 1.0, "match_reasons": [],
                               "caveats": [], "mocked": False}
    report = {"cards": {"sv3pt5-4": {"card": card, "quantity": 4}}, "data_label": "live",
              "offers": [offer("pp", 23, 11), offer("b", 99, 3), offer("c", 100, 3)]}
    job = SimpleNamespace(id="job-cheap-0001", input={"items": [{"catalog_id": "sv3pt5-4", "quantity": 4}]},
                          constraints={"currency": "USD"}, finished_at=None)
    item = build_augmented_basket(job, report)["items"][0]
    assert item["best_listing"]["listing_id"] == "pp" and item["research"]["excluded_listing_count"] == 0
    assert any("low prices aren't" in n for n in item["research"]["notes"])
    page = build_card_research_page(job, report, "sv3pt5-4")
    assert page["exclusions"] == [] and page["best_listing"]["listing_id"] == "pp"
