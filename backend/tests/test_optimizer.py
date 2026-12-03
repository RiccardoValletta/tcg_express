"""Acceptance: deck solver matches brute force on small fixtures; handles stock, shipping, infeasibility."""
import itertools
import random

import pytest

from app.optimizer.basket import baseline_cheapest_per_card, prepare, solve


def offer(oid, card, seller, price, ship=0, scope="per_order", qty=1, cur="USD", conf=1.0):
    return {"offer_id": oid, "card_id": card, "seller_key": seller, "source": "t", "external_id": oid,
            "price_minor": price, "currency": cur, "shipping_minor": ship, "shipping_scope": scope,
            "quantity": qty, "match_confidence": conf}


def brute_force(demand, offers, cons=None):
    elig = prepare(demand, offers, cons or {})["eligible"]
    ranges = [range(0, min(o["_stock"], demand[o["card_id"]]) + 1) for o in elig]
    best = None
    for xs in itertools.product(*ranges):
        got = {c: 0 for c in demand}
        for o, x in zip(elig, xs):
            got[o["card_id"]] += x
        if got != demand:
            continue
        sellers, cost = {}, 0
        for o, x in zip(elig, xs):
            if x:
                cost += x * (o["price_minor"] + (o["_ship"] if o["_scope"] == "per_item" else 0))
                if o["_scope"] == "per_order":
                    sellers[o["_seller"]] = max(sellers.get(o["_seller"], 0), o["_ship"])
                else:
                    sellers.setdefault(o["_seller"], 0)
        # order shipping = max over ALL that seller's eligible per-order offers (matches the model)
        for s in sellers:
            sellers[s] = max([o["_ship"] for o in elig if o["_seller"] == s and o["_scope"] == "per_order"] or [0])
        cost += sum(sellers.values())
        best = cost if best is None else min(best, cost)
    return best


@pytest.mark.parametrize("seed", range(25))
def test_matches_brute_force(seed):
    rng = random.Random(seed)
    cards = [f"c{i}" for i in range(rng.randint(1, 3))]
    demand = {c: rng.randint(1, 3) for c in cards}
    sellers = [f"s{i}" for i in range(rng.randint(1, 3))]
    offers = []
    for s in sellers:
        ship = rng.choice([0, 99, 299, 499])
        for c in cards:
            if rng.random() < 0.8:
                offers.append(offer(f"{s}-{c}", c, s, rng.randint(10, 900), ship, "per_order", rng.randint(1, 3)))
    if rng.random() < 0.5:
        offers.append(offer(f"eb-{seed}", cards[0], "ebay:x", rng.randint(10, 900), rng.randint(0, 300), "per_item", 2))
    expected = brute_force(demand, offers)
    res = solve(demand, offers)
    if expected is None:
        assert res["partial"] is True or res["status"] == "infeasible"
    else:
        assert res["partial"] is False and res["status"] == "optimal"
        assert res["total_minor"] == expected


def test_shipping_consolidation_beats_naive_baseline():
    demand = {"a": 1, "b": 1}
    offers = [offer("1", "a", "s1", 100, 500), offer("2", "b", "s2", 100, 500),
              offer("3", "a", "s3", 150, 300), offer("4", "b", "s3", 150, 300)]
    res = solve(demand, offers)
    base = baseline_cheapest_per_card(demand, offers)
    assert res["total_minor"] == 600 and base["total_minor"] == 1200


def test_stock_respected():
    res = solve({"a": 3}, [offer("1", "a", "s1", 100, 0, qty=2), offer("2", "a", "s2", 200, 0, qty=5)])
    q = {ln["offer_id"]: ln["quantity"] for g in res["basket"] for ln in g["lines"]}
    assert q == {"1": 2, "2": 1}


def test_unknown_shipping_never_zero():
    o = offer("1", "a", "s1", 100, None)
    assert solve({"a": 1}, [o])["status"] == "infeasible" or solve({"a": 1}, [o])["partial"]
    res = solve({"a": 1}, [o], {"shipping_unknown": "estimate", "shipping_estimate_minor": 450})
    assert res["total_minor"] == 550
    assert res["basket"][0]["lines"][0]["shipping_estimated"] is True


def test_infeasible_returns_labeled_partial():
    res = solve({"a": 2, "b": 1}, [offer("1", "a", "s1", 100, 0, qty=1)])
    assert res["partial"] is True
    missing = {u["card_id"]: u["missing"] for u in res["unfulfilled"]}
    assert missing == {"a": 1, "b": 1}


def test_budget_and_currency_constraints():
    offers = [offer("1", "a", "s1", 100, 0), offer("2", "a", "s2", 50, 0, cur="EUR")]
    res = solve({"a": 1}, offers, {"currency": "USD", "max_total_minor": 99})
    assert res["partial"] is True
    assert {"offer_id": "2", "reason": "currency_mismatch"} in res["ineligible"]


def test_out_of_stock_is_ineligible_with_reason():
    offers = [offer("1", "a", "s1", 10, 0, qty=0), offer("2", "a", "s2", 50, 0, qty=1)]
    res = solve({"a": 1}, offers)
    assert {"offer_id": "1", "reason": "out_of_stock"} in res["ineligible"]
    assert res["total_minor"] == 50


def test_nothing_buyable_is_infeasible_not_optimal_zero():
    # live run 11:20: every offer had unknown shipping -> must not report "optimal, total 0"
    res = solve({"a": 2}, [offer("1", "a", "s1", 100, ship=None, scope="unknown", qty=5)])
    assert res["status"] == "infeasible" and res["total_minor"] is None and res["partial"] is True
    assert res["unfulfilled"] == [{"card_id": "a", "missing": 2}]
    assert {"offer_id": "1", "reason": "shipping_unknown"} in res["ineligible"]


def test_labeled_estimate_completes_basket_and_is_flagged():
    offers = [offer("1", "a", "s1", 100, ship=None, scope="unknown", qty=5)]
    res = solve({"a": 2}, offers, {"shipping_unknown": "estimate", "shipping_estimate_minor": 499})
    assert res["status"] == "optimal" and res["total_minor"] == 2 * 100 + 499
    assert all(ln["shipping_estimated"] for g in res["basket"] for ln in g["lines"])
