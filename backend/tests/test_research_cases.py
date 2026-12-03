"""B-10: research edge cases, end to end (owner: Bassel).

One offline deck job runs through the real pipeline (runner -> policy -> build_offer/validate_extraction/match_card
-> dedupe -> C2 builder) on fixture data that contains every awkward case, and each case is checked in the C2
output (`GET /v1/research/{id}/augmented`):

  duplicate      same eBay item under two URLs            -> one listing
  wrong language Japanese printing                         -> not a listing (language_mismatch), excluded
  stale          indexed page copy from months ago         -> still a listing, flagged in notes
  missing price  price not on the page (extraction guess)  -> not a listing, excluded
  other currency EUR offer                                  -> listed, but not in the USD average or best
  unsupported    CAD offer (C2 can't carry it)             -> not a listing, excluded
  empty search   no candidates at all                      -> research.status "no_offers", nulls
"""
import json
import uuid

from app import contracts as C
from app.agent import runner
from app.agent.augmented import build_augmented_basket

H = lambda user: {"X-Demo-User": user}  # noqa: E731
DEMO = json.loads(runner.FIXTURES.read_text(encoding="utf-8"))["cards"]
RECENT, STALE = "2026-12-01T10:00:00Z", "2026-08-01T10:00:00Z"

EX = {"is_single_listing": True, "card_name": "Charmander", "set_name": "Scarlet & Violet 151",
      "collector_number": "004/165", "price": "1.00", "currency": "USD", "shipping": "0.99",
      "shipping_scope": "per_order", "condition": "NM", "grade": None, "language": "en", "quantity_available": 1,
      "seller_name": None, "seller_feedback_pct": None, "seller_feedback_count": None, "in_stock": True, "notes": ""}


def _cand(url, variant, acquired=RECENT):
    host = url.split("/")[2].removeprefix("www.")
    return {"url": url, "title": "Charmander 004/165 151", "snippet": None, "acquired_at": acquired,
            "source": "ebay" if "ebay." in host else host, "query_variant": variant}


def _page(price):
    return f"Charmander 004/165 Scarlet & Violet 151 Near Mint. Price ${price}. Shipping $0.99. Add to cart."


CASES = {  # url -> (variant, acquired_at, extraction overrides, page text)
    "https://ebay.com/itm/111111111111": ("ebay", RECENT, {"price": "1.10", "seller_name": "dupseller"}, _page("1.10")),
    "https://www.ebay.com/itm/Charmander-151/111111111111": ("ebay", RECENT, {"price": "1.10", "seller_name": "dupseller"}, _page("1.10")),
    "https://ebay.com/itm/222222222222": ("ebay", RECENT, {"price": "0.30", "language": "ja", "set_name": "SV2a"}, _page("0.30")),
    "https://ebay.com/itm/333333333333": ("ebay", STALE, {"price": "0.90", "seller_name": "oldseller"}, _page("0.90")),
    "https://shopa.example/products/charmander": ("shops", RECENT, {"price": "0.75"}, "Charmander 4/165. Add to cart."),
    "https://shopb.example/products/charmander": ("shops", RECENT, {"price": "0.80", "currency": "EUR"}, _page("0.80")),
    "https://shopc.example/products/charmander": ("shops", RECENT, {"price": "1.20", "currency": "CAD"}, _page("1.20")),
}


def _replay(tmp_path):
    entry = {"card": DEMO["sv3pt5-4"]["card"], "search": {"ebay": [], "shops": []}, "extractions": {},
             "sellers": {}, "comparables": []}
    for url, (variant, acquired, over, page) in CASES.items():
        entry["search"][variant].append(_cand(url, variant, acquired))
        entry["extractions"][url] = {"ex": {**EX, **over}, "page_text": page}
    empty = {"card": DEMO["sv3pt5-5"]["card"], "search": {"ebay": [], "shops": []}, "extractions": {},
             "sellers": {}, "comparables": []}
    p = tmp_path / "cases.json"
    p.write_text(json.dumps({"_meta": {"kind": "replay", "captured_at": "2026-12-03T12:00:00Z"},
                             "cards": {"sv3pt5-4": entry, "sv3pt5-5": empty}}), encoding="utf-8")
    return p


def test_edge_cases_end_to_end(client, grant_credits, monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "REPLAY", _replay(tmp_path))
    grant_credits("cases", 60, "g-cases")
    r = client.post("/v1/research", headers=H("cases"), json={
        "mode": "deck", "items": [{"catalog_id": "sv3pt5-4", "quantity": 1}, {"catalog_id": "sv3pt5-5", "quantity": 2}],
        "max_credits": 30, "idempotency_key": uuid.uuid4().hex,
        "constraints": {"currency": "USD", "shipping_unknown": "estimate", "shipping_estimate_minor": 499}})
    jid = r.json()["job_id"]
    job = client.get(f"/v1/research/{jid}", headers=H("cases")).json()
    assert job["status"] == "succeeded", job["error"]
    assert sum(e["action"] == "extract_listing" for e in job["events"]) == len(CASES)  # every page was read

    c2 = C.AugmentedBasket.model_validate(client.get(f"/v1/research/{jid}/augmented", headers=H("cases")).json())
    char, mel = c2.items
    assert (char.card_id, mel.card_id) == ("sv3pt5-4", "sv3pt5-5")
    by_url = {li.listing_url: li for li in char.listings}

    # duplicate: one listing for the eBay item seen under two URLs
    assert sum(li.vendor_product_id == "111111111111" for li in char.listings) == 1
    # wrong language, missing price, unsupported currency: not listings at all
    assert "https://ebay.com/itm/222222222222" not in by_url
    assert "https://shopa.example/products/charmander" not in by_url
    assert "https://shopc.example/products/charmander" not in by_url
    # stale: kept, with its page age, and flagged
    stale = by_url["https://ebay.com/itm/333333333333"]
    assert stale.page_acquired_at == STALE and stale.vendor_id == "ebay:oldseller"
    # other currency: shown, but outside the USD numbers
    assert by_url["https://shopb.example/products/charmander"].currency == "EUR"

    R = char.research
    assert R.comparable_listing_count == 2                    # the deduped eBay item + the stale one (USD)
    assert R.average_asking_price_minor == 100                # (110 + 90) / 2
    assert R.excluded_listing_count == 4                      # JP, no price, CAD (not listings) + EUR
    assert char.best_listing.unit_price_minor == 90 and char.best_listing_covers_quantity is True
    assert R.status == "complete"
    notes = " ".join(R.notes)
    for phrase in ("3 offer(s) left out", "another currency", "more than 30 days old", "No catalog reference price"):
        assert phrase in notes, phrase

    # empty search: reported on the card, not as a failed job
    assert mel.research.status == "no_offers" and mel.best_listing is None and mel.listings == []
    assert mel.research.average_asking_price_minor is None and mel.research.comparable_listing_count == 0
    assert c2.data_label == "fixture"


def test_builder_merges_duplicates_it_receives():
    """The runner dedupes before the report; the builder still merges duplicates if it gets any."""
    from types import SimpleNamespace
    o = {"offer_id": "same", "card_id": "sv3pt5-4", "source": "shop.example", "seller_key": "shop.example:S",
         "seller_name": "S", "url": "https://shop.example/p", "external_id": "https://shop.example/p",
         "price_minor": 100, "currency": "USD", "shipping_minor": None, "shipping_scope": "unknown", "quantity": 2,
         "condition": "NM", "observed_at": "2026-12-03T10:00:00Z", "match_confidence": 1.0, "match_reasons": [],
         "caveats": [], "mocked": True}
    newer = {**o, "price_minor": 120, "observed_at": "2026-12-03T11:00:00Z"}
    job = SimpleNamespace(id="job-dup-0001", input={"items": [{"catalog_id": "sv3pt5-4", "quantity": 1}]},
                          constraints={"currency": "USD"}, finished_at=None)
    c2 = build_augmented_basket(job, {"cards": {"sv3pt5-4": {"card": DEMO["sv3pt5-4"]["card"], "quantity": 1}},
                                      "offers": [o, newer], "data_label": "fixture"})
    it = c2["items"][0]
    assert len(it["listings"]) == 1 and it["listings"][0]["unit_price_minor"] == 120  # most recent observation
    assert any("1 duplicate listing(s) merged" in n for n in it["research"]["notes"])


def test_listing_whose_image_is_another_card_is_not_this_card():
    """Riccardo's find (replay, card A): hyped.cards titled 'Charizard ex SIR 199/165' but its product image is the
    catalog image of sv3pt5-6. The image is URL-encoded inside a Next.js image proxy URL."""
    from app.agent.tools import build_offer
    from app.services.normalize import image_identity_conflict
    card = DEMO["sv3pt5-199"]["card"]
    page = ("![Charizard ex SIR 199/165](https://hyped.cards/_next/image?url=https%3A%2F%2Fimages.pokemontcg.io"
            "%2Fsv3pt5%2F6_hires.png&w=3840&q=75) Pokemon 151 Charizard ex 199/165 $115.00")
    assert image_identity_conflict(card, page) == "sv3pt5/6"
    ex = {**EX, "card_name": "Charizard ex", "collector_number": "199/165", "price": "115.00", "set_name": "151"}
    o = build_offer(card, {"url": "https://hyped.cards/shop/product/2", "acquired_at": None}, ex, page, "fixture")
    assert o["match_confidence"] == 0.0 and "image_shows_other_card:sv3pt5/6" in o["match_reasons"]
    # this card's own image (or a grid that includes it) is fine; other sets don't count
    assert image_identity_conflict(card, page.replace("%2F6_hires", "%2F199_hires")) is None
    assert image_identity_conflict(card, page + " images.pokemontcg.io/sv3pt5/199.png") is None
    assert image_identity_conflict(card, page.replace("sv3pt5%2F6", "sv2%2F6")) is None


def test_off_topic_search_results_are_dropped_before_reading():
    """Bug fix: a shop search returned a hotel page; live checks also found another card (Pidgeotto 017 for Pidgey 016)
    and a catch-all listing. They're dropped in search_listings, before any token is spent reading them."""
    from app.services.normalize import candidate_topic_problem as chk
    pidgey = DEMO["sv3pt5-16"]["card"]
    charizard = DEMO["sv3pt5-199"]["card"]
    c = lambda title, url, snippet=None: {"title": title, "url": url, "snippet": snippet}  # noqa: E731
    assert chk(charizard, c("Hotel Charizard Bay - book your room", "https://hotel.example/rooms")) is not None
    assert chk(charizard, c("Charizard ex Hotel - book your room", "https://hotel.example/rooms")) == "off_topic_number"
    assert chk(charizard, c("Seaside Resort & Spa", "https://resort.example/")) == "off_topic_name"
    assert chk(pidgey, c("Pidgeotto 017/165 151", "https://cardowners.com/pokemon/151/pidgeotto-17")) == "off_topic_name"
    assert chk(pidgey, c("Pokemon 151 Singles - Choose Your Card!", "https://ebay.com/itm/176140025537")) == "off_topic_name"
    # real listings in their usual shapes are kept
    assert chk(charizard, c("Charizard ex 199/165 Scarlet & Violet 151", "https://shop.example/p")) is None
    assert chk(charizard, c(None, "https://tier1games.com/products/charizard-ex-199-165-mew-199-165")) is None
    assert chk(charizard, c("Charizard EX #199 SIR", "https://ebay.com/itm/1")) is None
    assert chk(pidgey, c("Pidgey 016/165", "https://shop.example/pidgey")) is None
    assert chk(charizard, c("Charizard ex - Pokemon 151 special illustration", "https://shop.example/x")) is None  # set name


def test_search_listings_applies_the_topic_check(monkeypatch):
    from app.agent import tools
    hits = [{"url": "https://hotel.example/charizard-suite", "title": "Charizard Suite | Hotel", "snippet": "Book now"},
            {"url": "https://shop.example/products/charizard-ex-199-165", "title": "Charizard ex 199/165", "snippet": "$300"}]
    monkeypatch.setattr(tools.keenable, "search", lambda *a, **k: hits)
    got = tools.search_listings(DEMO["sv3pt5-199"]["card"], "shops")
    assert [g["url"] for g in got] == ["https://shop.example/products/charizard-ex-199-165"]


def test_shipping_must_be_backed_by_the_page():
    """Bug fix (shipping audit): shipping gets the same code check as price. Unbacked shipping becomes unknown, never 0."""
    from app.integrations.llm import validate_extraction as v
    ex = lambda ship, price="8.00": {**EX, "price": price, "shipping": ship}  # noqa: E731
    assert v(ex("1.49", "1.00"), "US $1.00 Shipping: US $1.49 eBay Standard Envelope") == []
    assert v(ex("0.99", "1.00"), "US $1.00 Shipping: US $1.49") == ["shipping_not_in_page"]            # made up
    assert v(ex("0", "6.99"), "US $6.99 Shipping: Free eBay Standard Envelope") == []                    # eBay format
    assert v(ex("0", "299.99"), "Price: $299.99 Free shipping Returns: 30 days") == []
    assert v(ex("0"), "Charizard ex $8.00 Add to cart") == ["free_shipping_not_in_page"]                 # no free claim
    page = "Charizard ex $8.00 Free shipping on orders over $100 Ships from Raleigh, NC"
    assert v(ex("0"), page) == ["free_shipping_threshold_not_met"]                                       # $8 < $100
    assert v(ex("0", "318.00"), "**Free US Shipping**On Orders Over $200 $318.00") == []                 # $318 qualifies
    assert v(ex("0", "40.00"), "$40.00 Free shipping only on orders $75+") == ["free_shipping_threshold_not_met"]


def test_unbacked_shipping_becomes_unknown_in_the_offer():
    from app.agent.tools import build_offer
    card = DEMO["sv3pt5-4"]["card"]
    page = "Charmander 004/165 Scarlet & Violet 151. Price $1.00. Free shipping on orders over $50. Add to cart."
    o = build_offer(card, {"url": "https://shop.example/charmander", "acquired_at": None},
                    {**EX, "price": "1.00", "shipping": "0", "shipping_scope": "per_order"}, page, "fixture")
    assert o["shipping_minor"] is None and o["shipping_scope"] == "unknown"   # unknown, not free
    assert "free_shipping_threshold_not_met" in o["caveats"]
    assert o["price_minor"] == 100                                           # the price itself is untouched
