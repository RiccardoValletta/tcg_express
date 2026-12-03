"""Contract tests for the module hand-offs (contracts/README.md). Shared: any producer/consumer change must keep these green.

1. Every fixture validates against its model, and the exported JSON Schemas are in sync with the models.
2. Hand-off invariants: card_id + quantity survive Riccardo -> Bassel -> Jaime; Jaime's order lines point at
   Bassel's best listings with the researched prices.
3. Honesty rules are enforced by the models (unknown shipping/tax, simulation never charges, no invented vendor orders).
"""
import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import contracts as C

ROOT = Path(__file__).resolve().parents[2] / "contracts"
FX = {p.stem: json.loads(p.read_text()) for p in (ROOT / "fixtures").glob("*.json")}
MODEL_FOR = {"canonical_basket.demo": C.CanonicalBasket, "augmented_basket.demo": C.AugmentedBasket,
             "card_research_page.demo": C.CardResearchPage,
             "quote_request.demo": C.QuoteRequest, "checkout_quote.demo": C.CheckoutQuote,
             "order_confirmation.simulation": C.OrderConfirmation}


@pytest.mark.parametrize("name", sorted(MODEL_FOR))
def test_fixture_validates(name):
    MODEL_FOR[name].model_validate(FX[name])


@pytest.mark.parametrize("name", sorted(C.SCHEMAS))
def test_exported_schema_in_sync(name):
    path = ROOT / "schemas" / f"{name}.schema.json"
    assert path.read_text() == C.schema_json(name), "run `cd backend && python -m app.contracts` and commit"


def test_riccardo_to_bassel_preserves_cards_and_quantities():
    canon, aug = FX["canonical_basket.demo"], FX["augmented_basket.demo"]
    assert aug["basket_id"] == canon["basket_id"]
    assert [(i["card_id"], i["quantity"]) for i in aug["items"]] == [(i["card_id"], i["quantity"]) for i in canon["items"]]
    for a, c in zip(aug["items"], canon["items"]):
        assert {k: a[k] for k in c} == c  # augmented item = canonical item + research fields


def test_bassel_to_jaime_lines_point_at_best_listings():
    aug, qreq, order = FX["augmented_basket.demo"], FX["quote_request.demo"], FX["order_confirmation.simulation"]
    best = {i["card_id"]: i["best_listing"] for i in aug["items"]}
    assert {(ln["card_id"], ln["quantity"], ln["listing_id"]) for ln in qreq["lines"]} == \
        {(i["card_id"], i["quantity"], i["best_listing"]["listing_id"]) for i in aug["items"]}
    assert "unit_price_minor" not in json.dumps(qreq)  # the client never sends prices
    for g in order["vendor_groups"]:
        for ln in g["items"]:
            b = best[ln["card_id"]]
            assert (ln["listing_id"], ln["unit_price_minor"], ln["listing_url"], g["vendor_id"]) == \
                (b["listing_id"], b["unit_price_minor"], b["listing_url"], b["vendor_id"])
    qty = {(ln["card_id"], ln["quantity"]) for g in order["vendor_groups"] for ln in g["items"]}
    assert qty == {(i["card_id"], i["quantity"]) for i in aug["items"]}


def test_fixture_is_honest_about_unknowns():
    order = FX["order_confirmation.simulation"]
    assert order["mode"] == "simulation" and order["payment_status"] == "not_charged"
    assert order["total_minor"] is None and "sales_tax" in order["unresolved_charges"]
    assert all(li["mocked"] for it in FX["augmented_basket.demo"]["items"] for li in it["listings"])
    assert FX["augmented_basket.demo"]["data_label"] == "fixture"


def _bad(model, obj):
    with pytest.raises(ValidationError):
        model.model_validate(obj)


def test_rules_enforced():
    canon = copy.deepcopy(FX["canonical_basket.demo"])
    canon["items"].append(copy.deepcopy(canon["items"][0]))
    _bad(C.CanonicalBasket, canon)                                     # duplicate card -> merge quantities

    aug = copy.deepcopy(FX["augmented_basket.demo"])
    aug["items"][0]["best_listing"]["currency"] = "EUR"
    _bad(C.AugmentedBasket, aug)                                       # no silent FX
    aug = copy.deepcopy(FX["augmented_basket.demo"])
    aug["items"][0]["research"].update(average_asking_price_minor=None)
    _bad(C.AugmentedBasket, aug)                                       # average null only when sample is empty
    aug = copy.deepcopy(FX["augmented_basket.demo"])
    aug["items"][0]["best_listing"].update(shipping_minor=None)        # unknown shipping must say so
    _bad(C.AugmentedBasket, aug)

    qreq = copy.deepcopy(FX["quote_request.demo"])
    qreq["lines"][0]["unit_price_minor"] = 1
    _bad(C.QuoteRequest, qreq)                                         # client prices are rejected

    order = copy.deepcopy(FX["order_confirmation.simulation"])
    order["payment_status"] = "paid"
    _bad(C.OrderConfirmation, order)                                   # simulation never charges
    order = copy.deepcopy(FX["order_confirmation.simulation"])
    order["vendor_groups"][0]["fulfillment_status"] = "vendor_order_confirmed"
    _bad(C.OrderConfirmation, order)                                   # no invented vendor orders
    order = copy.deepcopy(FX["order_confirmation.simulation"])
    order["total_minor"] = order["known_total_minor"]
    _bad(C.OrderConfirmation, order)                                   # no final total while tax is unknown
    order = copy.deepcopy(FX["order_confirmation.simulation"])
    g = order["vendor_groups"][0]
    g.update(shipping_minor=None, shipping_status="unknown")
    order["known_total_minor"] -= 399
    _bad(C.OrderConfirmation, order)                                   # shipping_total must become null too
    order["shipping_total_minor"] = None
    order["unresolved_charges"] = ["shipping:" + g["vendor_id"], "sales_tax"]
    C.OrderConfirmation.model_validate(order)                          # ...and then it is valid


def test_card_identity_rules():
    item = FX["canonical_basket.demo"]["items"][0]
    assert item["name"] and item["card_id"] and item["card_id_issuer"]
    C.CanonicalCard.model_validate({k: v for k, v in item.items() if k != "quantity"})
    card = copy.deepcopy(item)
    card.pop("card_id_issuer")
    _bad(C.BasketItem, card)                                           # every id says who issued it
    card = copy.deepcopy(item)
    card["identifiers"].append(copy.deepcopy(card["identifiers"][0]))
    _bad(C.BasketItem, card)                                           # no duplicate aliases
    card = copy.deepcopy(item)
    card["identifiers"].append({"kind": "catalog", "issuer": card["card_id_issuer"], "value": card["card_id"]})
    _bad(C.BasketItem, card)                                           # card_id is not repeated as an alias
    canon = copy.deepcopy(FX["canonical_basket.demo"])
    canon["items"][1]["identifiers"] = copy.deepcopy(canon["items"][0]["identifiers"])
    _bad(C.CanonicalBasket, canon)                                     # one seller/manufacturer id = one card
    card = copy.deepcopy(item)
    card["identifiers"].append({"kind": "seller", "issuer": "shopa.example", "value": "SKU-CHAR-004", "url": None})
    C.BasketItem.model_validate(card)                                  # seller-provided ids are accepted aliases


def test_card_research_page_rules():
    """C2b (B-18): one card's research page is consistent with itself and with C2."""
    page = FX["card_research_page.demo"]
    item = next(i for i in FX["augmented_basket.demo"]["items"] if i["card_id"] == page["card"]["card_id"])
    assert page["research"] == item["research"] and page["best_listing"] == item["best_listing"]
    assert {e["listing_id"] for e in page["evidence"]} <= {li["listing_id"] for li in page["listings"]}
    bad = copy.deepcopy(page); bad["best_listing"] = {**bad["best_listing"], "listing_id": "not-on-page"}
    _bad(C.CardResearchPage, bad)                                   # best must be one of the listings
    bad = copy.deepcopy(page); bad["evidence"][0]["listing_id"] = "ghost"
    _bad(C.CardResearchPage, bad)                                   # evidence must point at a listing here
    bad = copy.deepcopy(page); bad["exclusions"] = [{"reason": "no_price", "count": 2}]
    _bad(C.CardResearchPage, bad)                                   # exclusions must add up to the research count
    bad = copy.deepcopy(page); bad["research"] = {**bad["research"], "status": "no_offers"}
    _bad(C.CardResearchPage, bad)                                   # no best listing without offers
