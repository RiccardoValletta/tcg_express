# Contracts (the integration source of truth)
> **Owner:** Riccardo. Only the owner edits this file. Want a change? Add a Request in your brief and tell the owner. Every part builds against this, using the fixtures until the real thing exists.

**Conventions:** Python 3.11+. Module functions take and return plain JSON-serializable dicts/lists. `snake_case`, money in **integer minor units** + ISO currency, ISO 8601 UTC timestamps, `null` for unknown (never omit a key; **unknown shipping is never 0**). Functions **raise** on failure; unfinished ones raise `NotImplementedError`. The runner (`agent/runner.py`) owns fixture fallback and the `mocked` label.

## Services and ports
| Service | Owner | Run command | URL |
|---|---|---|---|
| API (+ bounded worker threads) | Riccardo | `cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000` | `http://localhost:8000` (`/docs` = Swagger, `/openapi.json`) |
| Frontend (static, served by the API) | Riccardo | same process | `http://localhost:8000/app/` (`/` redirects to `/app/landing.html` (J-26); its "Find your cards" button opens the deck page `/app/flow.html`) |

## Repository layout
```
backend/app/api/            Riccardo  HTTP routes, schemas, auth/rate limit
backend/app/agent/          Bassel    policy.py (deterministic), tools.py, runner.py (bounded loop)
backend/app/integrations/   Bassel: keenable.py, catalog.py, llm.py · Jaime: creem.py
backend/app/optimizer/      Jaime     basket.py (CP-SAT + baseline), ranking.py
backend/app/services/       Jaime: credits.py · Bassel: normalize.py · Riccardo: deck_parser.py
backend/app/models/         Riccardo  orm.py (spec §7 data model)
backend/fixtures/           Riccardo  demo_fixtures.json (labeled replay + synthetic deck)
backend/tests/              everyone  pytest; keep green
frontend/ infra/ scripts/ docs/ .kiro/   Riccardo
```

## Module functions
### `integrations/keenable.py` (Bassel)
```python
def search(query: str, max_results=10, snippet_max_length=400, mode="pro",
           exclude_domains: list[str] | None = None,  # hosts or suffixes (".co.uk") never returned
           query_time: str | None = None,             # ISO time: search the web as it stood then (Keenable time machine); None = now
           ) -> list[SearchResult]                     # [{title, url, snippet|None, acquired_at|None, published_at|None}]
def fetch(urls: list[str], max_age_hours: int | None = None) -> list[FetchResult]  # None = stored copy ok
```
### `integrations/catalog.py` (Bassel)
```python
def search_cards(name, set_hint=None, number=None, limit=10) -> list[CardCandidate]
def get_card(catalog_id: str) -> CardCandidate
def parse_free_text(q: str) -> {"name", "number", "set"}
```
### `integrations/llm.py` (Bassel)
```python
def extract_listing(page_text: str, url: str, card_hint: str) -> Extraction   # JSON-schema output, no tools
def validate_extraction(ex: Extraction, page_text: str) -> list[str]          # e.g. "price_not_in_page"
def to_minor(amount: str | None) -> int | None
```
### `agent/tools.py` (Bassel): the only actions the agent can take
`resolve_card(catalog_id)`, `search_listings(card, variant: "ebay"|"shops") -> list[Candidate]`, `extract_listing(card, candidate) -> Offer`, `investigate_seller(offer) -> SellerInvestigation`, `find_comparables(card) -> list[Comparable]`. `optimize_basket`/`finish_report` are deterministic steps in the runner.
### `agent/policy.py` (Bassel)
```python
def next_action(cards: dict[str, CardState], mode: "card"|"deck") -> Action | Stop
# Action(name, card_id, args, reason_code); Stop(reason). Costs: config.ACTION_COSTS.
```
### `integrations/creem.py` (Jaime)
```python
def create_checkout(product_id, request_id, success_url, metadata) -> {"provider_checkout_id", "checkout_url"}
def verify_signature(raw_body: bytes, signature_header: str | None) -> bool
```
### `services/credits.py` (Jaime)
```python
balance(s, user_id) -> {"available", "reserved", "spent"}
grant(s, user_id, amount, key, payment_ref=None) -> (row, created: bool)
reserve(s, user_id, job_id, amount)            # raises InsufficientCredits
consume(s, user_id, job_id, amount, key)       # raises BudgetExceeded
settle(s, user_id, job_id) -> released         # idempotent
```
### `optimizer/` (Jaime)
```python
basket.solve(demand: {card_id: qty}, offers: list[Offer], constraints) -> BasketResult
basket.baseline_cheapest_per_card(demand, offers, constraints) -> Baseline
ranking.rank_offers(offers, constraints) -> {"ranked", "excluded", "median_landed_minor", "comparables"}
```

## HTTP endpoints (all JSON; errors are `{error, message, details}`)
Auth: `Authorization: Bearer <Supabase JWT>` when `SUPABASE_JWT_SECRET` is set; otherwise dev header `X-Demo-User: <name>`.
- `GET /health` → `{ok, use_mocks, keenable, creem, creem_mode, llm_model}`
- `GET /v1/cards/search?q=Charizard ex 199/165` → `{query, candidates: CardCandidate[], cached, mocked, source?, catalog_built_at?}` (free, rate limited). Since R-10 live mode searches the **local card database** (`source: "local_catalog"`, partial names like `pik`, identity only: `reference_prices: []`); the upstream API (and its strict free quota) is only the fallback when the database file is missing.
- `GET /v1/cards/chase?limit=24&per_set=3` → `{cards: (CardCandidate & {image, cached, chase_tier})[], basis: "rarity", source, note}` (J-26, landing page; **public**, rate limited 600/h). "Top chase" = rarity tier (Special Illustration Rare, Hyper Rare, Secret… then Illustration/Ultra Rare), newest sets first, one printing per name, ≤ `per_set` per set, already-cached art first. No prices or popularity implied.
- `GET /v1/cards/{card_id}` → one C1 `CanonicalCard` (R-05b; contracts/README.md → C1) from the local card database (else a demo card); identity only; 404 `not_found` for unknown ids.
- `GET /v1/cards/{card_id}/image` → the card image (PNG/WebP) from our cache (R-11): public (no auth, for `<img>`), downloaded once from images.pokemontcg.io with TCGdex as fallback; 404 `image_not_found` for unknown ids. `CardCandidate.image_url` is unchanged (the catalog link, used by the UI as fallback).
- `POST /v1/deck/parse {text}` → `{items: [{line_no, raw, quantity, name, set, number, candidates, ambiguous}], errors}`
- `POST /v1/research {mode, items: [{catalog_id, quantity}], constraints, max_credits, idempotency_key}` **or** (R-08) `{basket: CanonicalBasket (C1), constraints?, max_credits?, idempotency_key}` → `202 {job_id, status, credits_reserved, basket_id?}`. With a basket: `mode` defaults to `deck`, `max_credits` to 6 per distinct card, `basket.currency`/`min_condition` set the constraints, and the job keeps `basket_id` (C2 reuses it). Both or neither → 422 · `402 insufficient_credits {available, requested}`
- `GET /v1/research/{id}?after_seq=0` → `{job_id, mode, status, stop_reason, error, credits: {budget, used, reserved_remaining}, events: JobEvent[], report: Report|null}` (404 if not owner)
- `POST /v1/research/{id}/cancel` → `{job_id, status, cancel_requested}`
- `GET /v1/research-latest?mode=deck|card` → caller's most recent finished `{job_id, status, finished_at, report}` (404 if none). Demo safety: "Show last result".
- `GET /v1/credits` → `{available, reserved, spent, packs: [{pack, credits, price_minor, currency, available}]}`
- `POST /v1/billing/checkout {pack}` → `{checkout_id, checkout_url, mocked}`. Redirect to `checkout_url`; on return, poll `/v1/credits`.
- `GET /v1/billing/return`: redirect landing → 307 to `/app/?checkout=returned`; **not** proof of payment.
- `POST /v1/billing/mock-pay/{checkout_id}`: only when `USE_MOCKS=true`.
- `POST /v1/webhooks/creem`: raw body, header `creem-signature` (hex HMAC-SHA256). → `{outcome: granted|duplicate|duplicate_checkout|ignored|rejected_*}`

## Pay-per-optimization unlock (accepted 11:19; backend: Jaime, UI: Riccardo)
Flow: deck → research (free, bounded) → **locked preview** → pay one optimization (CREEM) → verified webhook → **basket unlocked once**.
- `POST /v1/research {mode:"deck", ...}`: deck jobs no longer need credits (`PAY_PER_REPORT=true`); `max_credits` still caps research actions. Response unchanged + `locked: true`. (Card mode is unchanged.)
- `GET /v1/research/{id}` while locked → same shape, but `report` is a preview: `{locked: true, mode, data_label, stop_reason, metrics, limitations,
  preview: {cards: n, offers_found: n, sellers: n, basket_total_minor, baseline_total_minor, savings_minor, currency}}`. **No basket lines, sellers or URLs** until unlocked. Totals are the real computed values (nothing invented).
- `POST /v1/billing/checkout {job_id}` → `{checkout_id, checkout_url, mocked}` for the single product `CREEM_PRODUCT_OPTIMIZATION` (one-time, €1.99 test mode). Errors: `404 not_found` (not owner), `409 not_ready` (job not succeeded), `409 already_unlocked`. The old `{pack}` body stays accepted for the wallet path (deferred).
- Webhook `checkout.completed` whose checkout session has a `job_id` → unlock that job exactly once (key `unlock:<job_id>`, plus the existing unique event id). The redirect never unlocks.
- After unlock, `GET /v1/research/{id}` returns the full `Report` with `locked: false` and `unlocked_at`.
- Mock mode: `POST /v1/billing/mock-pay/{checkout_id}` goes through the same unlock path.
- Data model: `research_jobs.unlocked_at` (nullable), `checkout_sessions.job_id` (nullable). Env: `CREEM_PRODUCT_OPTIMIZATION`, `PAY_PER_REPORT`.
- Tests (Jaime): unlock once on duplicate/resend; another user can't buy or read; locked report has no URLs.

## Shared data types
```ts
type CardCandidate = { catalog_id: string; game: "pokemon"; name: string; set_name: string|null; set_code: string|null;
  collector_number: string|null; printed_total: number|null; rarity: string|null; language: string|null;
  release_date: string|null; image_url: string|null;
  reference_prices: { source: "tcgplayer_aggregate"|"cardmarket_aggregate"; variant: string; currency: string;
    market_minor: number; low_minor: number|null; updated_at: string|null; url: string|null }[] };
type Candidate = { url: string; title: string|null; snippet: string|null; acquired_at: string|null; source: string; query_variant: string };
type Offer = { offer_id: string; card_id: string; source: string; seller_key: string|null; seller_name: string|null;
  url: string; external_id: string; price_minor: number|null; currency: string|null; shipping_minor: number|null;
  shipping_scope: "per_item"|"per_order"|"unknown"; quantity: number|null; condition: string|null; grade: string|null;
  language: string|null; observed_at: string; match_confidence: number; match_reasons: string[];
  seller_reputation: {feedback_pct: number|null; feedback_count: number|null; source: string; url: string}|null;
  caveats: string[]; evidence: Evidence[]; mocked?: boolean; seller_investigation?: object };
type Evidence = { url: string; field: string; value: string|null; source_type: "keenable_fetch"|"fixture"|"catalog"; retrieved_at: string; confidence: number };
type JobEvent = { seq: number; action: string; status: "started"|"done"|"error"|"skipped"; reason_code: string|null;
  message: string; credits: number; mocked: boolean; ts: string };
type Report = { mode: "card"|"deck"; stop_reason: string; cancelled: boolean; data_label: "live"|"mixed"|"fixture";
  cards: Record<string, {card: CardCandidate; quantity: number; comparables: object[]; reference_prices: object[]}>;
  offers: Offer[]; limitations: string[];
  metrics: { actions: number; credits_used: number; credits_budget: number; live_steps: number; mocked_steps: number; llm_tokens: number; latency_s: number };
  ranking?: { ranked: (Offer & {landed_minor: number; seller_reliability: {level: "strong"|"good"|"mixed"|"thin"|"unknown"; score: number|null; why: string};
               listing_risk: string[]; evidence_completeness: number; score: number})[]; excluded: {offer_id, url, reason}[];
               median_landed_minor: number|null; comparables: number };
  basket?: { status: "optimal"|"feasible"|"infeasible"; partial: boolean; total_minor: number|null; currency: string;
    basket: { seller_key: string; lines: {offer_id, card_id, url, quantity, unit_price_minor, item_shipping_minor, shipping_estimated, stock_assumed}[];
              items_minor: number; order_shipping_minor: number; subtotal_minor: number }[];
    unfulfilled: {card_id: string; missing: number}[]; ineligible: {offer_id: string; reason: string}[];
    solver: {status: string; gap: number; wall_time_s: number} };
  baseline?: { name: "cheapest_listed_price_per_card"; total_minor: number|null; sellers: number; unfulfilled: object[] };
  savings_minor?: number|null };
```
Stop reasons: `budget_exhausted | action_limit | deadline | cancelled | diminishing_returns`. Reason codes: `initial_discovery | independent_source | insufficient_comparables | missing_shipping | anomalous_price | unverified_seller | insufficient_reference`.

## Environment variables
| Var | Used by | Owner |
|---|---|---|
| `USE_MOCKS` | runner, routes (fixtures, no network) | Riccardo |
| `PUBLIC_BASE_URL`, `FRONTEND_ORIGINS`, `DATABASE_URL`, `SUPABASE_JWT_SECRET` | api/db | Riccardo |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` (default `claude-opus-5-5`) | llm.py | Bassel |
| `KEENABLE_API_KEY` (empty = keyless) | keenable.py | Bassel |
| `CREEM_API_KEY` (`creem_test_…`), `CREEM_WEBHOOK_SECRET`, `CREEM_PRODUCT_CREDITS_SMALL`, `CREEM_ALLOW_LIVE` (never set) | creem.py, routes | Jaime |

## Fixtures
- `backend/fixtures/demo_fixtures.json` → `cards[catalog_id] = {card, search: {ebay, shops}, extractions: {url: {ex, page_text}}, sellers, comparables}`. `_meta` says which values were observed live vs illustrative. Changing the **shape** is a contract change.
- Demo cards: `sv3pt5-199` (single), `sv3pt5-4`, `sv3pt5-5`, `sv3pt5-6` (deck), beginner deck adds `sv3-125`, `sv3-164`, `sv3pt5-16`, `sv3pt5-17` (synthetic `*.example` shops).

## Changelog (newest first)
- 15:47: documented `GET /v1/cards/chase` and the `/` → `/app/landing.html` redirect (J-26, Jaime, merged in #33; reviewed by Riccardo). Affects: nobody (additive).
- 15:16: added `GET /v1/cards/{card_id}` → `CanonicalCard` (R-05b). Affects: nobody (additive).
- 15:04: `POST /v1/research` accepts a C1 `basket` (R-08); response adds `basket_id`. Old `items` body unchanged. Affects: Bassel (C2 `basket_id` now = the C1 id).
- 14:44: documented `keenable.search(exclude_domains, query_time)` and `published_at` in results (Bassel's request; already in code). Affects: nobody (additive).
- 14:35: added `GET /v1/cards/{card_id}/image` (card image cache, R-11). Env `CARD_IMAGE_DIR`. Affects: nobody (additive).
- 14:00: `/v1/cards/search` and `/v1/deck/parse` use the local card database (R-10); search response adds optional `source`, `catalog_built_at`. Same `CardCandidate` shape and ids. Affects: nobody (additive); Bassel: `resolve_card` still calls pokemontcg.io for reference prices.
- 11:19: accepted Jaime's pay-per-optimization contract (checkout takes `job_id`; basket locked until the verified webhook). Affects: Jaime (backend), Riccardo (UI), Bassel (none).
- 11:01: added `GET /v1/research-latest`. Affects: nobody (additive).
- 10:58: frontend served at `/app/`; `/v1/billing/return` now redirects to the app. Affects: Jaime (CREEM success_url flow).
- 10:10: v0 contract. Affects: everyone.
