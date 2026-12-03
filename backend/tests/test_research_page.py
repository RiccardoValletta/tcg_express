"""B-12: per-card research page (C2b) at GET /v1/research/{job_id}/cards/{card_id} (owner: Bassel)."""
import uuid

from app import contracts as C
from app.agent import runner

from .test_research_cases import _replay

H = lambda user: {"X-Demo-User": user}  # noqa: E731
DECK = [{"catalog_id": "sv3pt5-4", "quantity": 4}, {"catalog_id": "sv3pt5-5", "quantity": 3},
        {"catalog_id": "sv3pt5-6", "quantity": 2}]


def _job(client, user, items, **cons):
    r = client.post("/v1/research", headers=H(user), json={"mode": "deck", "items": items, "max_credits": 40,
                    "idempotency_key": uuid.uuid4().hex, "constraints": cons})
    assert r.status_code == 202, r.text
    return r.json()["job_id"]


def test_page_per_card_matches_c2_and_is_linked(client, grant_credits):
    grant_credits("page-ann", 60, "g-page-ann")
    jid = _job(client, "page-ann", DECK, shipping_unknown="estimate", shipping_estimate_minor=499)
    c2 = client.get(f"/v1/research/{jid}/augmented", headers=H("page-ann")).json()
    for item in c2["items"]:
        assert item["research_page_url"] == f"/v1/research/{jid}/cards/{item['card_id']}"
        r = client.get(item["research_page_url"], headers=H("page-ann"))
        assert r.status_code == 200, r.text
        page = C.CardResearchPage.model_validate(r.json())
        # same numbers as the card's C2 item, plus the why
        assert page.research.model_dump() == item["research"]
        assert (page.best_listing.listing_id if page.best_listing else None) == \
            (item["best_listing"]["listing_id"] if item["best_listing"] else None)
        assert page.card.card_id == item["card_id"] and page.card.quantity == item["quantity"]
        assert page.evidence and all(e.source_type == "fixture" for e in page.evidence)  # labeled provenance
        assert "Asking prices, not completed sales" in page.explanation.average
        assert "Shipping is shown separately" in page.explanation.best_listing


def test_page_guards(client, grant_credits):
    grant_credits("page-bob", 60, "g-page-bob")
    jid = _job(client, "page-bob", DECK[:2])
    assert client.get(f"/v1/research/{jid}/cards/sv3pt5-4", headers=H("page-mallory")).status_code == 404
    r = client.get(f"/v1/research/{jid}/cards/sv3pt5-199", headers=H("page-bob"))
    assert r.status_code == 404 and r.json()["error"] == "not_found"          # card not in this job


def test_page_explains_every_exclusion(client, grant_credits, monkeypatch, tmp_path):
    """The B-10 edge cases, seen through the research page: every left-out offer is counted by reason."""
    monkeypatch.setattr(runner, "REPLAY", _replay(tmp_path))
    grant_credits("page-cat", 60, "g-page-cat")
    jid = _job(client, "page-cat", [{"catalog_id": "sv3pt5-4", "quantity": 1}, {"catalog_id": "sv3pt5-5", "quantity": 2}],
               currency="USD", shipping_unknown="estimate", shipping_estimate_minor=499)
    page = C.CardResearchPage.model_validate(
        client.get(f"/v1/research/{jid}/cards/sv3pt5-4", headers=H("page-cat")).json())
    ex = {e.reason: e.count for e in page.exclusions}
    assert ex == {"identity_unconfirmed": 1, "no_price": 1, "unsupported_currency": 1, "other_currency": 1}
    assert sum(ex.values()) == page.research.excluded_listing_count
    assert "Left out:" in page.explanation.average and "another currency" in page.explanation.average
    assert page.best_listing.unit_price_minor == 90
    # empty search: a page that honestly says so
    empty = C.CardResearchPage.model_validate(
        client.get(f"/v1/research/{jid}/cards/sv3pt5-5", headers=H("page-cat")).json())
    assert empty.research.status == "no_offers" and empty.best_listing is None and empty.listings == []
    assert empty.explanation.best_listing == "No listing qualifies as a best offer for this card."
