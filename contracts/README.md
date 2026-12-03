# CardScout module contracts v1 (PROPOSED 2026-12-03 13:07, pending sign-off: TASKS.md gate G1)

Three modules are developed on independent branches and meet only through these payloads.
**Build against the fixtures here until the other side exists.** The typed models in
[`backend/app/contracts.py`](../backend/app/contracts.py) are the source of truth; `schemas/` holds JSON Schema
exports for non-Python consumers (frontend JS, other agents), and `backend/tests/test_contracts.py` keeps the
fixtures, schemas and hand-off invariants in sync.

```
 Riccardo: search + deck            Bassel: Keenable research              Jaime: checkout + orders
 ┌────────────────────┐  Canonical  ┌───────────────────────┐  Augmented  ┌────────────────────────┐
 │ GET /v1/cards/...  │──Basket────▶│ POST /v1/research     │──Basket───▶│ POST /v1/checkout/quote│
 │ flow.html deck     │   (C1)      │ GET /v1/research/{id} │   (C2)      │ POST /v1/orders        │
 └────────────────────┘             │   /augmented          │──▶ free     │ GET  /v1/orders/{id}   │
                                    └───────────────────────┘  summary UI └──────────┬─────────────┘
                                         QuoteRequest (C3, from UI, no prices) ──────▶│
                                         CheckoutQuote (C4) / OrderConfirmation (C5) ◀┘──▶ checkout + confirmation UI
```

| # | Payload | Producer → consumer | Model / schema | Fixture | Endpoint (status) |
|---|---|---|---|---|---|
| C1 | `CanonicalBasket` | Riccardo (deck page) → Bassel (research) | `CanonicalBasket` / `schemas/canonical_basket.v1.schema.json` | `fixtures/canonical_basket.demo.json` | `POST /v1/research` body `{basket, max_credits?, idempotency_key}`: **done R-08 (15:05)**; producer `frontend/basket.js` (deck page) + `backend/app/api/canonical.py`; old `{mode, items}` body still accepted |
| C2 | `AugmentedBasket` | Bassel → free-summary UI + Jaime | `AugmentedBasket` / `augmented_basket.v1` | `fixtures/augmented_basket.demo.json` | `GET /v1/research/{job_id}/augmented`: **TODO B-09** (today: `report.offers` + `report.ranking`/`report.basket`) |
| C3 | `QuoteRequest` | checkout UI → Jaime | `QuoteRequest` / `quote_request.v1` | `fixtures/quote_request.demo.json` | `POST /v1/checkout/quote`: **TODO J-03** |
| C4 | `CheckoutQuote` | Jaime → checkout UI | `CheckoutQuote` / `checkout_quote.v1` | `fixtures/checkout_quote.demo.json` | response of `POST /v1/checkout/quote`: **TODO J-03/J-04** |
| C5 | `OrderConfirmation` | Jaime → confirmation UI | `OrderConfirmation` / `order_confirmation.v1` | `fixtures/order_confirmation.simulation.json` | `POST /v1/orders {quote_id, acknowledge_changes}`, `GET /v1/orders/{id}`: **TODO J-05b/J-07/J-08** |

All endpoints keep the existing API conventions (`docs/contracts.md`): JSON, errors `{error, message, details}`,
auth `X-Demo-User` in dev, owner-scoped 404s.

## Rules for every payload
1. **Money** = integer minor units (`*_minor`) + ISO currency. This is the repo convention and is decimal-safe; the
   planning brief's decimal examples (`219.0`) map to `21900`. One currency per basket; offers in other currencies are
   excluded with a reason, never converted without a documented rate source and timestamp.
2. **Unknown is `null`, never 0**: shipping, tax, stock, average. A null shipping forces `shipping_scope: "unknown"`
   (C2) / `shipping_status: "unknown"` (C4/C5), and the payable `total_minor` stays `null`; show `known_total_minor`
   plus `unresolved_charges` instead.
3. **`card_id` + `quantity` are preserved end to end** (C1 → C2 → C3 → C4/C5). `card_id` is the catalog id
   (pokemontcg.io, e.g. `sv3pt5-6`); `number` is the collector number only and `printed_total` is separate.
4. **Provenance**: every price is a `Listing` with `listing_url`, `observed_at` and `source`; `mocked: true` and
   `data_label: "fixture"|"mixed"` must be shown in the UI. Prices are **asking** prices (`price_basis: "asking"`);
   never call the average a market value or a sale price.
5. **The client never sends prices** (C3 has listing ids only, extra keys are rejected). Jaime's server re-reads the
   researched listing, recomputes every total, and reports changes in `CheckoutQuote.changes` for acknowledgement.
6. **Payment ≠ purchase.** `payment_status` and `fulfillment_status` are separate. `mode: "simulation"` never
   charges. `vendor_order_confirmed` requires a real `vendor_order_id`; nothing is invented.
7. Extra keys are rejected (`extra="forbid"`): add a field = contract change (below).

## Card identity (all payloads)
A card is **a name plus a unique identifier** (TASKS.md D-13):
- `card_id`: CardScout's key for one exact printing. Opaque, stable, unique across CardScout; **never parse it**.
  `card_id_issuer` says who minted it: `"pokemontcg.io"` today (the local demo catalog, D-12), Riccardo's search engine later.
- `identifiers[]`: other ids for the **same printing**, each `{kind, issuer, value, url|null}`:
  `kind` = `catalog` (another card database, e.g. `tcgdex`) · `manufacturer` (code printed on the card, issuer `pokemon`,
  e.g. `"MEW 006/165"`) · `seller` (a shop's SKU/product id, issuer = shop host) · `marketplace` (e.g. `tcgplayer` product id)
  · `barcode` (GTIN/UPC, sealed product). Aliases only (not `card_id` itself), no duplicates, and within one basket an
  identifier may point at **one card only**.
- `name`: display name as printed (`"Charizard ex"`). Name alone never identifies a card (3 printings share it).
- **Swapping the catalog:** when Riccardo's engine replaces the local demo catalog, it may mint new `card_id`s but must
  keep the old ones as `identifiers` (`kind:"catalog", issuer:"pokemontcg.io"`) so fixtures, replays and research jobs
  still resolve.
- **Listings** carry the seller's own id in `Listing.vendor_product_id` and say how they were matched
  (`match_confidence`, `match_reasons`, e.g. `identifier:tcgplayer:517045` for an exact id match).

## C1 `CanonicalBasket` (Riccardo → Bassel)
`{contract_version:"1", basket_id, created_at, destination_country:"US", currency:"USD", min_condition|null, items:[BasketItem]}`
`BasketItem` = `{card_id, card_id_issuer, identifiers[], game:"pokemon", name, set_id, set_name, number, printed_total,
variant|null, language:"en", rarity, image_url, quantity 1..60}`.
Unique `card_id` per basket (merge quantities). Mapping from today's `CardCandidate`: `catalog_id→card_id`
(`card_id_issuer:"pokemontcg.io"`), `collector_number→number`, rest 1:1; `variant` is new (null until the catalog
exposes printings). `set_id` is always the **catalog** set id (`sv3pt5`): live pokemontcg.io puts the printed code
(`MEW`) in `set_code`, so the producer takes the set id from the catalog id and adds the printed code as a
`manufacturer` alias (`"MEW 006/165"`); no alias when the printed code is unknown. Producer:
`backend/app/api/canonical.py` (`basket_item_from_candidate`, `canonical_basket`), tested in `tests/test_canonical.py`.

## C2 `AugmentedBasket` (Bassel → UI + Jaime)
`{contract_version, basket_id, research_job_id, currency, researched_at, data_label, items:[AugmentedItem]}`;
`AugmentedItem` = `BasketItem` + `research` + `best_listing|null` + `best_listing_covers_quantity` + `listings|null`
+ `research_page_url|null` (link to that card's research page, C2b).
**Bassel's deliverable** = this list of cards with the link to the best source per card (`best_listing.listing_url`),
plus a per-card research page. Both are free (D-10): no payment gate on C2 or C2b.
- `research = {status: complete|partial|no_offers|failed, price_basis:"asking", average_asking_price_minor|null,
  comparable_listing_count, excluded_listing_count, conditions_included[], currency, researched_at, notes[]}`.
  Average = arithmetic mean of the comparable listings' unit asking prices (same card, currency, allowed condition,
  not sold out); null exactly when the count is 0.
- `best_listing` = lowest `unit_price_minor` among qualifying listings whose known stock covers the quantity
  (else the lowest overall with `best_listing_covers_quantity: false`); null when none qualifies.
- `Listing = {listing_id, card_id, vendor_id, vendor_name, source, listing_url, vendor_product_id|null, match_confidence,
  match_reasons[], unit_price_minor, currency, condition, quantity_available|null, shipping_minor|null, shipping_scope,
  availability, observed_at, page_acquired_at, mocked}`.
- **Builder rules (D-15; B-06/B-07 implement them in `services/normalize.py`, B-09 applies them):**
  - A runner offer with no confirmed price (`price_minor: null`, e.g. the price wasn't found on the page) or with
    `match_confidence` below 0.6 is not a `Listing`; it counts in `excluded_listing_count`.
  - eBay offers without a seller name get `vendor_id = "ebay:item:<item id>"`, so `vendor_id` is never null.
  - The average includes listings with unknown condition (most eBay pages state none) and says so in `notes`.
  - Listings priced below 0.3× or above 3× the catalog reference price (same currency) are suspected wrong items:
    left out of the average **and** not eligible as `best_listing`, counted in `excluded_listing_count`, but still
    shown in `listings` with their price and a note.
  - **No reference price** in the job's currency → the **median** of the listings that pass every other filter is the
    reference, when there are at least 3 of them (revised 16:51: a single extreme asking price can't move a median, while
    with 3–5 listings it inflates a mean or a standard deviation enough to hide itself). Fewer than 3 → no outlier check,
    and the notes say so. `normalize.effective_reference`.
    Below a **$5 median** only the high side (> 3×) is checked (17:04 fix by Bassel): honest listings of a cheap common often
    differ 3–4× (live Charmander 23¢ / 99¢ / $1.00), so the low cutoff would drop the genuine cheapest offer.

## C2b `CardResearchPage` (Bassel → per-card research page; B-18, PROPOSED 15:34)
`GET /v1/research/{research_job_id}/cards/{card_id}` (owner-scoped, free like C2). `AugmentedItem.research_page_url`
holds that path. Payload: `{contract_version, research_job_id, card: BasketItem, currency, researched_at, data_label,
research: Research, best_listing|null, best_listing_covers_quantity|null, listings: [Listing], exclusions: [{reason, count}],
evidence: [{listing_id, field, value|null, url, source_type, retrieved_at, confidence}], explanation: {average, best_listing}}`.
- Same numbers as the card's C2 item (`research`, `best_listing`); the page adds *why*: every listing (comparable or not),
  the exclusion counts by reason (`no_price`, `identity_unconfirmed`, `unsupported_currency`, `other_currency`, `sold_out`,
  `condition_not_allowed`, `price_outlier`, plus `duplicate` merges), per-field evidence with source URL and retrieval
  time, and a plain-language explanation of the average and the best-listing choice.
- Validated: listings belong to the card; `best_listing` is one of them; evidence points at listings on the page;
  exclusions (except `duplicate`) add up to `research.excluded_listing_count`; one currency.
- Fixture: `fixtures/card_research_page.demo.json` (Charmander from the C2 demo). Schema: `schemas/card_research_page.v1.schema.json`.

Mapping from today's runner `Offer` (`backend/app/agent/runner.py`, `docs/contracts.md`): `offer_id→listing_id`,
`seller_key→vendor_id`, `seller_name→vendor_name`, `url→listing_url`, `external_id→vendor_product_id`, `match_confidence`/`match_reasons` 1:1, `price_minor→unit_price_minor`,
`quantity→quantity_available`, `shipping_minor`/`shipping_scope` 1:1, `observed_at` 1:1, `mocked` 1:1,
indexed-copy date from the `indexed_copy_<date>` caveat → `page_acquired_at`.

## C3 `QuoteRequest`, C4 `CheckoutQuote`, C5 `OrderConfirmation` (Jaime)
- C3 `{contract_version, basket_id, research_job_id, lines:[{card_id, quantity, listing_id}]}`. No prices.
- C4/C5 share the totals block: `{currency, vendor_groups[], subtotal_minor, shipping_total_minor|null, fees_minor,
  tax_minor|null, known_total_minor, total_minor|null, unresolved_charges[]}`. A `VendorGroup` is
  `{vendor_id, vendor_name, items:[OrderLine], items_subtotal_minor, shipping_minor|null, shipping_status,
  checkout_url, vendor_order_id|null, vendor_order_url|null, fulfillment_status}`; an `OrderLine` is
  `{card_id, name, quantity, listing_id, listing_url, unit_price_minor, line_total_minor, price_status, observed_at}`.
  Vendor shipping = max per-order shipping + Σ per-item shipping × quantity (same rule as `optimizer/basket.py`).
- C4 adds `{quote_id, basket_id, research_job_id, created_at, expires_at, changes[]}`.
- C5 adds `{order_id, quote_id, basket_id, mode: simulation|creem_test, payment_status: not_charged|payment_pending|paid|failed|refunded,
  fulfillment_status: not_submitted|vendor_order_pending|vendor_order_confirmed|partially_failed|failed|refunded, payment_ref, created_at}`.
  Per TASKS.md D-07, CREEM may not charge for the cards (physical goods), so the MVP order is `mode: "simulation"`;
  `creem_test` is reserved for a permitted digital charge. What CREEM sells is being reworked by Jaime (D-10, J-18);
  C3–C5 may change on Jaime's branch, through the procedure below.

## Working independently
- **Producer:** emit exactly the model (`Model.model_validate(payload)` in your endpoint or test) and add a test that
  your real output validates. **Consumer:** load the fixture (`contracts/fixtures/*.json`) until the producer lands.
- Commands: `cd backend && pytest -q tests/test_contracts.py` · regenerate schemas: `cd backend && python -m app.contracts`.

## Changing a contract
Propose it in your brief's Requests and in TASKS.md Decision Log. On agreement: edit `backend/app/contracts.py`, update
fixtures, run `python -m app.contracts`, keep `tests/test_contracts.py` green, add a changelog line here, and push it
as its own `docs/contract-<topic>` branch merged first (CLAUDE.md git workflow). Breaking changes bump `contract_version`.

## Changelog
- 2026-12-03 17:04: D-15 median fallback refined (fix by Bassel): below a $5 median only the > 3× side is checked, so a
  cheap card's genuine cheapest offer isn't dropped. No payload change.
- 2026-12-03 16:51: D-15 revised (fix after the freeze, proposed by Riccardo, needs Bassel's approval): without a catalog
  reference the 0.3×/3× outlier check uses the median of ≥ 3 comparable listings instead of being skipped. No payload change.
- 2026-12-03 15:34: C2b `CardResearchPage` defined (B-18, Bassel; PROPOSED, needs Jaime + Riccardo): model, fixture, schema,
  `test_card_research_page_rules`; `research_page_url` documented as `/v1/research/{job_id}/cards/{card_id}`.
  Additive (new payload), no change to C1–C5.
- 2026-12-03 14:26: **C2 signed off by Bassel (B-01).** `AugmentedBasket`/`Research`/`Listing` v1 checked against real
  runner output (live card + deck runs 12:24): all fields producible; the gaps (unpriced offers, eBay without seller
  name, unknown condition, wrong-item outliers) are covered by the D-15 builder rules, no payload change.
  C1 in (`CanonicalBasket`) accepted as signed by Riccardo (R-02).
- 2026-12-03 14:10: C2 builder rules (D-15, Bassel; reviewed with Jaime + Riccardo): unpriced/unmatched offers excluded,
  eBay `vendor_id` fallback, unknown condition in the average, reference outliers (<0.3× / >3×) out of the average
  and best_listing, no reference → no outlier check. No model change. The earlier source-lock proposal is dropped
  (D-14: tokens only, sellers and links visible once researched). Bassel signs off C2 (B-01).
- 2026-12-03 13:24: v1 revised (still proposed). Card identity = name + unique id: `card_id_issuer` + `identifiers[]`
  (manufacturer/seller/marketplace/catalog aliases); `Listing.vendor_product_id`, `match_confidence`, `match_reasons`;
  `AugmentedItem.research_page_url` + C2b placeholder owned by Bassel. Decisions D-10, D-12, D-13 (Jaime, team).
- 2026-12-03 13:07: v1 proposed (C1–C5, fixtures from the demo deck, 14 contract tests). Drafted by Jaime's agent from
  `CardScout_Agent_Task_Planning_Brief.md` §4; needs sign-off by Riccardo (C1), Bassel (C2), Jaime (C3–C5).
