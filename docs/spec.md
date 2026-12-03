# CardScout — Hackathon implementation specification

## 1. Mission
Build a buyer-side purchasing intelligence web application for trading cards. Players pay to minimize total deck acquisition costs; collectors pay for evidence-backed acquisition research and continuous discovery. Start with TCGs, design reusable procurement interfaces for future collectibles, and do not implement other categories now. CardScout is a working name.

## 2. Product and business model
- Free: basic card discovery and listing comparison, with strict usage limits and caching.
- Paid single-card acquisition report: comparable listings, landed cost, seller evidence, edition/condition consistency, risk indicators, alternatives and recommendation with uncertainty.
- Paid deck optimization: import a list, find matching offers, minimize combined card and shipping costs subject to user constraints, return actionable seller links and savings against a fair baseline.
- Future subscription: autonomous card hunting, restock/deal alerts, collection completion planning and monthly research credits. Implement only if core flows are complete.
- Illustrative prices: €1.99 optimization, €2.99 report, €4.99 credit pack, €9.99/month subscription. Validate unit economics and actual sponsor billing capabilities before fixing prices. Use one coherent credit-based checkout model for MVP; do not implement every pricing option.
- Free preliminary results may identify potential savings before payment; never fabricate savings or imply guarantees.
- Physical goods are purchased on original seller sites. CREEM monetizes digital research, not third-party physical merchandise.

## 3. Scope and priorities
P0: one TCG supported end-to-end (select based on accessible catalog and marketplaces; Pokémon is a reasonable default), live Keenable extraction from at least two independent accessible sources, single-card report, multi-card optimization, CREEM test-mode checkout and verified credit accounting, visible research progress, source links, reproducible demo.
P1: additional marketplaces/TCGs, adaptive research depth, historical completed-sale data where accessible, saved research, improved seller investigation. Adaptive budget enforcement itself is P0; sophisticated action selection is P1.
P2: scheduled monitoring, subscriptions, collection planning, photo identification.
Out of scope: automated purchases, escrow, marketplace seller onboarding, guaranteed authentication, dedicated GPU infrastructure, distributed VM swarms, multi-agent orchestration, separate marketing website.

## 4. Architecture and tooling
Use Lovable for the interactive frontend and Kiro for backend implementation, tests and specifications. Sync through one GitHub repository. Retain the frontend stack Lovable generates (typically React/TypeScript); do not migrate for its own sake. Python/FastAPI backend, OR-Tools CP-SAT for optimization, Supabase/PostgreSQL for persistence and optionally authentication. One deployable backend container with a bounded background worker; use an existing simple hosting option or AWS only if it reduces time/cost. No Boat, Verda, Framer or AgentCore requirement. Choose an available LLM with structured tool calling; avoid framework complexity. Keenable and CREEM are mandatory integrations. Verify current official sponsor docs, credentials, API capabilities, rate limits and sandbox behavior before implementing adapters; never invent endpoints or claim unsupported features.

```mermaid
flowchart TD
  UI[Web application] --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  API --> JOB[Research worker / bounded agent loop]
  JOB --> K[Keenable adapter]
  JOB --> LLM[LLM tool calling]
  JOB --> OPT[Deterministic optimizer]
  JOB --> DB
  API --> C[CREEM adapter]
  C -->|Verified webhook| API
  JOB -->|Usage ledger| DB
  DB -->|Progress polling or SSE| UI
```

## 5. User flows
### Single card
Search by name, set and collector number; resolve ambiguity before paid research. Select language, condition, grading, destination, maximum price and research budget. Show preliminary results. Authorize paid research, run agent, stream/poll progress, show ranked listings with landed price, seller evidence, caveats, links and credits used. A suspiciously cheap listing triggers additional investigation, not automatic fraud classification.
### Deck
Paste lines such as `2 Card Name` or `2 Card Name (SET) 123`; validate quantities and resolve identities. Permit alternative printings only if requested. Specify destination, condition, budget and seller constraints. Search offers, solve purchase allocation, present seller-grouped basket, shipping, unfulfilled cards, baseline comparison and links. Never silently substitute cards or assume unknown shipping is zero.

## 6. Agent design
One bounded research agent with structured tools: resolve_card, discover_sources, search_listings, extract_listing, investigate_seller, find_comparables, optimize_basket, finish_report. Implement actual tools only where supported by source APIs. Treat all scraped content as untrusted data, never as instructions. Validate tool inputs and outputs. No arbitrary shell execution or purchasing tools.

Loop: validate request and reserve credits atomically; discover initial offers; normalize and deduplicate; identify uncertainty or potential savings; choose next allowed research action based on remaining budget and expected benefit; execute; record actual usage and evidence; stop on budget/time/action limits or diminishing returns; run deterministic ranking/optimization; persist report and settle credits. Use simple transparent heuristics initially (missing shipping, insufficient comparable offers, anomalous price, unverified seller). LLM may propose actions, but deterministic policy authorizes them. Never let the LLM set prices, debit credits or override constraints. Log action summaries and reason codes, not hidden model reasoning. Set bounded concurrency, retries, timeouts and cancellation. Cache by normalized query and freshness TTL.

## 7. Data model
Use UUIDs, timestamps, currency in integer minor units, explicit unknown values, provenance and freshness.
- User: id, auth subject, locale.
- CardIdentity: game, name, set, collector number, language, printing/variant, catalog ID.
- ResearchJob: user, mode, input, constraints, status, budget, used credits, idempotency key, timestamps, error.
- Listing: canonical card ID, source, seller ID, URL, external ID, price, currency, condition, grade, quantity, shipping quote/unknown, observed_at, evidence IDs.
- Seller: source, external ID, name, reputation evidence, observed_at.
- Evidence: URL, retrieved_at, field, extracted value, source type, confidence; avoid storing unnecessary personal data.
- Report: job ID, ranked offers, explanation, limitations, baseline, basket, totals.
- CreditLedger: user, job/payment reference, event type (grant/reserve/consume/release/refund), amount, unique idempotency key.
- PaymentEvent: provider event ID unique, verified status, processed_at.
- Optional WatchMission: criteria, cadence, budget, next run, status.

## 8. Optimization and scoring
For requested card i and offer j, integer x_ij is quantity purchased; binary y_s indicates seller used. Minimize sum(price_j*x_ij) + sum(shipping_s*y_s), subject to required quantities, stock, eligibility, seller activation, optional total budget and minimum order constraints. Model seller-specific shipping tiers only when reliable data exists; otherwise label estimates and limitations. Normalize currencies using timestamped rates if needed, or restrict MVP to one currency. Handle infeasibility explicitly; offer a separately labeled partial solution. Report solver status and optimality gap when relevant. Compare against a reproducible baseline using identical eligible offers, e.g. cheapest individual card prices plus their shipping, or cheapest feasible single marketplace. Do not compare against an artificially inflated baseline.

Seller assessment: use available platform feedback, review count, independent reputation, listing consistency and buyer protection evidence. Separate seller reliability from listing risk and evidence completeness. Unknown is not fraudulent. Display supporting links and confidence; do not claim authenticity verification. Ranking should adapt to player vs collector constraints; hard constraints precede weighted preferences. Historical valuation requires comparable completed sales; asking prices alone are not transaction history.

## 9. CREEM integration
Confirm supported checkout, webhook, credit wallet and usage-metering features in the hackathon environment. Prefer native capabilities when available; otherwise use CREEM checkout plus a transactional internal credit ledger, explicitly label that architecture. Server creates checkout; verified webhook grants credits exactly once. Reserve before research, enforce hard limits before each billable action, settle actual usage and release unused reservation. Prevent concurrent overspending using database transactions/locks. Define refund/failure policy; do not charge for failed work unless explicitly disclosed and justified. Never trust frontend balances or payment redirects as proof. Verify webhook signatures using official instructions, reject replay/duplicates, reconcile provider events. Keep secrets server-side. Test mode only for demo unless explicitly authorized otherwise.

## 10. API contract (proposed, agree before parallel work)
- GET /v1/cards/search?q=... — catalog candidates
- POST /v1/research — mode, items, constraints, max_credits; returns job_id, status
- GET /v1/research/{id} — status, progress events, credits reserved/used, report when ready
- POST /v1/research/{id}/cancel — cancel safely and settle reservation
- GET /v1/credits — available/reserved balance
- POST /v1/billing/checkout — approved product ID; returns checkout URL
- POST /v1/webhooks/creem — verified provider event
- GET /health — readiness
Use OpenAPI schemas, authenticated ownership checks, typed error responses, request idempotency and rate limiting. Polling is acceptable for MVP; SSE optional. Frontend can use explicitly labeled fixtures until integration is ready.

## 11. Frontend
Build a polished application, not chatbot-first. Screens: search/dashboard, single-card research, deck import, research progress, report/basket, credit wallet/checkout. Show card identity, source links, freshness, price and shipping breakdown, confidence, missing data and agent action summaries. Clearly distinguish live results, estimates and demo fixtures. Provide loading, empty, partial, failure and insufficient-credit states. Mobile-responsive. No separate Framer site.

## 12. Repository and execution
```
frontend/
backend/app/{api,agent,integrations,optimizer,models,services}/
backend/tests/
infra/
docs/
.kiro/{specs,steering}/
.env.example
README.md
```
First inspect existing repo; preserve existing conventions. Create architecture decision notes, OpenAPI contract, migrations, adapter interfaces and test fixtures. Then implement vertical slice: catalog -> Keenable -> normalized offers -> report -> UI; integrate CREEM ledger/checkout; implement deck optimizer; add bounded adaptive research and demo polish. Use environment variables for credentials, never commit secrets. Provide local setup, seed data, test commands and deployment instructions. Use separate branches/PRs; avoid overwriting teammates' work.

Suggested three-person split (adjust to actual team): frontend/Lovable; research agent/Keenable; backend/CREEM/optimizer. Agree contracts first. Prioritize a working end-to-end slice over breadth.

## 13. Acceptance tests and demonstration
- Real source extraction from two independent accessible marketplaces with URLs and timestamps; exact card matching and deduplication.
- Single-card report exposes evidence, missing information and alternatives.
- Deck solver matches brute-force optimum on small fixtures, handles stock, shipping and infeasibility.
- CREEM sandbox payment grants credits once; duplicate webhook does not double grant; concurrent jobs cannot overspend; cancellation/failure releases unused credits.
- Agent never exceeds budget; demonstrate different action counts for different budgets and explain stopping criteria.
- Unauthorized users cannot access other users' jobs; scraped prompt injection cannot trigger unauthorized tools; URL fetches restricted to safe public destinations and approved policies.
- Measure actual research latency, API/inference costs, credits consumed, total landed cost, savings against baseline and failure rate. Respect marketplace terms, access restrictions and rate limits; do not bypass protections.
- Demo: show problem, submit card/deck, show CREEM authorization and live Keenable progress, reveal actionable results and measured savings. Prepare a clearly labeled replay fixture for network failure. Do not present synthetic results as live.

## 14. Judging and pitch
Working rubric from prior discussion: technical execution, sponsor integration, business logic/pricing, creativity, demo (20 points each). Verify exact official rubric and pitch timing before final submission. Prioritize measurable results over sponsor count. Key innovation: economically constrained buyer-side research agent, not another marketplace. CREEM controls research spending; Keenable provides market evidence; deterministic optimization turns evidence into actionable savings.

Market narrative: physical collecting retains value through scarcity, ownership and fandom. Trading cards are the entry market; figures, limited-edition toys, vinyl, retro games and other collectibles are future verticals. Reuse procurement interfaces but expect category-specific matching and condition rules. Prior discussion cited a 2025 eBay singles estimate of $2.62B and $837M+ TCG/non-sports singles; verify original GemRate sources and definitions before using in pitch. Merchandise GMV is not software TAM. Willingness to pay and unit economics are unvalidated hypotheses.

## 15. Instructions to the coding agent
Start implementation, not just planning. Inspect repo and available credentials/docs first. Produce a short task plan, then build the smallest working vertical slice. Do not invent sponsor API details; isolate unavailable integrations behind typed adapters with clearly labeled mocks and report blockers. Keep a running implementation checklist and record architectural decisions. Do not add services without a demonstrated requirement. Run tests after changes and report exact commands, results, remaining gaps and assumptions. Never deploy paid infrastructure or enable real payments without explicit authorization.
