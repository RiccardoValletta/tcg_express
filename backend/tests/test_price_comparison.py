"""J-24 (D-16): deck saving = research average vs best price found (cards only, over priced cards),
cards without listings reported as not found; ranking puts suspiciously cheap offers after normal ones."""
from app.optimizer.ranking import rank_offers
from app.services.billing import build_preview


def _offer(oid, card, price, qty=None, seller="Shop", **kw):
    return {"offer_id": oid, "card_id": card, "source": "shop.example", "seller_key": f"shop.example:{seller}",
            "seller_name": seller, "url": f"https://shop.example/{oid}", "external_id": f"https://shop.example/{oid}",
            "price_minor": price, "currency": "USD", "shipping_minor": None, "shipping_scope": "unknown",
            "quantity": qty, "condition": "NM", "observed_at": "2026-12-03T12:00:00Z", "match_confidence": 1.0,
            "match_reasons": [], "caveats": [], "mocked": False, **kw}


def _card(cid, name, market=None):
    refs = [{"source": "tcgplayer_aggregate", "variant": "normal", "currency": "USD", "market_minor": market,
             "low_minor": None, "updated_at": None, "url": None}] if market else []
    return {"card": {"catalog_id": cid, "name": name, "reference_prices": refs}, "quantity": 0}


def _report():
    cards = {"a": {**_card("a", "Charmander", 30), "quantity": 4},
             "b": {**_card("b", "Charizard ex", 500), "quantity": 2},
             "c": {**_card("c", "Pidgeot ex", 200), "quantity": 2}}
    offers = [_offer("a1", "a", 20, qty=10, seller="S1"), _offer("a2", "a", 40, qty=10, seller="S2"),
              _offer("b1", "b", 400, qty=None, seller="S1"), _offer("b2", "b", 600, qty=None, seller="S2"),
              _offer("c1", "c", 150, match_confidence=0.0)]  # not clearly this card -> card c not priced
    basket = {"status": "optimal", "partial": True, "total_minor": 4 * 20 + 400 + 600 + 998, "currency": "USD",
              "basket": [{"seller_key": "shop.example:S1", "items_minor": 480, "order_shipping_minor": 499,
                          "subtotal_minor": 979, "lines": [
                              {"offer_id": "a1", "card_id": "a", "url": "u", "quantity": 4, "unit_price_minor": 20,
                               "item_shipping_minor": 0, "shipping_estimated": True, "stock_assumed": False},
                              {"offer_id": "b1", "card_id": "b", "url": "u", "quantity": 1, "unit_price_minor": 400,
                               "item_shipping_minor": 0, "shipping_estimated": True, "stock_assumed": True}]},
                         {"seller_key": "shop.example:S2", "items_minor": 600, "order_shipping_minor": 499,
                          "subtotal_minor": 1099, "lines": [
                              {"offer_id": "b2", "card_id": "b", "url": "u", "quantity": 1, "unit_price_minor": 600,
                               "item_shipping_minor": 0, "shipping_estimated": True, "stock_assumed": False}]}],
              "unfulfilled": [{"card_id": "c", "missing": 2}], "ineligible": [], "solver": {}}
    return {"cards": cards, "offers": offers, "basket": basket,
            "baseline": {"name": "cheapest_listed_price_per_card", "total_minor": None}, "savings_minor": None}


def test_saving_compares_research_average_with_best_price_over_found_cards():
    p = build_preview(_report())
    cmp = p["comparison"]
    # a: avg (20+40)/2 = 30, best 20, ×4 ; b: avg 500, best 400, ×2 ; c: not priced -> left out
    assert cmp["cards_compared"] == 2 and cmp["cards_total"] == 3 and cmp["cards_only"] is True
    assert cmp["market_minor"] == 30 * 4 + 500 * 2
    assert cmp["ours_minor"] == 20 * 4 + 400 * 2
    assert cmp["savings_minor"] == cmp["market_minor"] - cmp["ours_minor"]
    # the old optimizer baseline was null (a card missing), the new comparison still gives a number
    assert p["baseline_total_minor"] is None


def test_not_found_cards_are_listed_with_a_reason():
    p = build_preview(_report())
    nf = {n["card_id"]: n for n in p["not_found"]}
    assert set(nf) == {"c"} and nf["c"]["quantity"] == 2 and "no comparable listing" in nf["c"]["reason"]


def test_pricier_copies_get_a_stock_note():
    lines = {ln["card_id"]: ln for ln in build_preview(_report())["lines"]}
    assert lines["b"]["best_covers_quantity"] is False  # best listing doesn't state stock for 2 copies
    assert lines["b"]["stock_note"] and "counts as 1 copy" in lines["b"]["stock_note"]
    assert lines["a"]["stock_note"] is None and lines["a"]["best_line_minor"] == 80


def test_nothing_priced_gives_no_comparison_not_zero():
    r = _report()
    r["offers"] = []
    cmp = build_preview(r)["comparison"]
    assert cmp["cards_compared"] == 0 and cmp["savings_minor"] is None and cmp["market_minor"] is None


def _rank_offer(oid, price, seller):
    return {**_offer(oid, "x", price, qty=1, seller=seller), "shipping_minor": 0, "shipping_scope": "per_order"}


def test_far_below_market_is_flagged_and_ranked_after_normal_offers():
    offers = [_rank_offer("cheap", 11500, "Hyped"), _rank_offer("n1", 29999, "A"),
              _rank_offer("n2", 31800, "B"), _rank_offer("n3", 30599, "C")]
    r = rank_offers(offers, {"currency": "USD"}, reference_minor=32337)
    order = [o["offer_id"] for o in r["ranked"]]
    assert order[-1] == "cheap" and order[0] == "n1"
    cheap = r["ranked"][-1]
    assert cheap["price_suspicious"] and "price_far_below_market" in cheap["listing_risk"]


def test_without_market_price_the_median_still_catches_it():
    offers = [_rank_offer("cheap", 11500, "Hyped"), _rank_offer("n1", 29999, "A"),
              _rank_offer("n2", 31800, "B"), _rank_offer("n3", 30599, "C")]
    r = rank_offers(offers, {"currency": "USD"})
    assert r["ranked"][-1]["offer_id"] == "cheap"
    assert "price_far_below_comparables" in r["ranked"][-1]["listing_risk"]


def test_normal_prices_are_not_flagged():
    offers = [_rank_offer("n1", 29999, "A"), _rank_offer("n2", 31800, "B")]
    r = rank_offers(offers, {"currency": "USD"}, reference_minor=32337)
    assert not any(o["price_suspicious"] for o in r["ranked"])


def test_best_above_cheaper_listings_explains_the_stock_rule():
    """J-35: Charizard ex case: best price $5.40 above the $5.05 average, because the cheaper listings don't state
    enough stock for 3 copies. The line says so; no note when the cheapest listing already covers the quantity."""
    r = _report()
    r["cards"]["b"]["quantity"] = 3
    r["offers"] = [_offer("a1", "a", 20, qty=10, seller="S1"), _offer("a2", "a", 40, qty=10, seller="S2"),
                   _offer("b1", "b", 470, qty=1, seller="S1"), _offer("b2", "b", 450, qty=None, seller="S2"),
                   _offer("b3", "b", 540, qty=5, seller="S3")]
    lines = {ln["card_id"]: ln for ln in build_preview(r)["lines"]}
    b = lines["b"]
    assert b["research_best_unit_minor"] == 540 and b["best_covers_quantity"] is True
    assert b["research_best_unit_minor"] > b["research_avg_unit_minor"]  # (470+450+540)/3 = 487
    assert b["cheapest_unit_minor"] == 450
    assert "at least 3 in stock" in b["best_note"] and "$4.50" in b["best_note"]
    assert lines["a"]["best_note"] is None  # the cheapest listing covers 4 copies: nothing to explain


def test_sold_out_offers_are_excluded_not_ranked():
    """J-38 (Bassel's repro): a sold-out offer (quantity 0 or caveat out_of_stock) never ranks, even when cheapest;
    it is listed as excluded with reason out_of_stock. Unknown stock (quantity None) stays rankable."""
    sold = _rank_offer("sold", 1000, "A")
    sold["quantity"] = 0
    flagged = {**_rank_offer("flag", 1050, "C"), "quantity": None, "caveats": ["out_of_stock"]}
    unknown = {**_rank_offer("unk", 1300, "D"), "quantity": None}
    r = rank_offers([sold, flagged, _rank_offer("instock", 1200, "B"), unknown], {"currency": "USD"})
    assert [o["offer_id"] for o in r["ranked"]] == ["instock", "unk"]
    assert {x["offer_id"]: x["reason"] for x in r["excluded"]} == {"sold": "out_of_stock", "flag": "out_of_stock"}
