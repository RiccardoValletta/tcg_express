# Project decisions and judging evidence

> Team rule (`CLAUDE.md`): update this file in the same change as any relevant integration, judging-relevant decision, or deploy that changes the judge demo. Label simulated/unverified behavior. Never put credentials here. CREEM row: Jaime · Keenable row: Bassel · everything else: Riccardo.

**Project** — TCG Express (formerly CardScout)  
**Pitch in one sentence** — For trading-card players and collectors, CardScout is a buyer-side research agent with a credit wallet: it gathers live listing evidence across marketplaces and turns it into a verified card report or the cheapest seller-grouped deck basket, so buyers stop overpaying on prices and shipping.  
**Demo target** — Jaime's flow page: `python run.py --creem` (with `PAY_PER_REPORT=true`) → http://localhost:8000/ (redirects to `/app/flow.html`). Offline replay: `python run.py --mock`. Deployed URL: _not deployed_.  
**Demo revision** — `main` @ 2026-12-03 10:28. Test suite: 52 passed (offline fixture mode). Live end-to-end run: not yet verified.

## CREEM + Keenable integration (20 points)

| Tool | What it does in the app | Where to find it | Benefit to the user | How to prove it |
| --- | --- | --- | --- | --- |
| Keenable | For a confirmed card, the agent runs Keenable search on two source families (eBay; independent shops), then Keenable fetch on chosen listing pages; Claude extracts price/shipping/condition/seller, checked in code; results become ranked offers or a basket. Also used for seller investigation and price-guide comparables. | Card research / deck screens → `POST /v1/research`, progress via `GET /v1/research/{id}` → `backend/app/integrations/keenable.py`, `backend/app/agent/tools.py` | Live, cited market evidence (URLs, freshness) instead of one marketplace's view; finds cheaper listings and the real landed cost. | **Verified live (keyless) 2026-12-03 ~10:00:** search `"Charizard ex" 199/165 151 site:ebay.com` returned eBay item pages; fetch of an eBay item (stored copy) returned price, shipping and seller feedback (`python3 scripts/sponsor_check.py keenable` ✓). Live fetch of eBay/Cardmarket is blocked (`target_blocked`), so the app uses stored copies and labels their age. **Full live agent run 2026-12-03 11:40 (organizer Keenable key + Claude):** `sv3pt5-199`, budget 12 → 10 actions, 10 credits used, 2 released, stop `diminishing_returns`, `data_label: live`, 0 mocked steps; 2 Keenable searches (eBay, shops), 6 fetch+extract, 2 seller investigations; ~49 s. Only 1 offer ranked at first; **after the 12:24 yield fix: 4 ranked offers (eBay ×2 + 2 US shops), 12/12 credits, 0 mocked**. Live demo deck (budget 40, $4.99 labeled shipping estimate): complete optimal basket, 22 live steps, 0 mocked, Japanese printings rejected. Repro: `POST /v1/research {mode:"card", items:[{catalog_id:"sv3pt5-199",quantity:1}], max_credits:12}` with `USE_MOCKS=false`. |
| CREEM | **Tokens (D-14)**: new users get signup tokens; every research job (card or deck) spends tokens per action (Keenable search/fetch + extraction), reserved up front, unused tokens released, failed work free. Out of tokens → research is refused. Two CREEM products refill it: a **token pack** (one-time, 50 tokens for €4.99) and the **CardScout subscription** ($4.99/month), which gives 60 tokens per rolling 5-hour window, like LLM usage limits, spent before purchased tokens. CREEM sells only this digital research service: it prohibits physical goods and marketplaces, so the cards are bought at each seller from the report's links. | `GET /v1/credits` (`plan`, `window`, `spendable`) → `POST /v1/billing/checkout {pack}` / `POST /v1/billing/subscribe` → `POST /v1/webhooks/creem` → `POST /v1/research` (402 when out of tokens) → `backend/app/services/credits.py` (`reserve_with_window`, `window_status`, ledger), `backend/app/services/billing.py` (plans, `window_config`), `backend/app/integrations/creem.py`, `backend/app/api/routes.py` | Try it free; pay only for more research. Occasional buyers top up with a pack, frequent buyers subscribe and get a steady allowance that refreshes every 5 hours. | **Verified live (test mode) 11:00:** token pack paid → signed webhook → 0 → 50 tokens once. **14:05:** CardScout subscription paid in the browser (card 4111…) → signed `checkout.completed` → `subscribed`, `plan: pro`, window 60. Four deck jobs (labeled replay research data) used 18 tokens each: the window went 60 → 42 → 24 → 6 → 0 before the 20 purchased tokens were touched (→ 8), then the next job was refused with 402. Window rules covered by `backend/tests/test_tokens.py` (10 tests). Demo step: `python3 run.py --mock --creem` (replay data, real payments) with `SIGNUP_BONUS_CREDITS=20`: run research until tokens run out → subscribe with 4111 1111 1111 1111 → the window appears and research continues. |

**One end-to-end demo showing both tools** — Buy 50 credits (CREEM test checkout → webhook → balance updates) → search "Charizard ex 199/165", pick 151 #199, budget 12 credits → watch Keenable search/fetch steps with reason codes and per-step credits → ranked offers with landed cost, seller evidence and source links; 12 reserved, unused credits released. _Status: works on labeled fixtures by design; the live end-to-end run is not yet verified._

## Evidence for the remaining criteria

| Criterion | Claim to make to judges | Evidence and where to find it |
| --- | --- | --- |
| Technical execution (20) | Bounded agent: a deterministic policy authorizes every action (the LLM only extracts structured facts and has no tools), and CP-SAT finds the provably optimal basket. Trade-off: heuristic policy over LLM planning, for auditability and prompt-injection safety. | `backend/tests/test_optimizer.py` (CP-SAT = brute force on 25 random instances), `test_credits.py` (concurrent reservations can't overspend), `test_units.py` (injection containment). Command: `cd backend && pytest -q` → **52 passed** (10:28 Helsinki, Python 3.12, ortools 9.15, fastapi 0.165). |
| Business logic (20) | Players pay per optimization and collectors per report; credits meter actual research cost (Keenable call + LLM extraction) with a reserve → settle model and no charge for failed work. | Pricing hypotheses: `docs/decisions.md` ADR-006 (50 credits = €4.99; report ≈ 8–12 credits, 10-card deck ≈ 30–40). Per-run cost metrics in `report.metrics`. _Assumption to validate with measured costs._ |
| Creativity (20) | An economically constrained research agent: the budget decides how much research happens, every step is priced and explained, and savings are measured against a fair baseline over the same offers. | Show the same card at budget 3 vs 12: different action counts and stop reasons (`test_budget_changes_action_count`). Deck basket vs the "cheapest listed price per card" baseline. |
| Demo (20) | Card report and deck basket end to end, with a labeled replay fallback. | Local command above; inputs in `docs/project_brief.md` (demo path A/B). Fallback: `USE_MOCKS=true` (fixture badge shown). Recording: _TBD_. |

## Decision and deployment log

Append an entry after a relevant integration, change to a judging claim, or deployment that changes what judges can see. Refresh the summaries above when the evidence or demo target changes.

### 2026-12-03 10:14 Helsinki — Project scaffold, sponsor verification and backend v0

- **Decision and reason** — Pokémon as the first TCG with pokemontcg.io as the catalog; listing sources are eBay via Keenable stored copies plus independent shops via Keenable search/fetch (live fetch of eBay/Cardmarket is blocked, and TCGplayer listings are client-rendered). Credits: CREEM checkout plus a signed webhook into an internal transactional ledger, because CREEM's native Customer Credits have no reserve/hold step (ADR-004). One currency per solve (USD default).
- **Judging criteria** — Sponsor integration (both tools in the core flow), technical execution (bounded agent, CP-SAT, exactly-once ledger), business logic (metered credits).
- **Where it lives** — `backend/app/{agent,integrations,optimizer,services,api}/`; decisions in `docs/decisions.md`; contract in `docs/contracts.md`; commit `2f2307f`.
- **Deployment** — Local only.
- **Verification** — Keenable keyless search + fetch ✓ (`scripts/sponsor_check.py keenable`). pokemontcg.io ⚠ intermittent 500/502 (2 of 3 calls failed; retries added, TCGdex fallback planned). CREEM: docs only, **not called live**. Python files compile, and the stdlib-only modules (deck parser, card matcher, URL safety, money parsing) pass a smoke test. Full test suite **not run yet**.
- **Pitch evidence** — "Every research step has a reason code and a price, and the agent stops when the budget or the expected benefit runs out."

### 2026-12-03 10:15 Helsinki — Sponsor accounts handed to owners

- **Decision and reason** — The organizers provide Keenable and CREEM credits/accounts. Setup is owned by Bassel (Keenable) and Jaime (CREEM); the keyless Keenable and CREEM sandbox paths stay as fallbacks.
- **Judging criteria** — Sponsor integration.
- **Where it lives** — `docs/team/bassel.md`, `docs/team/jaime.md`, `docs/sponsors.md`.
- **Deployment** — n/a.
- **Verification** — Pending: each owner runs `python3 scripts/sponsor_check.py <sponsor>` with the organizer keys and refreshes their row above.
- **Pitch evidence** — n/a.

### 2026-12-03 10:21 Helsinki — First objectives narrowed for the judge demo

- **Decision and reason** — Focus on one end-to-end flow: one small Pokémon deck, destination US (USD); Keenable offers from two sources (eBay + one shop), normalized with source links and labeled shipping assumptions; **one CREEM test checkout selling a single paid optimization that unlocks that report once**; one deterministic basket compared against the baseline; a labeled replay of captured offers as fallback. **Deferred:** credit wallet/packs, usage metering, subscriptions (the ledger code stays, but it isn't the demo path).
- **Judging criteria** — Demo (one reliable flow), sponsor integration (both tools in that flow), business logic (pay per optimization), technical execution (solver checked against brute force).
- **Where it lives** — `docs/project_brief.md` → First objectives; owners' briefs in `docs/team/`.
- **Deployment** — n/a.
- **Verification** — Planning decision; nothing new verified yet. The CREEM row above will change to "pay per optimization" once Jaime implements it.
- **Pitch evidence** — "Pay €1.99 once, get the cheapest verified basket, with the saving shown against a fair baseline."

### 2026-12-03 10:28 Helsinki — Test suite green

- **Decision and reason** — Ran the full backend suite after installing dependencies, to confirm the first draft before the owners take over.
- **Judging criteria** — Technical execution (CP-SAT matches brute force, ledger concurrency, webhook exactly-once, ownership checks, injection containment).
- **Where it lives** — `backend/tests/`; command `cd backend && pytest -q`.
- **Deployment** — Local (WSL, Python 3.12).
- **Verification** — 52 passed. All tests run in fixture mode (`USE_MOCKS=true`) with **simulated** CREEM webhooks; no live Keenable/CREEM/Claude calls are made by the suite. Not covered: the LLM extraction call (`integrations/llm.py`) against the installed anthropic SDK 2.16.
- **Pitch evidence** — "The optimizer is checked against brute force on 25 random cases, and concurrent jobs can't overspend credits."

### 2026-12-03 10:43 Helsinki — Official judging rules confirmed

- **Decision and reason** — Rubric, submission requirements and pitch timing are confirmed from the event page, so they're no longer open questions. Both tools must be central (main-track requirement).
- **Judging criteria** — All five; Demo: submission needs a public repo + 2-min YouTube video by 18:00, and Round 1 is 1:30 pitch/demo + 1:30 Q&A.
- **Where it lives** — `docs/project_brief.md` → Challenge; `docs/pitch.md`; `CLAUDE.md` → Judging.
- **Deployment** — n/a.
- **Verification** — Read from the organizers' event page.
- **Pitch evidence** — n/a.

### 2026-12-03 10:58 Helsinki — Lovable dropped; local web app for the deck flow

- **Decision and reason** — The Lovable event code was rejected at checkout (likely a currency mismatch), so the deck flow is a plain HTML/CSS/JS app served by the backend at `/app/`: same origin, no build step, no tunnel. CREEM's return URL now redirects back into the app, which polls credits until the verified webhook lands.
- **Judging criteria** — Demo (runs from one command), CREEM + Keenable integration (pay step + live research timeline visible to judges).
- **Where it lives** — `frontend/index.html`, `frontend/app.js`, `frontend/styles.css`; mount in `backend/app/main.py`; `/v1/billing/return` in `backend/app/api/routes.py`.
- **Deployment** — Local only.
- **Verification** — Ran the exact UI call sequence through the API in replay mode (`USE_MOCKS=true`). Deck parse picked Charizard ex #6 over #199 by collector number; the **simulated** payment granted 50 credits once; research succeeded with 25 events; basket optimal at $20.89 vs a $27.79 baseline (saving $6.90, **synthetic fixture prices**). 52 tests still pass. Browser check by Riccardo at 11:01: full replay flow works in the browser. Not verified: against a real CREEM checkout or live Keenable data.
- **Pitch evidence** — The basket screen: seller-grouped totals, "You save", links to each listing, and a "Replay data" banner whenever data isn't live.

### 2026-12-03 11:01 Helsinki — "Show last result" for demo safety

- **Decision and reason** — If the live lookup fails on stage, the presenter can reopen the latest finished basket instead of debugging. It keeps its own data label, so replayed data still shows the "Replay data" banner.
- **Judging criteria** — Demo (it runs even if a live call fails), without overstating results.
- **Where it lives** — Deck screen → "Show last result" → `GET /v1/research-latest` (`backend/app/api/routes.py`), `frontend/app.js`.
- **Deployment** — Local.
- **Verification** — `pytest -q`: 53 passed, including `test_latest_research_is_owner_scoped` (another user gets 404).
- **Pitch evidence** — n/a (a fallback, not a feature to pitch).

### 2026-12-03 11:00 Helsinki — First live CREEM test payment

- **Decision and reason** — Set up CREEM test mode (test key, product, webhook secret from `creem listen`) and ran one real checkout to prove the signed-webhook grant path with real CREEM traffic.
- **Judging criteria** — CREEM + Keenable integration (CREEM called live, payment verified server-side), technical execution (signature check, exactly-once grant).
- **Where it lives** — `backend/app/integrations/creem.py`, `backend/app/api/routes.py` (`billing_checkout`, `creem_webhook`, `process_creem_event`), `backend/app/services/credits.py`.
- **Deployment** — Local; webhook forwarded by the CREEM CLI (no public URL).
- **Verification** — One real test-mode checkout paid with 4111…; one `payment_events` row (`checkout.completed`, verified, granted); checkout session `completed`; balance 50. Live duplicate replay not yet run. The product is still the 50-credit pack, not the per-optimization unlock.
- **Pitch evidence** — "Credits only appear after CREEM's signed webhook is verified on our server; the redirect alone grants nothing."

### 2026-12-03 11:08 Helsinki — CREEM test-mode API verified from the demo machine

- **Decision and reason** — Configured the demo machine with Jaime's CREEM test-mode credentials (in the local `.env`, not in git or this log), to run the real checkout from the local app.
- **Judging criteria** — CREEM + Keenable integration (real CREEM calls instead of the simulated checkout).
- **Where it lives** — `scripts/sponsor_check.py creem`; checkout via `POST /v1/billing/checkout` → `backend/app/integrations/creem.py`.
- **Deployment** — Local (Riccardo's machine), CREEM test mode.
- **Verification** — `python3 scripts/sponsor_check.py creem`: list products ✓ (200, 1 product), create checkout ✓ (200, checkout URL returned), webhook secret present. **Not yet verified:** a completed test payment and its webhook reaching the local backend.
- **Pitch evidence** — n/a yet.

### 2026-12-03 11:15 Helsinki — First live deck probe (Keenable + Claude) and optimizer hardening

- **Decision and reason** — Ran the demo deck (4 Charmander / 3 Charmeleon / 2 Charizard ex, US/USD) live to see what judges would get. Keenable (keyless) search worked on both source families (6 searches, 11–15 candidates each). Every Claude extraction failed with a 400 (schema bug in `llm.py`, Bassel notified). With that one-line schema fix applied **in memory only**, the run produced 9 live offers (6 shops + eBay), 15 live / 0 mocked steps, ~18k LLM tokens, 73 s. Most shops don't state shipping, so with `shipping_unknown: exclude` the basket was partial with no savings; with a **labeled** $4.99/order estimate the same captured offers give a full basket **$20.52 vs $22.51 baseline (saving $1.99)**. Optimizer changed so sold-out offers are listed as `out_of_stock` and an empty basket is `infeasible`, never "optimal, total $0".
- **Judging criteria** — Business logic (honest totals: unknown shipping is excluded or an explicit labeled estimate, never 0), technical execution (solver edge cases tested), CREEM + Keenable integration (Keenable live in the deck flow).
- **Where it lives** — `backend/app/optimizer/basket.py` (`prepare`, `solve`), `backend/tests/test_optimizer.py` (3 new tests); probe used `POST /v1/research` mode `deck`.
- **Deployment** — Local only.
- **Verification** — `pytest -q` 56 passed. Live probe numbers above are from one run with the in-memory schema patch; **not reproducible from `main` until Bassel's `llm.py` fix lands**. Known data issue: one eBay offer is a Japanese printing wrongly matched to the English card (Bassel notified). Savings figure is from the estimate, labeled as such.
- **Pitch evidence** — "Shops rarely publish shipping: we never treat that as free. We either exclude the offer or use a labeled estimate, and the basket shows which."

### 2026-12-03 11:17 Helsinki — "Suggest a beginner deck" button

- **Decision and reason** — New players often don't know what to buy. One click fills in the core Pokémon line (14 cards) of the Charizard ex / Pidgeot ex deck, ranked the #1 beginner deck by CBR (Nov 2026) and listed as a budget deck under $40, then checks the cards. Only the Pokémon core is included, so one research run (≤40 credits) can price it; Trainers and Energy are left out, and the UI says so.
- **Judging criteria** — Business logic (a concrete beginner/player use case), creativity, demo (one-click start).
- **Where it lives** — Deck screen → "✨ Suggest a beginner deck" → `frontend/app.js` (`BEGINNER_DECK`, with source link); replay offers for the new cards in `backend/fixtures/demo_fixtures.json` (**synthetic**, labeled in `_meta`).
- **Deployment** — Local.
- **Verification** — Deck choice researched via Keenable search (CBR ranking, deck guides). All printings checked in pokemontcg.io (sv3-125, sv3-164, sv3pt5-4/16/17; sv3pt5-5 checked earlier). Replay run: six cards resolved exactly, 36/40 credits, optimal basket $23.64 vs $38.53 baseline (synthetic prices). `pytest -q` green. Not verified with live offers yet.
- **Pitch evidence** — "New to the game? One click gives you the most recommended beginner deck, and the cheapest way to buy it."

### 2026-12-03 11:19 Helsinki — Pay per optimization: contract accepted; shipping estimate in the UI

- **Decision and reason** — (1) The contract for objective 2 is accepted: research is free and bounded, the user sees a locked preview with the real computed totals and saving, and pays €1.99 (CREEM test mode) to unlock that one basket. The unlock happens once and only after the verified webhook. This matches the spec's "free preliminary results may identify potential savings before payment", without revealing the seller links before payment. (2) The deck UI now asks for unknown shipping to be priced at a **labeled $4.99 estimate** instead of excluding the offer, so more real offers count. Every line using it shows "shipping estimated".
- **Judging criteria** — Business logic (pay for the result you saw a preview of), CREEM integration (payment unlocks one specific report), demo.
- **Where it lives** — `docs/contracts.md` → "Pay-per-optimization unlock"; `frontend/app.js` (deck request constraints).
- **Deployment** — Local.
- **Verification** — Contract only; the backend (Jaime) and the UI (Riccardo) are not built yet. The shipping-estimate change is a constraint value already covered by `test_unknown_shipping_never_zero`.
- **Pitch evidence** — "You see what you'd save before you pay; €1.99 unlocks the exact basket."

### 2026-12-03 11:33 Helsinki — Fix: live listing extraction rejected by the Claude API

- **Decision and reason** — The structured-output schema for `condition` combined a `["string","null"]` type with an enum that contained `null`. The API rejected it with a 400 error, so every live `extract_listing` failed and the runner fell back to fixtures. The fix declares it as `anyOf: [string enum, null]` (reported by Jaime from a live deck probe).
- **Judging criteria** — Sponsor integration (Keenable-fetched pages become live offers instead of fixtures), technical execution.
- **Where it lives** — `backend/app/integrations/llm.py` (`SCHEMA`).
- **Deployment** — Local.
- **Verification** — `pytest -q` green (56 passed, fixture mode). **Not yet verified against the live API from Bassel's machine** (no Anthropic key set there yet). Jaime's in-memory test of the same patch gave a deck run with 9 live offers and 0 mocked.
- **Pitch evidence** — n/a.

### 2026-12-03 11:40 Helsinki — First fully live research run (Keenable key + Claude extraction)

- **Decision and reason** — Verified Bassel's part with the organizer Keenable key and an Anthropic key, after the `condition` schema fix (11:33).
- **Judging criteria** — Sponsor integration (Keenable search + fetch drive every step), technical execution (bounded agent stops on its own, credits released).
- **Where it lives** — `backend/app/agent/{runner,policy,tools}.py`, `backend/app/integrations/{keenable,llm}.py`.
- **Deployment** — Local (Windows, temp SQLite DB, in-process API).
- **Verification** — `scripts/sponsor_check.py keenable` ✓ (keyed search 0.8 s, fetch 3.3 s) and `anthropic` ✓. Two direct extractions on eBay pages were accepted by the API and passed `validate_extraction`. Live job on `sv3pt5-199`, budget 12: 10 live actions, 0 mocked, 10 credits used, 2 released, `diminishing_returns`. **Gaps:** only 1 ranked offer (poke-collect.com, $318, LP). Two offers in EUR/GBP were excluded for currency mismatch, two shop offers had no shipping, and the one eBay extraction didn't match the card. Not yet run: deck mode live.
- **Pitch evidence** — "Every step in this run was a real Keenable call; the agent stopped itself at 10 of 12 credits and gave the rest back."

### 2026-12-03 11:52 Helsinki — Pay-per-optimization unlock, Pro plan and switchable fee engine (backend)

- **Decision and reason** — Built the accepted contract (11:19) plus the team's plan model: a free plan pays a flat service fee per optimized basket, and a Pro subscription waives the fee and exposes every source link. Research is free and bounded for deck jobs (a job-only credit allowance that expires on settle, so it can't be spent elsewhere). The fee engine is switchable by env (`FEE_MODEL=flat|percent_of_savings` with min/max), because dynamic pricing is under discussion. CREEM can't place the card orders: its account rules prohibit "physical goods of any kind" and marketplaces, so CREEM sells only our digital service and the user buys at each seller from the unlocked basket.
- **Judging criteria** — CREEM integration (one-time fee product with `custom_price`, subscription product, signed webhook unlock, subscription lifecycle events), business logic (see the saving before paying; free vs Pro; fee model switch), technical execution (exactly-once unlock with a primary key, gating that never leaks links before payment).
- **Where it lives** — `backend/app/services/billing.py` (new), `backend/app/services/credits.py` (`sponsor_research`, allowance expiry), `backend/app/integrations/creem.py` (`custom_price`), `backend/app/api/routes.py` (`/v1/billing/checkout {job_id}`, `/v1/billing/subscribe`, `/v1/billing/plan`, gated `/v1/research/{id}` and `/v1/research-latest`), `backend/tests/test_billing.py`. CREEM test products: "CardScout deck optimization" ($1.99 one-time) and "CardScout Pro" ($4.99/month), IDs in `.env` only.
- **Deployment** — Local only. Off by default (`PAY_PER_REPORT` unset = old credit flow); the demo machine sets `PAY_PER_REPORT=true`.
- **Verification** — `pytest -q` 64 passed (8 new, simulated signed events). Real CREEM test checkouts created for both products; `custom_price` accepted (not yet checked that the page shows the overridden amount). **Not verified:** a real paid unlock/subscription through the webhook; the UI for the new flow (owner: Riccardo, requested).
- **Pitch evidence** — "You see what you'd save before you pay. $1.99 unlocks the exact basket; Pro subscribers skip the fee and see every source."

### 2026-12-03 11:59 Helsinki — Demo flow page: deck → best prices → pay → summary (branch `feat/jaime-demo-flow`)

- **Decision and reason** — The team's demo flow needs a UI for the pay-per-optimization backend. Built as a separate page (`/app/flow.html`) on a branch so the lead's main app is untouched until approved. Steps: deck builder with card search and quantities (minimum condition and research depth options) → best-prices table (market price, best price found, delivery for all sellers, manual-search total vs CardScout total, saving, fee) → payment with the CREEM checkout **embedded in an iframe** (CREEM sends `frame-ancestors *`; simulated in mock mode) → summary (net saving after fee, seller-grouped buy links, Pro upsell; Pro shows every source).
- **Judging criteria** — Demo (one clear story: see the saving, pay once, buy), CREEM integration (checkout inside our page, webhook-verified unlock), business logic (free vs Pro, net saving after fee).
- **Where it lives** — `frontend/flow.html`, `frontend/flow.js`, `frontend/flow.css`; return target `GET /v1/billing/return?ui=flow` in `backend/app/api/routes.py`.
- **Deployment** — Local only, branch not merged.
- **Verification** — Headless Chrome run in mock mode (`USE_MOCKS=true`, `PAY_PER_REPORT=true`): search "charm"/"charizard" → 9-card deck → research succeeded (18/40 credits) → manual $27.79 vs ours $20.89, save $6.90, fee $1.99 → simulated payment → summary net saving $4.91 with 3 buy links → simulated Pro → 10 source rows; no console errors. **Demo data** (placeholder listings) and **simulated payments**. **Not verified:** a real CREEM payment inside the iframe (3-D Secure/popup behavior unknown); the "open in a new tab" fallback link is on the page.
- **Pitch evidence** — "Manual search: $27.79. CardScout: $20.89. Pay $1.99, keep $4.91."

### 2026-12-03 12:09 Helsinki — 10-card local demo catalog with instant search (branch `feat/jaime-demo-flow`)

- **Decision and reason** — For a reliable offline demo the flow page needs a small, complete card set. The demo catalog now has 10 cards (Pikachu 151 #25 and Mew ex 151 #151 added, with synthetic `*.example` shop offers and illustrative eBay ids; identities and images from pokemontcg.io). In fixture mode the page loads the set once (`GET /v1/cards/demo-catalog`) and filters as you type (partial name, set, number, rarity), so typing doesn't spend the free catalog-search quota.
- **Judging criteria** — Demo (fast, reliable deck building), business logic (the free-search quota stays meaningful for the live catalog).
- **Where it lives** — `backend/fixtures/demo_fixtures.json`, `backend/app/api/routes.py` (`demo_catalog`), `frontend/flow.js` (`filterDemo`).
- **Deployment** — Local only, branch not merged.
- **Verification** — Headless Chrome, mock mode: "pik" → Pikachu, "chariz" → 3 Charizard ex, "151 #6", "obsidian", "double rare" all match; 10-card deck → research 59/60 credits → manual $299.04 vs ours $291.18 (save $7.86) → simulated pay → net $5.87, 2 sellers, 10 buy links; no console errors. **Demo data** only. `pytest -q` 65 passed.
- **Pitch evidence** — n/a (demo reliability).

### 2026-12-03 12:19 Helsinki — Live card lookup: exact printings, 75 s → 7 s, no DB lock during network calls

- **Decision and reason** — In live mode the deck check took 75 s, and two lines matched two printings each (Charmander #4 also Detective Pikachu, Charmeleon #5 also POP 5) because the catalog has no short code for 151 ("MEW"). Fixes: a set-code map (MEW→sv3pt5, OBF→sv3, … Scarlet & Violet era), parallel cached lookups, exact numbers first. Separately, a request could hold the SQLite write lock during slow catalog calls. Jaime's flow page searches on every pause in typing, which would block research progress and CREEM webhook processing. The lock is now released after the user lookup and before catalog calls.
- **Judging criteria** — Demo (live search and checks don't stall), technical execution (exact identity; no lock contention with the worker or the webhook).
- **Where it lives** — `backend/app/api/routes.py` (`deck_parse`, `_cached`), `backend/app/api/deps.py` (`current_user`), `backend/app/services/deck_parser.py` (`SET_CODES`).
- **Deployment** — Local.
- **Verification** — Live run against pokemontcg.io, beginner deck: 6/6 lines resolved to exactly one card; 7.0 s cold, 0.0 s cached (was 75 s with 2 ambiguous). `pytest -q`: 65 passed, including Jaime's billing tests.
- **Pitch evidence** — n/a (reliability).

### 2026-12-03 12:21 Helsinki — Demo page = flow page, with the beginner deck and a visible Keenable timeline

- **Decision and reason** — The team demos one page: Jaime's flow (`/app/flow.html`: deck → best prices (locked preview) → embedded CREEM pay → summary). `/` now redirects there. Added: "✨ Suggest a beginner deck" (Charizard ex / Pidgeot ex core, resolved via `POST /v1/deck/parse` in live and replay mode). The research timeline is now open by default, shows each step's reason code, and tags live Keenable steps with **Keenable**, so judges see both sponsors in one flow.
- **Judging criteria** — CREEM + Keenable integration (both visible in one flow), demo, business logic (preview → pay to unlock).
- **Where it lives** — `frontend/flow.html`, `frontend/flow.js` (`BEGINNER_DECK`, `KEENABLE_STEPS`), root redirect in `backend/app/main.py`.
- **Deployment** — Local.
- **Verification** — API sequence of the page in replay mode with `PAY_PER_REPORT=true`: beginner deck resolved 6/6 → 46 research events → locked preview $23.64 vs $38.53 baseline, saving $14.89, fee $1.99 (**synthetic prices**) → simulated payment `unlocked` → basket with 2 sellers. The locked response contains no listing/seller URLs (only catalog card images). `pytest -q`: 65 passed. Not verified: in a browser after this change; live CREEM unlock on this machine.
- **Pitch evidence** — "One click for a beginner deck, see the saving for free, pay €1.99 to unlock the exact basket."

### 2026-12-03 13:11 Helsinki — Shared task board, module contracts v1, CREEM eligibility decision

- **Decision and reason** — The team adopted `CardScout_Agent_Task_Planning_Brief.md` (free card-level summary → vendor-grouped checkout → honest order confirmation). To let three branches develop independently, the hand-offs are now typed contracts (C1 canonical basket, C2 augmented basket, C3 quote request, C4 checkout quote, C5 order confirmation) with fixtures and contract tests, and `TASKS.md` is the canonical board (tasks reconciled with existing code, integration gates, decision log). **CREEM eligibility (J-01):** CREEM's merchant rules prohibit physical goods and marketplaces, so CREEM will not charge for the cards; the MVP order is a clearly labeled simulation with direct vendor links, and CREEM is used only for our own digital products in test mode. Open: D-10 (free summary vs the existing fee gate), D-11 (keep the existing optimizer/credits), D-12 (ownership).
- **Judging criteria** — Technical execution (typed, tested module boundaries; honesty rules enforced in code: no final total with unknown shipping/tax, simulation never charges, no invented vendor orders), CREEM integration (compliant use), business logic (buyer pays sellers directly; our fee/subscription is the only CREEM charge).
- **Where it lives** — `TASKS.md`, `AGENTS.md`, `contracts/README.md`, `contracts/fixtures/`, `contracts/schemas/`, `backend/app/contracts.py`, `backend/tests/test_contracts.py`.
- **Deployment** — n/a (planning + contracts).
- **Verification** — `pytest -q` 79 passed (14 new contract tests). Contracts are **proposed** (gate G1 open until Riccardo and Bassel sign off). CREEM rule check is from CREEM's public docs, not a confirmation from CREEM support.
- **Pitch evidence** — "We checked the payment rules first: CREEM sells our service, the sellers sell the cards, and the order page never claims a purchase that didn't happen."

### 2026-12-03 13:24 Helsinki — Free summary decided; card identity contract; branch per feature

- **Decision and reason** — **D-10 (Jaime, CREEM owner):** the free summary is free, links included. The researched card list, the best-source link per card and a per-card research page are not behind a payment. CREEM can't buy the cards (D-07), so what CREEM sells is being reworked by Jaime (J-18). The 11:52 fee gate stays off by default (`PAY_PER_REPORT` unset) until then, so the CREEM row above describes code that isn't the target flow anymore. **D-12 (interim):** card search runs on the local demo catalog until Riccardo's search engine replaces it behind the same contract. **D-13 (proposed):** a card is a name plus a unique id, with aliases from the manufacturer (printed set code + number), sellers (SKU), marketplaces and other catalogs, so a seller-provided id can match a listing exactly. Every agent now builds each feature on its own branch and merges it when done.
- **Judging criteria** — CREEM integration (to be re-scoped, still central), business logic (free research result, paid digital service only), technical execution (typed identity rules, modular branches).
- **Where it lives** — `backend/app/contracts.py` (`CardIdentifier`, `CanonicalCard`, `Listing`, `AugmentedItem.research_page_url`), `contracts/README.md`, `TASKS.md` (D-10, D-12, D-13, B-18, J-18), `AGENTS.md` → Branches.
- **Deployment** — n/a.
- **Verification** — `pytest -q` 80 passed (new `test_card_identity_rules`). Contracts are still **proposed** (G1). No CREEM or Keenable behavior changed yet.
- **Pitch evidence** — n/a yet.

### 2026-12-03 12:24 Helsinki — Live offer yield: US-focused search, source balancing, language check

- **Decision and reason** — The first live run ranked only 1 of 6 offers. The agent counted offers that the ranking later excluded (EUR/GBP prices, unknown shipping) and stopped reading too early. It also read the cheapest-looking pages first, which favoured junk listings, and its shop search returned UK/EU shops. Changes: the policy counts only offers the ranking will accept (job currency, shipping known or estimated, in stock). It alternates eBay and shop pages, reads at most 2 pages per shop, and puts off-target or implausibly priced snippets (proxy, graded, Japanese, far from the reference price) last. The shop search is phrased for US shops pricing in USD and uses Keenable `exclude_domains` to drop price guides and non-US domains. `match_card` now rejects other-language printings (Japanese 151 `SV2a` shares names and the /165 total with English 151; reported by Jaime).
- **Judging criteria** — Sponsor integration (more of each Keenable search becomes usable evidence), technical execution, business logic (credits go to pages that can become offers), demo.
- **Where it lives** — `backend/app/agent/policy.py` (`rankable`, `_next_candidate`), `backend/app/agent/tools.py` (`search_listings`), `backend/app/integrations/keenable.py` (`search(exclude_domains, query_time)`), `backend/app/services/normalize.py` (`match_card`), `backend/app/agent/runner.py`.
- **Deployment** — Local; branch `feat/bassel-B-05a-live-yield` → PR (rebased on the 13:24 contracts/board).
- **Verification** — `pytest -q`: 68 passed, including 3 new tests (rankable-only target with source balancing, per-host cap, language mismatch). Live card job `sv3pt5-199`, budget 12: 8 extractions, **4 ranked** (was 1), 4 excluded (3 unknown shipping, 1 currency). Live demo deck, budget 40: 22 live steps, 0 mocked, both Japanese eBay listings rejected (`language_mismatch`), **complete optimal basket $41.14, savings $0** (each card's cheapest offer is at a different seller, so grouping can't save here). **Open:** one eBay offer for Charizard ex 199/165 at $66.20, far below the usual price and with many copies available, ranked first. The anomaly check that would investigate it didn't run because the budget was used up. Deck savings need shops that sell several of the cards.
- **Pitch evidence** — "The agent only counts evidence a buyer could actually use, so every credit goes toward a usable offer."

### 2026-12-03 14:00 Helsinki — Local card database: instant search over every English Pokémon card

- **Decision and reason** — Card search called pokemontcg.io on every keystroke: it failed 2 of 3 calls this morning, a free quota blocked search-as-you-type, and its README says the API goes offline on 2027-03-01. We now ship its public data files as a local database (20,776 English cards, 177 sets, 282 KB compressed) and search it in memory. Identity only (name, set, number, rarity, official image link): prices still come from Keenable research. Card ids are unchanged, so research, billing and the C1 contract don't change.
- **Judging criteria** — Demo (search can't fail or rate-limit on stage, any card, instant), technical execution (offline, tested search with partial names, printed set codes and numbers).
- **Where it lives** — Deck page search → `GET /v1/cards/search`, beginner deck → `POST /v1/deck/parse` → `backend/app/api/card_search.py`; data `backend/fixtures/cards_en.json.gz` built by `scripts/build_card_db.py`.
- **Deployment** — Local.
- **Verification** — `tests/test_card_search.py` (4 tests: completeness, partial names/ranking, endpoint in live mode with no upstream call and a 1-search quota, beginner deck 6/6 exact); `pytest -q` 87 passed; ~40 ms per query. Demo/replay mode still searches only the 10 cards that have replay offers. Not yet checked in a browser.
- **Pitch evidence** — "Type three letters and pick from every English Pokémon card ever printed, instantly, even offline."

### 2026-12-03 13:46 Helsinki — Page identity v1 for the demo page (task J-21, branch `feat/jaime-J-20-page-identity`)

- **Decision and reason** — The demo page needed a recognizable look and feedback during the long waits (live research takes 20–70 s). It adds a "holographic foil" theme in light and dark, plus an animation at each wait: skeleton tiles during search, a research scanner that fans the deck's cards under a scanning beam with the current agent step, a branded loader until the CREEM checkout frame loads, a pulse while waiting for the verified webhook, a count-up of the savings, and a short burst on unlock. All of it lives in two new files and watches the existing page, so no app logic changed. Honesty labels (demo data, estimated shipping, simulated payment) keep their warning style. A zero or negative net saving is shown in a neutral style with no celebration. Animations are off for users with reduced motion enabled.
- **Judging criteria** — Demo (clear, polished flow; the Keenable research wait is visible and explained), creativity.
- **Where it lives** — `frontend/theme.css`, `frontend/motion.js`, two link lines in `frontend/flow.html`.
- **Deployment** — Local only, branch not merged (needs Riccardo's approval: `frontend/` is his).
- **Verification** — Headless Chrome in mock mode (`USE_MOCKS=true`, `PAY_PER_REPORT=true`), light and dark: every step rendered, scanner shown during research, unlock burst fired, no console errors. **Demo data and simulated payments.** Not yet checked: the live CREEM iframe loader and a slow live search.
- **Pitch evidence** — n/a (presentation quality).

### 2026-12-03 14:09 Helsinki — Business model: tokens, packs and a 5-hour subscription window (D-14, J-20)

- **Decision and reason** — The team chose one model that's easy to pitch and keeps CREEM in every user's path: signup tokens to try it, every research step costs tokens, and when they run out the user buys a CREEM token pack or subscribes. The subscription gives a token allowance per rolling 5-hour window, spent before purchased tokens. This replaces the per-optimization fee and the per-card source unlock (J-18, verified live at 13:55, then retired): research results, sellers and links are no longer paywalled.
- **Judging criteria** — Business logic (try free, pay as you go or subscribe; usage-based metering of real Keenable/LLM cost), CREEM integration (one-time product + subscription, both through signed webhooks), technical execution (window-first reservation under the user lock; unused window expires; failed work free; concurrent jobs can't overspend).
- **Where it lives** — `backend/app/services/credits.py`, `backend/app/services/billing.py`, `backend/app/api/routes.py` (`create_research`, `GET /v1/credits`), `backend/tests/test_tokens.py`; branch `feat/jaime-J-20-tokens`.
- **Deployment** — Local (port 8001, `creem listen`), CREEM test mode. The UI doesn't show the window yet (Riccardo).
- **Verification** — `pytest -q` 97 passed (10 new, simulated payments). Live: real subscription payment → webhook verified → window 60; window spent before purchased tokens; refusal at the end (numbers in the CREEM row). Research data in the live check was the **labeled replay**.
- **Pitch evidence** — "Every research step costs a token. Run out, and you top up with CREEM or subscribe for a fresh allowance every five hours."

### 2026-12-03 13:37 Helsinki — Card and basket hand-off (C1) signed off, with a real producer

- **Decision and reason** — Riccardo signed off the format the deck page hands to research (C1), including the card identity rule (name + unique id + aliases). While checking it against real catalog output we found the live catalog returns the printed set code ("MEW") where the demo catalog returns the set id ("sv3pt5"). The producer now always uses the catalog set id and keeps the printed code as an alias ("MEW 006/165"), so live and demo cards get the same identity.
- **Judging criteria** — Technical execution (typed, tested module boundary; exact card identity end to end).
- **Where it lives** — `backend/app/api/canonical.py`, `contracts/README.md` (C1 + changelog), `TASKS.md` R-02 / G1.
- **Deployment** — n/a.
- **Verification** — `tests/test_canonical.py` (5 tests: all 10 demo cards validate, demo deck equals the C1 fixture, live vs demo catalog shape give the same identity, no invented alias, repeat add merges); `pytest -q` 85 passed. Not yet used by `POST /v1/research` (that is R-08).
- **Pitch evidence** — n/a.


### 2026-12-03 13:58 Helsinki — Fair average and best offer per card (B-06, B-07)

- **Decision and reason** — Each card in the free summary gets an average asking price and a best offer, computed by fixed rules in code, so the numbers can be explained and audited. Only comparable listings count: same currency (no hidden conversion), clearly this exact card, not sold out, an allowed condition. Listings priced below 0.3× or above 3× the catalog reference are treated as suspected wrong items: they stay visible but never set the average or win best offer. The best offer must have enough known stock for the requested quantity; otherwise it's flagged as not covering it. Unit price and shipping stay separate.
- **Judging criteria** — Business logic (a buyer sees a fair reference price and the cheapest offer that can actually fill the order), technical execution (pure functions, tested against the shared contract fixture).
- **Where it lives** — `backend/app/services/normalize.py` (`average_asking_price`, `best_qualifying_listing`); rules in `contracts/README.md` → C2 (D-14, proposed in PR #6).

- **Where it lives** — `backend/app/services/normalize.py` (`average_asking_price`, `best_qualifying_listing`); rules in `contracts/README.md` → C2 (D-15, proposed in PR #6).
- **Deployment** — Local; branch `feat/bassel-B-06-07-average-best` → PR.
- **Verification** — `backend/tests/test_research_numbers.py`: 12 tests. They reproduce the C2 fixture averages (27¢, 33¢, $7.50) and best listings exactly (4× Charmander → ShopA 25¢, not eBay 20¢ with 2 in stock). The live $66.20 Charizard case can't be best. Not yet wired into the API (B-09).
- **Pitch evidence** — "The cheapest listing isn't always the best offer: we pick the cheapest one that can actually fill your order, and we don't let a suspicious price fake the average."

### 2026-12-03 14:10 Helsinki — Checkpoint 1: main re-synced with every open contract and research PR

- **Decision and reason** — Three branches were open against the shared contracts, so we merged them together and tagged a checkpoint to branch from again. Merged: Riccardo's C1 sign-off with a real card→basket producer (PR #1); Bassel's fair average and best offer per card (PR #7); and Bassel's research rules from PR #6 (unpriced or unmatched offers excluded, eBay item-id fallback, unknown condition noted, price outliers excluded but shown), **without** the per-card source lock, which belonged to the superseded J-18 (D-14 tokens: research results are not hidden).
- **Judging criteria** — Technical execution (typed hand-offs signed off, research numbers tested), business logic (honest averages: asking prices only, outliers explained).
- **Where it lives** — `backend/app/api/canonical.py`, `backend/app/services/normalize.py` (`average_asking_price`, `best_qualifying_listing`), `backend/app/contracts.py`, `contracts/README.md` → C2 builder rules, `TASKS.md` D-15. Tag `checkpoint-1`.
- **Deployment** — n/a.
- **Verification** — `pytest -q` on the integrated tree (see the checkpoint commit). Fixture mode only; no live sponsor calls in the suite.
- **Pitch evidence** — n/a.


### 2026-12-03 14:28 Helsinki — Demo page follows the token model (J-22)

- **Decision and reason** — The demo page still showed the old "$1.99 fee to unlock the basket" step, which contradicts D-14 (tokens pay for research; results and links are public). The page now shows the user's tokens in the header (plus the Pro window), prices the research budget in tokens, refuses an over-budget run with a clear "not enough tokens" notice and **Buy tokens** (CREEM token pack) / **Go Pro** (CREEM subscription) buttons, and goes straight from the prices to the seller-grouped basket with every buy link and all sources found. No fee line, no pay step.
- **Judging criteria** — CREEM integration (CREEM sells the tokens that fund each research run, visible in the header and at the point of need), business logic (pay for research effort, never for hiding results), demo.
- **Where it lives** — `frontend/flow.js` (`refreshTokens`, `outOfTokens`, `buyTokens`), `frontend/flow.html`; `backend/app/services/billing.py` (`gate_report` adds the price summary to open deck reports); `run.py --mock` gives demo users 100 signup tokens.
- **Deployment** — Local.
- **Verification** — `pytest -q` (new `test_token_mode_deck_report_is_open_with_price_summary`). Headless Chrome, mock mode, token model: 100 tokens → beginner deck research used 35 → summary $38.53 vs $23.64 (save $14.89), 7 seller links + 18 sources → 100-token budget refused with the notice → simulated pack +50 → simulated Pro 60/5 h. No console errors. **Demo data and simulated payments**; the real CREEM pack checkout inside the page modal is not yet verified live.
- **Pitch evidence** — "Research costs tokens, never the answer: once the agent has searched, you see every seller and link."

### 2026-12-03 14:35 Helsinki — Card image cache with TCGdex fallback

- **Decision and reason** — Card art loaded straight from images.pokemontcg.io, which belongs to the API that goes offline on 2027-03-01 and has been unreliable today. Images are now served by our own backend: downloaded once per card (pokemontcg.io first, TCGdex as fallback), cached on disk, then served locally. Not committed to the public repo (card art is © The Pokémon Company).
- **Judging criteria** — Demo (card art loads instantly and survives an upstream outage), technical execution (safe proxy: only ids from our card database, non-image answers rejected, atomic cache writes).
- **Where it lives** — Deck page images → `GET /v1/cards/{card_id}/image` → `backend/app/api/card_images.py`; prefetch `scripts/prefetch_card_images.py --demo`; `frontend/flow.js` (`cardImg`).
- **Deployment** — Local; cache dir `backend/cache/card_images` (gitignored).
- **Verification** — `tests/test_card_images.py` (5 tests, simulated network: download then serve from disk, TCGdex fallback, non-image not cached, unknown/malformed ids never hit the network, public endpoint); `pytest -q` 128 passed. Real run: 10 demo images fetched in 4 s; real TCGdex fallback downloads for Base Set, 151, Evolving Skies; cached image served in ~6 ms. Not yet checked in a browser.
- **Pitch evidence** — n/a (reliability).

### 2026-12-03 14:36 Helsinki — Research result as a typed hand-off (B-09, C2 producer)

- **Decision and reason** — A finished research job is now served as the shared C2 contract (`AugmentedBasket`): per card, the average asking price, the best offer that can fill the quantity (with seller and link), every listing found, and plain-language notes on what was left out and why. Jaime's checkout quote and the free summary build on it, so the three parts meet through one validated payload instead of the runner's internal report. A card with problems is reported on that card (`no_offers` / `partial`), not as a failed job.
- **Judging criteria** — Technical execution (typed, validated module boundary; owner-scoped endpoint), sponsor integration (each listing keeps its Keenable source link and indexed-copy age), business logic (honest per-card status, e.g. "best offer doesn't cover the quantity").
- **Where it lives** — `GET /v1/research/{job_id}/augmented` → `backend/app/api/routes.py` → `backend/app/agent/augmented.py`; rules `contracts/README.md` → C2 (D-15).
- **Deployment** — Local; branch `feat/bassel-B-09-augmented` → PR (route needs Riccardo's approval).
- **Verification** — `backend/tests/test_augmented.py` (7 tests: valid C2 from a fixture deck job, owner 404, 409 while running, 402 when the report is locked, D-15 mapping, wrong item visible but never best, per-card `no_offers`). **Live** deck run (`USE_MOCKS=false`, Keenable + Claude): 22 live steps, 0 mocked → valid C2, `data_label: live`. Charmander best 23¢ (PokePursuit TCG, 11 in stock), Charmeleon 50¢ (one suspected wrong item excluded), Charizard ex `partial`: best $7.00 on eBay with unknown stock for 2 copies.
- **Pitch evidence** — "Every card tells you what we found, what we threw out and why, and whether the best offer can actually fill your order."

### 2026-12-03 14:59 Helsinki — Top 1000 card images preloaded at startup

- **Decision and reason** — So the demo never waits for card art, the app now warms its image cache in the background as it starts: the 10 demo cards, then 80% newest-set cards and 20% top chase rarities (no free popularity data exists, so "top" is defined by recency and rarity). It also showed that pokemontcg.io has no images for the newest sets, which now come from TCGdex.
- **Judging criteria** — Demo (images ready before anyone searches), technical execution (non-blocking warm-up, never crashes the app).
- **Where it lives** — App start (`backend/app/main.py`) → `card_images.start_background_preload`; manual: `scripts/prefetch_card_images.py --top 1000`; env `PRELOAD_CARD_IMAGES` (0 = off).
- **Deployment** — Local; each machine builds its own cache (gitignored).
- **Verification** — Real run: server answering after 1 s while images download; 1000/1000 cached, 0 failed, 52 MB (~780 via TCGdex). `pytest -q` 138 passed. Not checked in a browser.
- **Pitch evidence** — n/a (reliability).

### 2026-12-03 15:04 Helsinki — Deck page hands research the agreed card format (C1)

- **Decision and reason** — The deck page now sends research a typed, validated basket (exact card ids, quantities, set, printed code alias, minimum condition) instead of a loose id list, and research keeps the basket's id so the research result (C2) refers to the same basket. This closes the first module hand-off with the real producer and consumer. Also fixed a server bug where a rejected request could return a 500 instead of a clear 422.
- **Judging criteria** — Technical execution (typed hand-off between independently built modules, validated end to end, regression-tested).
- **Where it lives** — Deck page "Find the best prices" → `frontend/basket.js` → `POST /v1/research {basket}` (`backend/app/api/schemas.py`, `routes.py`) → `GET /v1/research/{id}/augmented` (Bassel).
- **Deployment** — Local.
- **Verification** — `tests/test_basket_handoff.py` (5 tests; runs the browser serializer in Node; JS and Python serializers agree on live cards; card ids + quantities survive research into C2); `pytest -q` 143 passed. Real server, demo mode with `PAY_PER_REPORT=true`: job succeeded, locked preview $20.89 vs $27.79 (**synthetic prices**). Not clicked through in a browser.
- **Pitch evidence** — n/a.

### 2026-12-03 14:59 Helsinki — Labeled live replay for the demo (B-10a)

- **Decision and reason** — If Keenable, Claude or the catalog fails during the judged demo, the fallback should show real evidence from an earlier live run, not synthetic numbers, and it must never pretend to be live. A capture tool records one fully live run of the demo deck and of demo card A: catalog card, both searches, the page text and extraction per listing, seller checks. It refuses to save anything if any step wasn't live. In offline mode, or when a live call fails, the runner replays it. The policy is deterministic, so the replay takes exactly the same steps. Replayed output is labeled `fixture`, every step is marked mocked, and the report says "Replay: offers were recorded from a live Keenable run at <time>; prices and stock may have changed since."
- **Honesty fix found while capturing** — The catalog (pokemontcg.io) returned HTTP 500 during the first capture, and the runner silently used the demo card identity while still labeling the report `live`. A catalog fallback now counts as a mocked step, so such a report says `mixed`.
- **Judging criteria** — Demo (a reliable fallback with real data), sponsor integration (the replay is recorded Keenable evidence with source links), technical execution (deterministic replay, honest labels).
- **Where it lives** — `backend/fixtures/replay_deck.json`, `backend/app/agent/capture_replay.py` (`cd backend && python -m app.agent.capture_replay`), `backend/app/agent/runner.py` (`_fixtures`, `_replay_note`).
- **Deployment** — Local; branch `feat/bassel-B-10a-live-replay` → PR.
- **Verification** — Captured 2026-12-03 12:54 UTC (deck: 22 live steps, 0 mocked) and 12:57 UTC (card A: 12 live steps, 0 mocked; re-captured after the catalog 500). `USE_MOCKS=true` replay: deck 29/29 and card 16/16 events identical to the live runs; labeled `fixture`; C2 endpoint works on the replay. `backend/tests/test_replay.py` (3 tests); full `pytest -q` green. The file was scanned for credentials and personal data: none.
- **Pitch evidence** — "If the network fails on stage, we replay a real recorded run, clearly labeled with when it was captured, never passed off as live."

### 2026-12-03 15:10 Helsinki — Honest deck saving, cards not found, suspicious prices ranked last (J-24, D-16)

- **Decision and reason** — A full live test run (beginner deck, Keenable key + Claude, 33 live steps, 0 mocked) showed "Manual search –" and "You save –" because 2 of 6 cards had no usable listing, and a $115 Charizard ex 199 (market ≈ $323) ranked first. Jaime decided (D-16): users buy directly from the sellers (no quote/order flow; CREEM sells only tokens and Pro), and the saving is **cards only**: research average asking price × quantity minus best price found × quantity, over the cards the research priced, with the unpriced cards listed under "Cards not found". Delivery is shown apart and included in "You pay the sellers". Offers below 0.5× the catalog market price (or 0.6× the median of the offers found) get a risk flag and rank after normal offers.
- **Judging criteria** — Business logic (a saving the buyer can check: average vs best of the same live evidence, nothing invented for missing cards), demo (the saving shows up even when a card isn't found), technical execution (reuses the C2 rules, tested).
- **Where it lives** — Deck page → step 2 table + "Your saving" → `report.preview.comparison` / `not_found` from `backend/app/services/billing.py` (`_comparison`); ranking in `backend/app/optimizer/ranking.py`; UI `frontend/flow.js`.
- **Deployment** — Local; branch `feat/jaime-J-24-price-comparison`.
- **Verification** — `pytest -q` 146 passed (7 new in `test_price_comparison.py`). The stored live beginner-deck report re-rendered in headless Chrome: 4 of 6 cards compared, market average $19.14 vs best prices $15.92, **save $3.22 on the cards**; you pay the sellers $59.30 incl. $22.13 delivery (estimated shipping labeled); Pidgeotto and Pidgeot ex listed as not found; 11 sources marked "not used" with the reason. The low-price ordering is unit-tested; in live card jobs only the median check applies until the runner passes the market price (requested from Bassel).
- **Pitch evidence** — "We compare the average asking price we found with the best one, card by card, and we tell you which cards we couldn't find instead of hiding them."

### 2026-12-03 15:30 Helsinki — Friendlier research wait (J-25)

- **Decision and reason** — While research runs (1–3 min live), the panel shows a rotating TCG flavor line (ripping packs, sleeving pulls…) instead of raw agent messages. The factual line stays underneath ("N research steps · K via Keenable"), and the full agent log (each Keenable search and page read with its token cost) is one click away. Small review fixes: escaped quantity in "Cards not found"; "link is a Pro feature" only in the old fee mode.
- **Judging criteria** — Demo (a friendlier wait), CREEM + Keenable integration (the Keenable step count stays visible, with the full log on demand).
- **Where it lives** — Deck page step 2 → `frontend/motion.js` (`FLAVOR`, research scanner), `frontend/flow.html` (collapsed log), `frontend/flow.js`.
- **Deployment** — Local; branch `feat/jaime-J-25-frontend-tweaks`.
- **Verification** — Headless Chrome in replay mode: the flavor line rotates every ~2.8 s, the counts match the log (5 steps, 2 Keenable in the check), and the log opens on click. No console errors. Flavor lines are decorative, not status.
- **Pitch evidence** — n/a (presentation).

### 2026-12-03 15:38 Helsinki — Landing page with chase cards (J-26)

- **Decision and reason** — Judges and new users now land on a page that says what CardScout does in one line, shows three chase cards in a fan next to a "Find your cards" button (→ the deck builder), and lists the top chase cards below. There's no popularity or price data, so "top chase" means the highest chase rarities (Special Illustration Rare, Hyper Rare, Secret...) from the newest sets, and the page says "ranked by rarity, not by price".
- **Judging criteria** — Demo (clear first screen, one click into the flow), creativity (collector-focused entry point), business logic (no invented prices).
- **Where it lives** — `/` → `frontend/landing.html|css|js`; `GET /v1/cards/chase` in `backend/app/api/routes.py`; `backend/tests/test_landing.py`; branch `feat/jaime-J-26-landing`.
- **Deployment** — Local; PR pending Riccardo's approval (his directories).
- **Verification** — `pytest -q` 172 passed (3 new). Headless Chrome at 1280 px and 420 px: hero fan, button → `flow.html` (200), 24 chase cards, all served from the local image cache (works offline once the R-11a preload ran).
- **Pitch evidence** — n/a (first screen of the demo).
### 2026-12-03 15:40 Helsinki — Per-card research page: where every number comes from

- **Decision and reason** — Each card in the summary now links to its own research page: the average asking price and how many listings it uses, the best offer with its buy link, every listing found (price, condition, stock, shipping, when it was seen), what was left out and why, and the evidence behind each value (source page, Keenable fetch or demo data, retrieval time). Built on Bassel's C2b contract.
- **Judging criteria** — CREEM + Keenable integration (the Keenable evidence is visible per value), business logic (explains the numbers), demo.
- **Where it lives** — Summary → card name → `/app/card.html?job=…&card=…` → `GET /v1/research/{job}/cards/{card}` (B-12, Bassel) → `frontend/card.js`.
- **Deployment** — Local.
- **Verification** — `frontend/tests/research_page.test.js` on the contract sample (all sections, labels, escaping); `pytest -q` 170 passed; page and sample served by the app. **Not yet with live data**: the B-12 endpoint isn't merged; until then the page says it isn't available, and `card.html` without parameters shows the labeled sample. Not checked in a browser.
- **Pitch evidence** — "Click any card to see every listing we found and the exact page each price came from."

### 2026-12-03 15:41 Helsinki — Pack-opening animation while research runs (J-27)

- **Decision and reason** — Live research takes 1–3 minutes, the longest wait in the demo. The panel now loops a booster-pack opening built from the user's own deck. The pack tears open, the cards flip and fan out, and the rarest deck card is revealed last as a holographic chase card. Then a new pack drops in. The flavor line sits below in a holo gradient. The factual line ("N research steps · K via Keenable") and the full agent log stay available.
- **Judging criteria** — Demo (an engaging wait that keeps the judges' attention during live research), creativity.
- **Where it lives** — Deck page step 2 → `frontend/motion.js` (`playPack`, `packContents`), `frontend/theme.css` (`.pk-*`). Card art is served from our image cache; the pack and card back are our own design, and the energy cards are drawn in CSS.
- **Deployment** — Local; branch `feat/jaime-J-26-pack-opening`.
- **Verification** — Headless Chrome, replay mode. Deck case: Charizard ex revealed as the holo chase after Pidgeotto, Pidgeot ex and energy cards, then the loop restarts. Single card: that card is the chase. Empty deck: energy only. Reduced motion: a static fan. No console errors. Decorative only: no data is shown in the animation.
- **Pitch evidence** — n/a (presentation).

### 2026-12-03 15:37 Helsinki — Per-card research page: every number explained (B-18 contract, B-12 endpoint)

- **Decision and reason** — Each researched card gets a free research page (`GET /v1/research/{job_id}/cards/{card_id}`, linked from C2's `research_page_url`). It shows the same average and best offer as the summary, and why: every listing found, how many offers were left out and for what reason (no price, not clearly this card, other or unsupported currency, sold out, suspected wrong item), the evidence behind each value (source URL, retrieval time, Keenable fetch vs. fixture) and a plain-language explanation of the average and the best-offer choice. The contract (C2b, D-17) validates that the page is consistent: the best offer is one of the listings, evidence points at listings on the page, and the exclusion counts add up.
- **Judging criteria** — Sponsor integration (every price traces back to the Keenable page it came from), business logic (buyers see why an offer is best, e.g. "cheaper listings don't state enough stock"), technical execution (typed, validated contract; tests).
- **Where it lives** — `backend/app/contracts.py` (`CardResearchPage`), `contracts/README.md` → C2b; `backend/app/agent/augmented.py` (`build_card_research_page`); route in `backend/app/api/routes.py`.
- **Deployment** — Local; PR #31 (contract, merged after Riccardo's approval) + PR #32 (endpoint). UI page (B-13) handed over to Riccardo.
- **Verification** — `test_contracts.py::test_card_research_page_rules`; `test_research_page.py` (3 tests: the page matches C2 for every deck card and is linked; owner and card-not-in-job 404; the B-10 edge cases produce the exact exclusion counts). Full `pytest -q` green. **Live check 15:46** (`USE_MOCKS=false`, Keenable + Claude, demo deck): 24 live steps, 0 mocked; all 3 pages 200, valid, identical to their C2 items, evidence all `keenable_fetch` with source URLs. Real exclusions explained: Charmeleon 1 suspected wrong item + 2 unsupported-currency offers; Charizard ex 3 not-this-card, 1 no price, 1 other currency, 1 sold out, best offer flagged as not covering 2 copies (stock unknown). The live check led to clearer explanation text ("$0.23" money format, "An eBay listing (item …)" for unnamed sellers).
- **Pitch evidence** — "Click any card and see every listing we found, what we threw out and why, and the page each price came from."

### 2026-12-03 15:51 Helsinki — CREEM reconciliation: a paid checkout always becomes tokens (J-28)

- **Decision and reason** — A real test-mode token-pack payment completed at CREEM (order paid, email sent), but its webhook never reached our server (most likely rejected for a signing-secret mismatch after the `creem listen` forwarder restarted), so no tokens were granted. Also, the pack checkout returned to the old `/app/` page, so the embedded popup never closed. Fix: while a real checkout is pending, reading the balance (`GET /v1/credits`, which the page polls) asks CREEM's test API for that checkout. A completed, paid checkout whose `request_id` matches our session goes through the same exactly-once grant as the webhook (ledger key per checkout), so a late webhook is a no-op. Pack checkouts now return to the deck page, which closes the popup.
- **Judging criteria** — CREEM integration (a second CREEM API call verifies payment server-side, so a payment can't be lost), technical execution (idempotent across webhook + reconciliation, tested), demo (the purchase works even if the webhook forwarder hiccups on stage).
- **Where it lives** — Header "Buy tokens" → CREEM checkout → `GET /v1/credits` → `backend/app/services/billing.py` (`reconcile_candidates`), `backend/app/integrations/creem.py` (`get_checkout`), `backend/app/api/routes.py` (`get_credits`, pack `success_url`).
- **Deployment** — Local; branch `fix/jaime-J-28-creem-reconcile`.
- **Verification** — `backend/tests/test_reconcile.py` (5 tests: grant once, late webhook no-op, unpaid ignored, mismatched session ignored, CREEM errors don't break the balance, mock mode never calls CREEM); full suite green. **Live (CREEM test mode):** `GET /v1/checkouts?checkout_id=…` returned `completed` / order `paid` €4.99. Two paid-but-ungranted checkouts (15:46 and 14:40) were granted once each on the next balance read; an unpaid checkout stayed pending.
- **Pitch evidence** — "Tokens only appear after CREEM confirms the payment, either through the signed webhook or our own server-side check, and never twice."

### 2026-12-03 15:56 Helsinki — Pack animation: real cards only, cards no longer hidden by the pack (J-29, fix)

- **Decision and reason** — In the research animation the opened pack stayed on top of the cards as they came out, hiding the center ones, and the filler cards were drawn energy art. Now the pack slides away behind the cards and is removed. Every card in a pack is a real card: the user's other deck cards, topped up with cards whose art is already in our image cache (`GET /v1/cards/chase`), so they show instantly.
- **Judging criteria** — Demo (a cleaner, more authentic wait animation).
- **Where it lives** — `frontend/motion.js` (`loadFillers`, `packContents`, `playPack`), `frontend/theme.css`.
- **Deployment** — Local; branch `fix/jaime-J-29-pack-real-cards`.
- **Verification** — Headless Chrome, replay mode: frames at the unpacking moment show the cards above the pack. A pack held 6 real cards (deck + 1 cached filler, no repeats), 0 broken images, no console errors.
- **Pitch evidence** — n/a (presentation).

### 2026-12-03 16:02 Helsinki — Deck builder opens with a browsable card list (J-30)

- **Decision and reason** — The deck page used to start empty. It now opens with every card whose art is stored locally (~1,075: demo cards, chase cards, newest sets) as "Add" tiles, 15 per page; typing filters the list instantly, and the deck sits in a panel on the right. Judges can build a deck in a few clicks, and the page works offline. Added after the 16:00 freeze with the approval of Jaime (owner of `main` until the final freeze).
- **Judging criteria** — Demo (faster, more visual deck building; works without network), technical execution (local catalog + image cache, paginated client-side filter).
- **Where it lives** — Deck step in `frontend/flow.html|js|css`; `GET /v1/cards/cached` in `backend/app/api/routes.py`; tests in `backend/tests/test_landing.py`; branch `feat/jaime-J-30-deck-browser`.
- **Deployment** — Local.
- **Verification** — `pytest -q` 187 passed. Headless Chrome click-through in live and replay mode (add, pages, trash, filter, research start). Card list is identity only; no prices are shown before research.
- **Pitch evidence** — n/a (demo usability).

### 2026-12-03 16:02 Helsinki — Bug fix: a listing whose photo is another card is not this card

- **Decision and reason** — Riccardo found that card A's best offer in the replay (hyped.cards, $115, titled "Charizard ex SIR 199/165") shows the catalog image of a different card (`sv3pt5/6`, the regular Charizard ex). The extraction check now reads catalog image references on the page, including URL-encoded ones inside image-proxy links. If the page shows images from the card's own set but none of this card, the listing's identity is unconfirmed (`image_shows_other_card:sv3pt5/6`) and it's excluded from the ranking, the average and the best offer.
- **Judging criteria** — Business logic and technical execution (evidence-based identity checks beyond the title text).
- **Where it lives** — `backend/app/services/normalize.py` (`image_identity_conflict`), `backend/app/agent/tools.py` (`build_offer`).
- **Deployment** — Local; branch `fix/bassel-image-identity` → PR. Card A replay re-captured live after the fix (2026-12-03 14:00 UTC, 11 live steps, 0 mocked).
- **Verification** — Across all 23 recorded pages, only hyped.cards is flagged. Unit test `test_research_cases.py::test_listing_whose_image_is_another_card_is_not_this_card`; full `pytest -q` green. On the replay, card A's ranking leads with eBay $299.99, and C2's best offer is tier1games $325 (stock stated; the cheaper ones don't state stock). Deck saving re-checked: optimal basket $41.14 = baseline, **$0 saving**, because each card's cheapest offer is at a different seller in this data.
- **Pitch evidence** — "We don't trust a listing title alone: if the photo is a different card, it's out."

### 2026-12-03 16:03 Helsinki — Research animation opens a realistic booster (J-31, fix)

- **Decision and reason** — The pack animation revealed several big hits per pack, which no real booster does. A pack now has a booster's slots: 1 basic energy, 4 commons, 3 uncommons, 1 reverse holo (soft shimmer) and one rare slot, the hit. The hit is the rarest card in the user's deck, revealed last with the full holo effect. Fillers come from the hit's own set through a new read-only endpoint (cached art first; the first call per set warms the image cache), and the user's own deck cards take the slots of their rarity. After review the same cards kept looping, so each loop now assembles a new pack from a library: per-set pools (energy, common, uncommon, rare) over the deck's sets plus 12 recent sets, with 1–2 deck cards rotated in per pack (an ex or better can be the hit), no repeats within a pack and least-recently-shown cards first. The opening follows how collectors open a pack for suspense: the cards come out face down, the back 2–4 cards are cut to the front so the hits come last, the stack is turned face up, each card is peeled onto a loose pile on the right at a random angle, and the hit is drawn to the centre. The wrapper is now holographic: shifting rainbow foil, foil lines, glints, a gentle 3D sway and metallic crimps.
- **Judging criteria** — Demo (a believable, eye-catching wait during live research), creativity.
- **Where it lives** — `frontend/motion.js` (`packContents`, `loadPool`), `frontend/theme.css` (`.pk-foil`, `.pk-rev`), `GET /v1/cards/pack-pool` in `backend/app/api/routes.py`.
- **Deployment** — Local; branch `fix/jaime-J-31-realistic-pack`.
- **Verification** — `backend/tests/test_pack_pool.py` (2). Headless Chrome, replay mode: a pack held Basic Water Energy, 4 commons, 3 uncommons, a reverse-holo Charmander and the Charizard ex hit. Pack library: 7 consecutive packs (beginner deck, then a 1-card deck) all different, hits rotating across 151 and Obsidian Flames, deck cards appearing as guests; 0 broken images, no console errors. Decorative only.
- **Pitch evidence** — n/a (presentation).

### 2026-12-03 16:16 Helsinki — Landing-page cards add straight to the deck (J-32)

- **Decision and reason** — The landing page showed chase cards that did nothing when clicked. Now every card (the top-chase grid and the three hero cards) opens the deck builder with that card already in the deck, so a judge goes from "that card looks great" to research in two clicks. Added after the 16:00 freeze with the approval of Jaime (owner of `main` until the final freeze).
- **Judging criteria** — Demo (shorter path into the flow), creativity (collector-first entry).
- **Where it lives** — `frontend/landing.html|js|css` (card links `flow.html?add=<id>`), `frontend/flow.js` (boot adds the card once and cleans the URL; fallback lookup `GET /v1/cards/{card_id}`); branch `fix/jaime-J-32-landing-add`.
- **Deployment** — Local.
- **Verification** — `tests/test_landing.py::test_landing_cards_add_to_deck`; full `pytest -q` green. Headless Chrome, live mode: grid card added, reload doesn't duplicate it, hero card adds Charizard ex 199, direct `?add=` link adds through the lookup. Identity only; no prices shown.
- **Pitch evidence** — n/a (demo usability).

### 2026-12-03 16:42 Helsinki — Fix: no developer elements in the judged UI

- **Decision and reason** — Bug fix after the freeze: the deck page's navigation bar showed a DEV badge when testing shortcuts were set (`DEV_TOKENS`/`DEV_PRO`) and a "User" box (the dev login shortcut). Judges should see only the product. Both are gone from the UI; the backend shortcuts still work and `GET /v1/billing/plan` still reports them. A fresh demo user is set with `flow.html?user=<name>` (remembered in the browser). The "live · CREEM test mode" / "demo data" label stays: it is the required honesty label.
- **Judging criteria** — Demo (clean, product-only UI), honesty (data labels kept).
- **Where it lives** — `frontend/flow.html` (nav), `frontend/flow.js` (`?user=`, badge removed).
- **Deployment** — Local.
- **Verification** — `frontend/tests/nav_no_dev.test.js` (no dev markup in the nav; with the server reporting `dev: {pro, tokens}` no DEV element appears; `?user=` sets the user; unsafe names ignored; fails on the old code); real server with `DEV_*` empty and set: nav markup has no dev elements, backend reports Pro + 500 tokens when set; `pytest -q` 193 passed. Not checked visually in a browser.
- **Pitch evidence** — n/a.

### 2026-12-03 16:42 Helsinki — Bug fix: only read search results that are about this card

- **Decision and reason** — A shop search returned a hotel page, and a live check over all 10 demo cards found two more off-topic results: another card (Pidgeotto 017/165 returned for Pidgey 016/165) and a catch-all eBay listing ("Pokemon 151 Singles – Choose Your Card!"). Each one used to cost a token to read before the extraction check rejected it. Now `search_listings` drops a result unless its title, snippet or URL names the card (all name words, whole words) and shows its collector number or set name. It's deterministic, with no LLM, and costs no token.
- **Stock availability** — Checked end to end. The policy doesn't count sold-out offers, C2 and the research page exclude them (`sold_out`), and the basket refuses them (`out_of_stock`). The ranking still ranks them, so that's a request to Jaime (his file).
- **Judging criteria** — Sponsor integration (Keenable results are checked before spending on them), business logic (tokens are only spent on plausible listings).
- **Where it lives** — `backend/app/services/normalize.py` (`candidate_topic_problem`), `backend/app/agent/tools.py` (`search_listings`).
- **Deployment** — Local; branch `fix/bassel-keenable-topic-stock` → PR.
- **Verification** — Live Keenable searches for all 10 demo cards (eBay + shops): 278 results, **2 dropped (both off-topic), no real listing lost**. Tests: `test_research_cases.py::test_off_topic_search_results_are_dropped_before_reading` (hotel, other card, catch-all, real listing shapes kept) and `::test_search_listings_applies_the_topic_check`. Full `pytest -q` green.
- **Pitch evidence** — "The agent checks every search result is really the card before it spends anything reading it."

### 2026-12-03 16:46 Helsinki — Research token accounting verified end to end (J-34, bug check)

- **Decision and reason** — After the freeze we checked that the tokens a user pays for research are exactly the actions the agent ran. Tokens are reserved when research starts: Pro users' window first, then purchased tokens. Each successful action is charged at its listed cost, and failed actions are free. At the end, the unused tokens come back, and a failed job refunds everything. The balance and window the page shows equal the ledger. No ledger or runner mismatch was found. One message was wrong: a cancelled job said its tokens were all returned, but a cancel pays for the steps already done. It now shows the tokens used and returned.
- **Judging criteria** — Business logic (metered pricing that charges exactly the work done; failed work free), technical execution (ledger invariants under test), CREEM integration (the tokens CREEM sells are spent correctly).
- **Where it lives** — `backend/app/services/credits.py` (ledger), `backend/app/agent/runner.py` (per-action charge), `GET /v1/credits`, deck page progress text (`frontend/flow.js`).
- **Deployment** — Local; branch `fix/jaime-J-34-token-accounting`.
- **Verification** — `backend/tests/test_token_accounting.py`, 9 before/after balance tests through the API:
  - success, card and deck;
  - budget exhausted;
  - cancel while running, and before the job starts;
  - failure, card and deck;
  - Pro window used before purchased tokens;
  - a Pro job that fails.

  Full `pytest -q` green. **Live run** (Keenable + Claude, a Pro user on the 60-token window, 0 mocked steps):
  - card job: 9 of 12 tokens used;
  - deck job: 24 of 30 tokens used;
  - in both jobs, the step costs add up to the tokens used and to the ledger's charges, and the ledger returned exactly budget − used;
  - the window went 0 → 9 → 33 used, and purchased tokens were untouched.
- **Pitch evidence** — "Every token maps to one research step the agent actually did; unused tokens come back and failed research is free, and it's tested."

### 2026-12-03 16:47 Helsinki — Pack animation: TCG Express card back and a real reveal (J-33, fix)

- **Decision and reason** — Bug fix after the freeze. In the research animation the card covering the hit left as fast as every other card, so the reveal had no suspense, and the card backs still showed the old "CS" mark. The backs now carry the TCG Express name (foil frame, speed lines, emblem; a first version to iterate on), and the wrapper says "TCG Express". The deal is slower, and the last card over the hit lifts, hovers and trembles, slides aside just enough for the hit's glow to peek out, and only then flies off. **16:52 follow-up (J-33b):** the wait before the hit is shorter (about 1.9 s), and the hit shows no glow or holo until it is revealed, so nothing gives it away from under the cover card.
- **Judging criteria** — Demo (the live research wait holds attention), creativity.
- **Where it lives** — Deck page step 2 → `frontend/motion.js` (`playPack`), `frontend/theme.css` (J-33 block); branch `fix/jaime-J-33-pack-suspense`.
- **Deployment** — Local.
- **Verification** — `tests/test_pack_pool.py` (new test); full `pytest -q` green. Headless Chrome, replay mode: backs, tease, peek and hit frames captured in order. Headless Firefox: back, tease pose and peek glow render. Decorative only; start/stop and reduced-motion rules unchanged.
- **Pitch evidence** — n/a (presentation).

### 2026-12-03 16:48 Helsinki — Bug fix: shipping must be backed by the page

- **Decision and reason** — Audit of every recorded listing (24 pages from the live demo runs): each extracted shipping value matched its page. The model handled "calculated at checkout" (unknown), "free over $100" on an $8 card (unknown) and "free over $200" on a $318 card (free) correctly. But nothing in code checked it: a made-up amount, or "free" taken from a conditional banner, would have gone straight into the landed cost. Shipping now gets the same check as price. A stated amount must appear on the page; "free" needs the word free next to shipping/delivery/postage on the page; "free shipping on orders over $X" (or "$X+") doesn't apply when the card costs less than $X. A failed check makes shipping **unknown, never 0**, so the labeled estimate or the unknown-shipping exclusion applies, and the reason shows as a caveat.
- **Judging criteria** — Business logic (honest landed cost: unknown is never free), technical execution (code-side validation of LLM output).
- **Where it lives** — `backend/app/integrations/llm.py` (`_shipping_problems` in `validate_extraction`), `backend/app/agent/tools.py` (`build_offer`).
- **Deployment** — Local; branch `fix/bassel-shipping-audit` → PR.
- **Verification** — On the 24 recorded pages only hyped.cards is flagged (its "free shipping" claim isn't on the stored page; already excluded as another card); the demo numbers are unchanged. Tests: `test_research_cases.py::test_shipping_must_be_backed_by_the_page` (eBay formats, made-up amount, missing free claim, thresholds both ways, "$75+" form) and `::test_unbacked_shipping_becomes_unknown_in_the_offer`. Full `pytest -q` green.
- **Pitch evidence** — "We never assume free shipping: if the page doesn't back it up, the cost is unknown and we say so."
### 2026-12-03 16:51 Helsinki — Fix: outlier check without a catalog reference uses the median

- **Decision and reason** — The average asking price drives the “You save on the cards” figure. Without a catalog reference price (no market price for the card, another currency, or the catalog down), the 0.3×/3× suspected-wrong-item check was skipped, so one extreme listing could inflate the average and the claimed saving. Now the median of the comparable listings (at least 3) is the reference. A standard-deviation cutoff was considered and rejected: with 3–5 listings one extreme price inflates the deviation itself (with 3 points no value can be more than ~1.15 SD from the mean).
- **Judging criteria** — Business logic (savings can’t be inflated by one listing), technical execution (robust statistics for small samples).
- **Where it lives** — `backend/app/services/normalize.py` (`effective_reference`), used by the average, the best offer and the research page (`backend/app/agent/augmented.py`); rule text in `contracts/README.md` → C2 (D-15).
- **Deployment** — Local; PR awaiting Bassel’s approval (his module and contract rule).
- **Verification** — `tests/test_outlier_median.py` (4 tests: $300/$310/$1,200 → average $305 instead of $603; a $66.20 listing among ~$300 ones is never the best offer; the catalog reference still wins; 2 listings → no guess; C2 and the research page agree and their exclusion counts add up); `pytest -q` green. Demo numbers unchanged (no such outliers in today’s data); Charizard ex 199/165 replay: average $335.33 vs best $299.99.
- **Pitch evidence** — “One crazy listing can’t fake a saving: prices far from the market, or from the other listings, are set aside and shown, not averaged.”

### 2026-12-03 16:51 Helsinki — Fix: a best price above the average now says why (J-35)

- **Decision and reason** — In the demo deck, Charizard ex showed a best price of $5.40 above its $5.05 average, which looked like a bug. The best offer is deliberately the cheapest listing whose stated stock covers every copy wanted, so cheaper listings with less or unknown stock are skipped. The price table now shows "cheapest with 3+ in stock" on that row, with the cheaper price it skipped on hover.
- **Judging criteria** — Business logic (the price rule is explained where the number appears), demo (no number that looks wrong).
- **Where it lives** — Deck page → best prices table → `report.preview.lines[].best_note` from `backend/app/services/billing.py` (`_comparison`); chip in `frontend/flow.js`.
- **Deployment** — Local; branch `fix/jaime-J-35-best-price-note`.
- **Verification** — New test `test_best_above_cheaper_listings_explains_the_stock_rule`; full `pytest -q` green. Headless Chrome in replay mode (**demo data**): only the Charizard ex row shows the chip, with "Cheaper listings (from $4.80 each) state less stock or don't say". No console errors.
- **Pitch evidence** — n/a.

### 2026-12-03 16:58 Helsinki — Research pack in the Arctic Express winter style (J-34)

- **Decision and reason** — The pack animation now matches the event: the wrapper is the aurora night over snow from the Arctic Express key art, lettered "tcg express" in a slanted, streak-cut wide face like the event wordmark, and every card back shows the event's green train under the aurora. Presentation only, at Jaime's request after the freeze.
- **Judging criteria** — Demo, creativity (the wait during live research ties the product to the event's theme).
- **Where it lives** — Deck page step 2 → `frontend/motion.js`, `frontend/theme.css` (J-34 block), `frontend/img/pack-arctic.webp`, `frontend/img/card-back-arctic.webp`, `frontend/fonts/unbounded-900-latin.woff2` (OFL); credited in README.
- **Deployment** — Local.
- **Verification** — `pytest -q` green. Headless Chrome (replay mode) and Firefox: pack, train backs and the hit render, font loaded. Crops leave out the sponsor logos and event text. Decorative only; no data shown.
- **Pitch evidence** — n/a (presentation).

### 2026-12-03 17:04 Helsinki — Rebrand: CardScout is now TCG Express (J-36)

- **Decision and reason** — Jaime renamed the product TCG Express to match the Arctic Express event theme. Every page header now shows the event's train as the logo and the name in the event-style lettering; page titles, favicon, page copy, the API title and the README heading follow. Sponsor-facing identifiers (Keenable app title, User-Agent) and the CREEM test product names were left unchanged so nothing in the sponsor integrations changes after the freeze; logs and specs keep their history.
- **Judging criteria** — Demo, creativity (consistent identity with the event).
- **Where it lives** — `frontend/landing.html`, `flow.html`, `card.html`, `index.html`, `frontend/styles.css` (J-36 block), `frontend/img/logo-train.webp`, `backend/app/main.py`, `README.md`.
- **Deployment** — Local.
- **Verification** — `pytest -q` green; headless Chrome screenshots of the landing and deck pages, light and dark. Not yet renamed: the CREEM checkout page shows the product names from the CREEM test store ("CardScout Pro", token pack).

### 2026-12-03 17:04 Helsinki — Fix: CREEM webhooks were rejected; one fixed listener endpoint (J-37)

- **Decision and reason** — Testing the buy-tokens pipeline showed that real CREEM webhooks had been rejected since late morning. Every start of `creem listen` creates a temporary endpoint with a new signing secret, so the secret in `.env` no longer matched and the server refused the signed `checkout.completed`. Paid tokens still arrived, but only through the J-28 server-side check on the next balance read, which explains the popup that waited and the tokens that came late. `python run.py --creem` now uses one fixed CLI-mode endpoint, gives the server that endpoint's own secret (so the two can't drift) and warns if the CLI is logged in to another store. The credentials are never printed or committed.
- **Judging criteria** — CREEM integration (the signed webhook is again the primary grant path, with reconciliation as the backup), technical execution, demo (tokens appear right after payment).
- **Where it lives** — `run.py` (`creem_listener`, `creem_cli_key_matches`), `docs/sponsors.md` → CREEM → "Working local setup".
- **Deployment** — Local, CREEM test mode; fixed endpoint "CardScout run.py listener" in the team store.
- **Verification** — The secrets of the two old listener endpoints were compared with `.env` (without printing them): neither matched. The CLI key equals `CREEM_API_KEY`, and both products exist in that store. `run.py --creem` started on the fixed endpoint with the secret loaded from CREEM, and the listener attached. **Not yet verified live:** a paid checkout through the fixed endpoint, a declined card and a manual resend. Exactly-once and declined cases are covered by tests with simulated signed events.

### 2026-12-03 17:04 Helsinki — Bug fix: the median outlier check no longer drops genuine cheap offers

- **Decision and reason** — #56 made the outlier check use the median of the listings found when a card has no catalog price. That fixed inflated averages for expensive cards ($300, $310, $1,200), but for cheap cards it removed real offers. With Charmander's live prices (23¢ at PokePursuit with 11 in stock, 99¢, $1.00) the median is 99¢, so the genuine 23¢ offer was excluded as a "wrong item" and the best offer jumped to 99¢. Honest listings of a common often differ 3–4×. Now, below a $5 median, only the high side (> 3×) is checked; above $5, both sides are, as #56 intended. With a catalog price nothing changes.
- **Judging criteria** — Business logic (the cheapest real offer isn't hidden from the buyer), technical execution.
- **Where it lives** — `backend/app/services/normalize.py` (`effective_reference`, `low_side_check`, `_exclusion`), `backend/app/agent/augmented.py`; rule in `contracts/README.md` → C2 (D-15).
- **Deployment** — Local; branch `fix/bassel-median-min-price` → PR.
- **Verification** — `test_research_numbers.py`, 4 new tests: Charmander keeps 23¢ as best; a cheap card still drops a $50 listing; an expensive card keeps both sides; C2 and the research page agree. They fail on the previous `main` and pass now; #56's tests still pass; full `pytest -q` green. The demo numbers are unchanged (the demo cards have a catalog price).
- **Pitch evidence** — n/a.

### 2026-12-03 17:09 Helsinki — Brand lettering matches the card art (J-38)

- **Decision and reason** — The header name now uses the same lettering as the pack and card backs (lowercase, slanted, white with an icy glow) on a small aurora-night badge with the train logo, so it reads in light and dark mode. On the card back, "tcg" sits above the train and "express" below it, in headlight gold with a navy outline so both stand out against the sky and snow. **17:13 (J-39):** "TCG" is now in capitals on the pack and the card back, and the card-back lettering is white with the same navy outline.
- **Judging criteria** — Demo, creativity (one consistent identity).
- **Where it lives** — `frontend/styles.css`, `frontend/theme.css` (J-38 blocks), `frontend/motion.js`, page headers in `frontend/*.html`.
- **Deployment** — Local.
- **Verification** — `pytest -q` green; headless Chrome screenshots of all four page headers, dark mode, and the card back.
- **Pitch evidence** — n/a.

### 2026-12-03 17:17 Helsinki — Fix: sold-out offers are no longer ranked (J-38)

- **Decision and reason** — Bassel found that the card ranking could put a sold-out listing first, while the deck basket already skipped it. Ranking now excludes offers with no stock, or flagged sold out, and lists them as "sold out". Listings that don't state their stock are still ranked.
- **Judging criteria** — Business logic (a buyer is never pointed at an offer they can't buy).
- **Where it lives** — `backend/app/optimizer/ranking.py` (`rank_offers`); card report ranking and the deck page's "sources not used" (reason shown as "sold out").
- **Deployment** — Local; branch `fix/jaime-J-38-soldout-ranking`.
- **Verification** — New test with Bassel's repro, `test_sold_out_offers_are_excluded_not_ranked` (the sold-out offer was cheapest, and is now excluded); full `pytest -q` green.

### 2026-12-03 17:18 Helsinki — Cleaner navigation bar (J-40)

- **Decision and reason** — The nav bar is reduced to the brand and the user's tokens/plan: the "Pokémon · US · USD" chip and the "live · CREEM test mode" pill are gone. The replay warning ("demo data · simulated payments") and "API offline" still show, so replayed or simulated data is never presented as live. The header reads "TCG express", and "TCG" on the card back sits closer to the train.
- **Judging criteria** — Demo (a cleaner first screen) without weakening the honesty labels.
- **Where it lives** — `frontend/*.html`, `frontend/flow.js`, `frontend/app.js`, `frontend/styles.css`, `frontend/theme.css`.
- **Deployment** — Local.
- **Verification** — `pytest -q` green (2 new tests, including the demo-data warning staying in replay mode); headless Chrome screenshots in live mode.
- **Pitch evidence** — n/a.

## Judge presentation

### Round 1 · 90-second pitch and demo, then 90-second Q&A

| Time | Show or say |
| --- | --- |
| 0:00–0:15 | Deck builders overpay: the cheapest card isn't the cheapest basket once shipping across sellers counts, and collectors buy on thin evidence. |
| 0:15–1:10 | Buy credits (CREEM test checkout → balance updates after the verified webhook) → run research on Charizard ex 151 #199 → live Keenable steps with reason codes and credits → (if time) paste a 3-card deck. |
| 1:10–1:30 | Ranked offers with landed cost, seller evidence and links, or the basket total vs the baseline. Players pay per optimization, collectors per report. |

**Q&A prep** — Hardest decision: a deterministic policy instead of LLM planning (auditability, injection safety). Pricing assumption: 50 credits = €4.99 until measured. Known limitations: eBay data comes from indexed copies and may be stale (labeled); asking prices aren't sales history; single currency.  
**Fallback** — `USE_MOCKS=true` labeled replay; recording link _TBD_.

### Final · 2 minutes 30 seconds

Expand Round 1 with one engineering proof point (CP-SAT matches brute force; concurrent jobs can't overspend credits) and one concrete pricing example (a 10-card deck uses ~35 credits ≈ €3.50 against the measured savings). Rehearse with the deployed build.
