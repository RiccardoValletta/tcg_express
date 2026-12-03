# CardScout — Agent-Oriented Implementation Planning Brief

> **Purpose:** Feed this file to the coding agent maintaining the repository. Its first job is to inspect the actual repository, reconcile this brief with existing code, and generate or update a shared `TASKS.md` that all developers' coding agents use to select, execute, test, and record their next task.
>
> **Do not treat this brief as the live task board.** `TASKS.md` is the canonical, continuously maintained task board. This brief defines requirements, ownership, sequencing, and the task-board protocol.

## 1. Product and current strategy

CardScout is a trading-card discovery, price research, and consolidated-basket checkout prototype. A user searches for individual cards, adds quantities to a list, submits the list for marketplace research, receives a **free** summary of each card's artwork, identity, average observed market price, lowest qualifying offer, and seller link, and can proceed toward a consolidated checkout and order summary.

Three independently developed modules must integrate through explicit, versioned data contracts:

1. **Ricardo — Card catalog/search and selection:** Identify the exact cards requested and build the canonical basket.
2. **Basil — Keenable marketplace research:** Enrich each requested card with comparable listing evidence, average price, best qualifying listing, and purchase URL; optionally build evidence-rich card-detail pages.
3. **James / Jaime — CREEM checkout and order management:** Consume Basil's enriched basket, group by vendor, validate prices and availability, investigate whether a compliant single-payment physical-goods checkout is supported, implement permitted test checkout and reliable order confirmation, and optionally orchestrate actual vendor orders where permitted.

**Current strategy supersedes earlier proposals:** No paid research credits are required for the free summary. Do not build deck optimization, autonomous hunting, collection tracking, Verda, Boat, Framer, or AWS-specific infrastructure unless an existing requirement or measured need justifies it. Kiro and Lovable are development accelerators, not required runtime components. Prefer the smallest working architecture compatible with the repository. CREEM spelling is intentional; Keenable spelling is intentional.

## 2. Definition of MVP

A complete MVP demonstration follows this path:

1. User types a card name or partial term.
2. Search returns distinguishable cards with artwork, game, set, number, and unique identity where available.
3. User adds cards and quantities to a basket and can remove/edit them.
4. User starts marketplace research for the basket.
5. Keenable retrieves matching vendor listings and their evidence; the backend normalizes and validates results.
6. Free summary displays card artwork, name/set/number, average observed comparable listing price, best qualifying price, seller identity, and a working listing link, with clear unavailable/limited-data states.
7. Checkout page groups selected best offers by vendor, recomputes totals server-side, shows known versus unknown shipping/fees, and handles price/stock changes.
8. **Only if CREEM's applicable policies and APIs support the actual transaction model**, complete one CREEM test payment for the basket. Otherwise demonstrate a clearly labeled simulated physical-order flow and provide direct vendor checkout links; never charge a customer for physical goods that the system cannot lawfully or reliably fulfill.
9. Confirmation page accurately distinguishes payment received, vendor ordering pending, vendor order confirmed, failed, and refunded; it lists each card, quantity, vendor, amounts, and actual vendor order references when available.

Do not label payment success as completed purchase from vendors. No invented vendor orders, tracking numbers, historical prices, or completed sales.

## 3. Ownership and task inventory

### Ricardo — Card catalog and selection (R)

| ID | Task | Acceptance / output | Dependencies | Priority |
|---|---|---|---|---|
| R-01 | Evaluate card sources | Compare public APIs, hosted databases, and local datasets by coverage, IDs, images, latency, limits, and cost; record decision | None | P0 |
| R-02 | Canonical card schema | Define stable `card_id`, game, name, set ID/name, number, variant/printing, language, image URL; publish sample fixtures | R-01; coordinate B-01 | P0 |
| R-03 | Card data adapter | Retrieve and normalize card metadata; handle rate limits and missing data | R-02 | P0 |
| R-04 | Search logic | Partial-name search, sensible ranking, and distinct variants; fuzzy matching where justified | R-03 | P0 |
| R-05 | Search endpoints | Document/test search and card detail APIs | R-04 | P0 |
| R-06 | Search UI | Search bar, results, art, metadata, loading/empty/error states | R-05 | P0 |
| R-07 | Basket selection | Add/remove cards, edit quantity, avoid accidental duplicates, preserve exact printing | R-06 | P0 |
| R-08 | Basket handoff | Serialize canonical basket accepted by Basil; integration fixture/test | R-02, R-07, B-01 | P0 |
| R-09 | Validation | Test ambiguous names, variants, failures, duplicate selection, latency | R-05, R-08 | P0 |

**Boundary:** Ricardo identifies the card; he does not find marketplace offers or process payment.

### Basil — Keenable research and pricing (B)

**Phase 1: Free market summary — must precede Phase 2.**

| ID | Task | Acceptance / output | Dependencies | Priority |
|---|---|---|---|---|
| B-01 | Input/output contracts | Accept canonical card ID, game, set, number, variant, language, quantity; return enriched basket with specific listing IDs/URLs | Coordinate R-02, J-02; can use mocks | P0 |
| B-02 | Keenable integration | Verify actual API docs, credentials, capabilities, rate limits; working authenticated test | None | P0 |
| B-03 | Card-specific queries | Search exact set/printing/number/language to avoid name collisions | B-01, B-02 | P0 |
| B-04 | Listing extraction | Capture vendor, listing ID/URL, unit price, currency, condition, quantity/stock, shipping if available, timestamp, source | B-03 | P0 |
| B-05 | Normalization/validation | Reject mismatched variants, duplicates, unavailable/noncomparable offers; normalize currencies with source/time; preserve raw evidence | B-04 | P0 |
| B-06 | Average price | Compute transparent arithmetic mean of valid comparable **asking prices**; disclose sample size, currency, conditions and missing data; never call it completed-sale market value without sold data | B-05 | P0 |
| B-07 | Best offer | Select lowest qualifying listing with traceable vendor URL; distinguish unit price from delivered total if shipping is unknown | B-05 | P0 |
| B-08 | Batch research | Process each basket item, report progress/partial failures, avoid one card failure breaking all | B-06, B-07 | P0 |
| B-09 | Research API | Return results for free summary and Jaime's basket; document contract | B-08, J-02 | P0 |
| B-10 | Testing | Fixtures for duplicates, wrong editions, stale offers, missing price, currency differences, empty search | B-09 | P0 |

**Phase 2: Evidence-rich individual card pages — optional, after MVP.**

| ID | Task | Acceptance / output | Dependencies | Priority |
|---|---|---|---|---|
| B-11 | Persist evidence | Store raw/source listings and retrieval timestamps with provenance | B-10 | P1 |
| B-12 | Card research detail API | Return all source evidence for one canonical card | B-11 | P1 |
| B-13 | Listing/source comparison UI | Vendor links, price, condition, timestamp and attribution | B-12 | P1 |
| B-14 | Historical data strategy | Verify legitimate historical source or build snapshots over time; label coverage and gaps | B-11 | P1 |
| B-15 | Price chart | Only display genuine dated observations; label asking vs sold prices and sources | B-14 | P1 |
| B-16 | Explain calculations | Show inclusion/exclusion rules, sample size, average and best-offer selection | B-12 | P1 |
| B-17 | Provenance testing | Every number links to underlying evidence; unavailable history has honest empty state | B-13, B-15, B-16 | P1 |

**Boundary:** Basil researches listings and returns an **augmented list**. He does not claim that a listing was purchased or that CREEM can order from the vendor.

### James / Jaime — CREEM checkout and orders (J)

**Phase 1: Checkout MVP with compliance gate.**

| ID | Task | Acceptance / output | Dependencies | Priority |
|---|---|---|---|---|
| J-01 | Payment/merchant feasibility gate | Verify CREEM policy and API support for physical goods, multi-vendor marketplace/merchant-of-record model, refunds, settlement; document allowed flow and fallback; no live physical-goods charge before approval | None | P0 blocker |
| J-02 | Enriched basket contract | Consume card, quantity, specific best listing ID/URL, vendor ID/name, unit price, currency, condition, availability, timestamp; publish fixtures | B-01, R-02; coordinate early | P0 |
| J-03 | Basket aggregation | Group by vendor; server-side subtotal, shipping, fees, tax where known, total; no invented shipping | J-02 | P0 |
| J-04 | Price/stock revalidation | Recheck where vendor capability exists; mark unverified/stale/changed and require acknowledgement | J-03, B-09 | P0 |
| J-05 | CREEM test checkout | Implement only eligible flow, with server-created checkout and verified return; otherwise use simulated checkout clearly marked and vendor links | J-01, J-03 | P0 |
| J-06 | Webhook/payment verification | Validate signatures, idempotency, durable payment state, failure handling | J-05 | P0 |
| J-07 | Order persistence | Store order, line items, vendor groups, payment state, fulfillment state separately | J-03, J-06 | P0 |
| J-08 | Confirmation UI | Cards, quantities, vendors, amounts, order ID, real vendor refs if present, honest status labels | J-07 | P0 |
| J-09 | Fulfillment status model | `payment_pending`, `paid`, `vendor_order_pending`, `vendor_order_confirmed`, `partially_failed`, `refunded` or justified equivalents; never infer fulfillment from payment | J-07 | P0 |
| J-10 | End-to-end tests | Payment success/failure, duplicate webhooks, changed prices, unavailable items, partial orders, simulated mode | J-08, J-09 | P0 |

**Phase 2: Real multi-vendor fulfillment — only if allowed by vendors and payment provider.**

| ID | Task | Acceptance / output | Dependencies | Priority |
|---|---|---|---|---|
| J-11 | Vendor ordering feasibility | Verify ordering APIs, terms, credentials, user authorization, returns/refunds and legal responsibilities | J-01, J-10 | P1 blocker |
| J-12 | Vendor adapters | Typed adapter interfaces for supported ordering/confirmation | J-11 | P1 |
| J-13 | Order orchestration | Submit individual vendor orders with retries/idempotency | J-12 | P1 |
| J-14 | Partial fulfillment | Handle vendor rejection, price changes, unavailable cards without false success | J-13 | P1 |
| J-15 | Refund/reconciliation | Reconcile vendor order totals and customer charges, refunds, disputes | J-14 | P1 |
| J-16 | Vendor order references | Save real vendor IDs, URLs and tracking when returned | J-13 | P1 |
| J-17 | Fulfillment monitoring | Refresh vendor states and reflect accurately on confirmation page | J-16 | P1 |

**Boundary:** CREEM is a payment provider, not a general-purpose ordering API. Vendor purchases require distinct authorized integrations. Never silently purchase from third-party stores, scrape private checkout flows, or claim success without vendor confirmation.

## 4. Shared contracts and sample payloads

These are **proposed** examples, not verified production IDs or live URLs. The coding agent must choose exact names, document schemas, and add contract tests before independent integration.

### Ricardo → Basil: canonical basket

```json
{
  "basket_id": "basket_demo_001",
  "items": [
    {
      "card_id": "pokemon-base1-4",
      "game": "pokemon",
      "name": "Charizard",
      "set_id": "base1",
      "set_name": "Base Set",
      "number": "4/102",
      "variant": "holo",
      "language": "en",
      "image_url": null,
      "quantity": 1
    }
  ]
}
```

### Basil → frontend and James: augmented basket

```json
{
  "basket_id": "basket_demo_001",
  "currency": "EUR",
  "items": [
    {
      "card_id": "pokemon-base1-4",
      "name": "Charizard",
      "set_name": "Base Set",
      "number": "4/102",
      "image_url": null,
      "quantity": 1,
      "research": {
        "status": "complete",
        "average_asking_price": 245.0,
        "comparable_listing_count": 12,
        "currency": "EUR",
        "researched_at": "2026-12-03T12:00:00Z"
      },
      "best_listing": {
        "listing_id": "demo_listing_123",
        "vendor_id": "vendor_a",
        "vendor_name": "Vendor A",
        "listing_url": "https://example.com/listing/123",
        "unit_price": 219.0,
        "currency": "EUR",
        "condition": "Near Mint",
        "shipping_price": null,
        "availability": "unverified",
        "observed_at": "2026-12-03T12:00:00Z"
      }
    }
  ]
}
```

**Contract rules:** Preserve card ID and quantity end-to-end. Use decimal-safe money types server-side. Do not mix currencies without a documented exchange-rate source and timestamp. Distinguish observed listing price from sold-market value. Keep seller/listing URL and source provenance. Shipping and availability may be unknown. Average is over comparable listings only. Frontend-provided prices are untrusted; checkout recomputes and revalidates.

### James → order confirmation

```json
{
  "order_id": "CS-DEMO-1042",
  "mode": "simulation",
  "payment_status": "not_charged",
  "fulfillment_status": "not_submitted",
  "currency": "EUR",
  "vendor_groups": [
    {
      "vendor_id": "vendor_a",
      "vendor_name": "Vendor A",
      "items": [
        {
          "card_id": "pokemon-base1-4",
          "quantity": 1,
          "unit_price": 219.0,
          "listing_url": "https://example.com/listing/123"
        }
      ],
      "vendor_order_id": null,
      "vendor_order_url": null
    }
  ],
  "subtotal": 219.0,
  "shipping_total": null,
  "total": null
}
```

Never present a final payable total when required shipping/tax amounts are unknown; display an estimate and unresolved charges instead.

## 5. Agent-managed `TASKS.md` — mandatory specification

The repository's coordinating coding agent must **inspect existing files first**, then create or reconcile `TASKS.md` with the following properties:

1. **One canonical table**, sortable/searchable by ID, with columns: `ID | Owner | Phase | Priority | Status | Depends On | Task | Deliverable / Acceptance | Files / Interfaces | Last Updated`.
2. Task IDs remain stable: `R-01...`, `B-01...`, `J-01...`. Break tasks into smaller IDs such as `R-04a` only when necessary and preserve parent linkage.
3. Allowed statuses: `TODO`, `IN_PROGRESS`, `BLOCKED`, `DONE`. Every blocked task must state the blocking reason; completed tasks must link to relevant code/tests/commits when available.
4. Include **explicit dependency edges**; avoid circular dependencies. Early contract tasks can use mocks while counterpart modules are unfinished.
5. Add a **Current Integration Gates** section: card schema agreed; Ricardo→Basil fixture passes; Basil→James fixture passes; live Keenable test works; CREEM physical-goods eligibility resolved; full MVP smoke test passes.
6. Add a **Decision Log** with unresolved architecture choices and feasibility checks, including card data source, API contracts, hosting, Keenable behavior, CREEM eligibility, vendor order support, and data provenance.
7. Add a **Handoff / Integration Notes** section for endpoint paths, schemas, env var names (never secret values), test commands, and relevant PRs.
8. Keep P0 MVP tasks above P1 enhancements. No P1 work while owner has available P0 tasks unless explicitly approved.
9. Mark already implemented tasks `DONE` **only after inspecting and verifying code/tests**. Do not blindly reset or overwrite an existing task board.
10. Use atomic edits and avoid concurrent writes: claim a task before coding, re-read `TASKS.md` before updating, and resolve conflicts instead of overwriting teammates' changes. Commit task board updates with feature changes when using Git.

### Standard agent operating procedure — "What should I do next?"

When a team member asks their coding agent this question, the agent must:

1. Identify owner (`Ricardo`, `Basil`, or `James/Jaime`) from explicit request or repo config. If not known, ask for owner **once**, rather than assuming.
2. Read `TASKS.md`, the latest repository state, and relevant interface docs. Treat status as provisional until code confirms it.
3. Select the highest-priority **TODO** task for that owner whose dependencies are **DONE** and whose integration gate is satisfied. If multiple tasks qualify, choose the one that unblocks teammates or completes the MVP path fastest; then use stable ID order.
4. If no eligible task exists, explain the exact blockers and, if useful, propose a small mock/contract task that can be done without violating ownership.
5. Mark the selected task `IN_PROGRESS`, recording owner and concise plan. Do not claim a task already in progress by someone else.
6. Implement **only that task** (plus essential prerequisite fixes), follow existing conventions, and add or update focused tests.
7. Run relevant checks. Mark `DONE` only if acceptance criteria are met and checks pass; otherwise leave `IN_PROGRESS` or `BLOCKED` with concrete evidence.
8. Update `TASKS.md`, decision log, and integration notes; preserve others' updates; report task ID, changed files, test results, and next unblocked task.
9. Do not invent sponsor API capabilities, successful transactions, vendor orders, source prices, historical data, or test results.

### Agent response format for task selection

```text
Selected task: <ID> — <short title>
Owner: <name>
Why now: <dependencies met / unblocks whom>
Scope: <exact work>
Acceptance: <specific observable tests>
Files/interfaces: <expected touchpoints>
Blockers: <none or explicit reason>
```

After implementation:

```text
Task: <ID> — <DONE | IN_PROGRESS | BLOCKED>
Implemented: <summary>
Files changed: <paths>
Validation: <commands and actual results>
Interface/handoff notes: <changes>
Next eligible task: <ID or blocker>
```

## 6. Cross-team sequencing

**Parallel day-one work:**

- Ricardo: evaluate card sources, define canonical schema, create sample basket fixtures.
- Basil: verify Keenable access and build extraction proof of concept with mock card fixtures; coordinate input/output contract.
- James/Jaime: investigate CREEM eligibility and marketplace/physical-goods constraints; design checkout and order schemas with mocked enriched basket.

**First integration milestone:** Ricardo search → selectable basket → Basil research endpoint → free summary with sourced best-offer links.

**Second integration milestone:** Basil augmented basket → Jaime vendor grouping and server-side quote → CREEM-approved test checkout or explicitly simulated flow → accurate confirmation page.

**Optional follow-up:** Basil detailed evidence pages and true history where available; Jaime real vendor order adapters only after legality, APIs, and operational responsibilities are established.

## 7. Engineering and product quality constraints

- Prefer existing repository stack; do not introduce AWS, distributed workers, GPUs, or separate marketing sites without concrete need.
- Credentials and webhook secrets are server-side environment variables; never commit them or expose to frontend.
- Use typed request/response validation and automated contract tests across module boundaries.
- Preserve source URLs and timestamps for every observed price; card art should come from a licensed/authorized data source.
- Rate-limit and cache third-party queries responsibly; follow API terms and marketplace policies.
- Provide clear loading, partial-result, no-data, and stale-data UI states.
- Do not use an LLM to invent prices, compute payment totals, or assert authenticity.
- Handle duplicate requests, webhook retries, price changes, refunds, and partial vendor fulfillment safely.
- Test mocks must be labeled as mocks; never claim an external purchase occurred based on simulation.
- MVP first; no speculative features before the search→research→checkout flow works.

## 8. Exact instruction to the coordinating coding agent

**Execute the following now:**

1. Inspect the repository, its current task documents, source code, tests, and package/deployment configuration.
2. Compare actual implementation against this brief and identify completed, partial, missing, and blocked capabilities.
3. Create or update root `TASKS.md` using the mandated canonical table, dependencies, owner assignment, statuses, integration gates, decision log, and handoff notes.
4. Expand any broad task into small, independently executable steps where needed; retain the owner and stable parent task ID. Ensure each step has objective acceptance criteria and an estimated effort (`S`, `M`, or `L`).
5. Add `AGENTS.md` (or update existing instructions) explaining the "What should I do next?" protocol and requiring all coding agents to consult and maintain `TASKS.md`.
6. Add shared API fixtures/schema documentation for Ricardo→Basil and Basil→James; mocks are acceptable until live integrations exist.
7. Do not begin implementing an arbitrary feature before the task board and contracts are synchronized. Do not delete existing work.
8. Report created/updated files, initial integration blockers, and the next eligible task for **each** developer.

**Success condition:** Any of the three team members can open the same repository and tell their coding agent, "What should I do next? I am Ricardo/Basil/James," and receive a correct, unblocked, owner-specific task; after execution, the shared task board records verifiable progress.
