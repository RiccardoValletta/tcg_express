"""D-15 outlier check without a catalog reference: the median of the listings found is the reference (fix after the
freeze). A standard-deviation cutoff can't work with 3-5 listings (one extreme price inflates the deviation itself)."""
import json
from pathlib import Path
from types import SimpleNamespace

from app import contracts as C
from app.agent.augmented import build_augmented_basket, build_card_research_page
from app.services.normalize import average_asking_price, best_qualifying_listing, effective_reference

FIX = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "demo_fixtures.json").read_text())


def li(lid, price, **kw):
    return {"listing_id": lid, "card_id": "sv3pt5-199", "unit_price_minor": price, "currency": "USD", "condition": "NM",
            "match_confidence": 1.0, "availability": "in_stock", "quantity_available": 1, **kw}


def test_high_outlier_without_reference_is_left_out():
    listings = [li("a", 30000), li("b", 31000), li("c", 120000)]          # $300, $310, $1,200
    assert effective_reference(listings, "USD", None, None) == (31000, "median")
    nums = average_asking_price(listings, "USD")
    assert nums["average_asking_price_minor"] == 30500                     # was 60333 with the $1,200 in it
    assert (nums["comparable_listing_count"], nums["excluded_listing_count"]) == (2, 1)
    assert any("median of the listings found" in n for n in nums["notes"])


def test_low_outlier_without_reference_is_never_the_best_offer():
    listings = [li("fake", 6620), li("x", 30000), li("y", 31000)]          # $66.20 for a ~$300 card
    best, _ = best_qualifying_listing(listings, 1, "USD")
    assert best["listing_id"] == "x"


def test_catalog_reference_still_wins_and_small_samples_are_not_guessed():
    listings = [li("a", 9000), li("b", 9500), li("c", 40000)]
    assert effective_reference(listings, "USD", None, 20000) == (20000, "catalog")
    assert average_asking_price(listings, "USD", None, 20000)["comparable_listing_count"] == 3   # 40000 ≤ 3 × 20000
    two = [li("a", 30000), li("b", 120000)]                                # 2 listings: can't tell which is wrong
    assert effective_reference(two, "USD", None, None) == (None, None)
    assert average_asking_price(two, "USD")["comparable_listing_count"] == 2
    # the median only uses listings that pass the other filters (a sold-out $5 listing doesn't drag it down)
    mixed = [li("s", 500, availability="out_of_stock"), li("a", 30000), li("b", 31000), li("c", 32000)]
    assert effective_reference(mixed, "USD", None, None) == (31000, "median")


def _offer(oid, price):
    return {"offer_id": oid, "card_id": "sv3pt5-199", "source": "shop.example", "seller_key": f"shop.example:{oid}",
            "seller_name": oid, "url": f"https://shop.example/{oid}", "external_id": f"https://shop.example/{oid}",
            "price_minor": price, "currency": "USD", "shipping_minor": None, "shipping_scope": "unknown",
            "quantity": 1, "condition": "NM", "observed_at": "2026-12-03T12:00:00Z", "match_confidence": 1.0,
            "match_reasons": [], "caveats": [], "mocked": False}


def test_c2_and_research_page_agree_without_reference():
    card = {**FIX["cards"]["sv3pt5-199"]["card"], "reference_prices": []}  # e.g. catalog down -> local card DB
    report = {"cards": {"sv3pt5-199": {"card": card, "quantity": 1}}, "data_label": "live",
              "offers": [_offer("a", 30000), _offer("b", 31000), _offer("c", 120000)]}
    job = SimpleNamespace(id="job-median-0001", input={"items": [{"catalog_id": "sv3pt5-199", "quantity": 1}]},
                          constraints={"currency": "USD"}, finished_at=None)
    item = build_augmented_basket(job, report)["items"][0]
    assert item["research"]["average_asking_price_minor"] == 30500
    assert any("median of the listings found" in n for n in item["research"]["notes"])
    page = build_card_research_page(job, report, "sv3pt5-199")          # validator: exclusions add up
    C.CardResearchPage.model_validate(page)
    assert {e["reason"]: e["count"] for e in page["exclusions"]} == {"price_outlier": 1}
