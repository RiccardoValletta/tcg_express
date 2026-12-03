# Jaime
> Only Jaime (or their agent) edits this file. Update it with every commit.

- **Role:** A2: CREEM + credit ledger + optimizer/ranking · **Sponsor tool owner:** CREEM
- **Owns directories:** `backend/app/integrations/creem.py`, `backend/app/services/credits.py`, `backend/app/services/billing.py` (new 11:51), `backend/app/optimizer/`, `run.py`
- **Last updated:** 14:46

## Context: what my part does
- **Input:** checkout requests, CREEM webhooks, job reservations/consumption; offers + demand + constraints · **Output:** balances, verified grants, `BasketResult` / ranking per `docs/contracts.md`
- **Who calls me / who uses my output:** API routes (Riccardo) and the runner (Bassel). The UI shows wallet, basket and savings.
- **Fixtures:** `USE_MOCKS=true` → `/v1/billing/mock-pay/{id}` simulates a paid checkout through the same grant path.

## Plan per function
1. `creem.create_checkout`: `POST test-api.creem.io/v1/checkouts` with `request_id` = our checkout session. Refuses non-test keys.
2. `creem.verify_signature`: HMAC-SHA256 hex of the raw body vs `creem-signature`.
3. `credits.*`: append-only ledger; reserve/consume/settle with user-row lock; idempotency keys.
4. `basket.solve`: CP-SAT, per-item vs per-order shipping, stock, budget, max sellers, labeled partial solution.
5. `ranking.rank_offers`: hard constraints, then weighted score; reliability/risk/completeness kept separate.

## Definition of done
- Real CREEM test payment (card 4111…) → webhook verified → +50 credits exactly once (replaying the same event or a manual resend gives no double grant). `pytest tests/test_optimizer.py tests/test_credits.py` green.

## Milestones
- 10:30 sandbox store + product + webhook secret · 11:30 live test payment · 12:00 e2e-green · 14:00 optimizer constraints in UI · 16:00 freeze

## Now
- **J-20 done** on `feat/jaime-J-20-tokens` (PR pending Riccardo's review: routes/conftest). Business model D-14: signup tokens → CREEM token packs or CREEM subscription with a rolling 5 h token window.
- Next eligible: **J-03** checkout quote (C3→C4) against the C2 fixture; J-19 (more CREEM value, P1).
- Demo machine `.env`: `PAY_PER_REPORT=false` (set here 14:05), `SIGNUP_BONUS_CREDITS` > 0 (e.g. 20) so new users get tokens.
## Done
- J-20 token model: window-first reservation, expiry of unused window, failed jobs free, `GET /v1/credits` window; live subscription verified (window 60 → 0, then purchased tokens, then 402). New env: `MOCK_PAYMENTS`, `WINDOW_TOKENS`, `WINDOW_HOURS`.
- J-18 per-card source unlock: built + verified live 13:55, then superseded by D-14 (PR #4 closed, branch kept).
- 13:11 Task board + contracts: `TASKS.md` (R/B/J tasks reconciled with the code, gates, decision log, handoff notes), `AGENTS.md` protocol, `contracts/` v1 (C1–C5 models, fixtures, JSON Schemas, 14 contract tests). J-01 (CREEM can't charge for cards), J-02 done.
- Branch `feat/jaime-demo-flow`: new page `/app/flow.html` (deck search + list with quantities → best prices table with delivery row and manual vs ours savings → embedded CREEM checkout / simulated pay → summary with seller buy links, Pro upsell). Browser-checked end to end in mock mode (headless Chrome, no console errors).
- **Pay-per-optimization backend** (contract 11:19 + plans): free deck research with job-only allowance; locked preview (`report.preview`: per-card market vs best unit price, items, delivery, our total vs baseline, savings, fee quote; no sellers/URLs); `POST /v1/billing/checkout {job_id}` (CREEM `custom_price` = quoted fee); webhook unlocks once (`unlocked` / `duplicate_unlock`); Pro subscription `POST /v1/billing/subscribe`, `GET /v1/billing/plan`, `subscription.*` events; fee engine `FEE_MODEL=flat|percent_of_savings`; free unlock shows basket links only (`FREE_UNLOCK_SHOWS_LINKS`), Pro sees every offer. 8 tests. CREEM test products created (IDs in `.env`).
- Optimizer: sold-out offers listed as `out_of_stock`; an empty basket is `infeasible` (never "optimal, total 0"); 3 new tests. Live deck probe: with a labeled $4.99/order estimate the captured live offers give a full basket $20.52 vs baseline $22.51.
- `run.py` (repo root): one cross-platform launcher for everyone: `python run.py` (live), `--mock`, `--creem`, `--test`, `--reload`, `--open`.
- CREEM test mode set up: test key, product (`CREEM_PRODUCT_CREDITS_SMALL`), webhook secret via `creem listen --forward-to http://localhost:8000/v1/webhooks/creem`.
- **First live CREEM test payment verified (11:00):** real checkout → card 4111… → signed `checkout.completed` forwarded → `verified=1, outcome=granted` → balance 0 → 50. No code changes needed; payload shape matched `process_creem_event`.
- v0 written by the lead agent; webhook/ledger/optimizer tests written.
## Log
- 14:46 feat/jaime-J-23-dev-overrides — DEV_TOKENS / DEV_PRO testing shortcuts with a DEV badge; new env names in .env.example (files: backend/app/services/credits.py, backend/app/services/billing.py, frontend/flow.js, backend/tests/test_dev_overrides.py, backend/tests/conftest.py, .env.example, TASKS.md)
- 14:28 feat/jaime-J-22-token-page — demo page matches D-14: token balance + top-ups, no fee/pay step, links public after research; open deck reports carry the price summary; run.py --mock signup tokens (files: frontend/flow.js, frontend/flow.html, backend/app/services/billing.py, backend/tests/test_billing.py, run.py, TASKS.md, JUDGING_LOG.md)
- 14:10 integration/checkpoint-1 — synced main: merged PR #1 (R-02 C1 sign-off) + PR #7 (B-06/B-07 average + best listing), PR #6 builder rules without the source lock (D-15); tag checkpoint-1 (files: contracts/README.md, backend/app/contracts.py, contracts/schemas/, TASKS.md, JUDGING_LOG.md)
- 14:09 feat/jaime-J-20-tokens — J-20 token business model (D-14): subscription window spent before purchased tokens, unused window expires, failed work free; `/v1/credits` shows the window; live CREEM subscription verified; `MOCK_PAYMENTS` switch (files: backend/app/services/credits.py, backend/app/services/billing.py, backend/app/api/routes.py, backend/tests/test_tokens.py, backend/tests/conftest.py, run.py, .env.example, TASKS.md, JUDGING_LOG.md)
- 14:00 — D-14 decided with the team; claimed J-20; J-18 superseded, PR #4 closed (files: TASKS.md)
- 13:53 feat/jaime-J-20-page-identity — J-21 (was J-20) mobile layout fixes for the new theme (CSS only) + rebased on main (files: frontend/theme.css, TASKS.md)
- 13:46 feat/jaime-J-20-page-identity — page identity v1: holo-foil theme (light/dark) + waiting animations in new files, flow.js untouched (files: frontend/theme.css, frontend/motion.js, frontend/flow.html, TASKS.md, JUDGING_LOG.md)
- 13:24 — decisions recorded: D-10 (free summary with links; Jaime reworks CREEM, J-18), D-12 interim (local demo catalog until Riccardo's search engine), D-13 card identity (name + unique id + manufacturer/seller aliases); C2b per-card research page placeholder for Bassel (B-18); branch-per-feature rule in AGENTS.md (files: backend/app/contracts.py, contracts/, backend/tests/test_contracts.py, TASKS.md, AGENTS.md, JUDGING_LOG.md)
<!-- Newest first: - HH:MM <branch if any> — <what changed and why> (files: <paths>) -->
- 13:11 — planning brief → shared task board + module contracts v1 (proposed) so branches can develop independently (files: TASKS.md, AGENTS.md, contracts/, backend/app/contracts.py, backend/tests/test_contracts.py, CardScout_Agent_Task_Planning_Brief.md, JUDGING_LOG.md)
- 12:09 feat/jaime-demo-flow — 10-card local demo catalog (added Pikachu #25, Mew ex #151 with replay offers); `GET /v1/cards/demo-catalog` (mock mode) so the flow page filters locally (partial name/set/number/rarity match) instead of spending the search quota (`.env` FREE_DAILY_SEARCHES=3 caused 'Too many searches'); depth slider follows deck size (files: backend/fixtures/demo_fixtures.json, backend/app/api/routes.py, frontend/flow.js, frontend/flow.html, backend/tests/test_billing.py)
- 11:59 feat/jaime-demo-flow — demo flow page for the pay-per-optimization contract; `ui=flow` return target for the embedded checkout; run.py --mock raises the search limit (files: frontend/flow.html, frontend/flow.js, frontend/flow.css, backend/app/api/routes.py, backend/app/api/schemas.py, run.py, JUDGING_LOG.md)
- 11:52 — pay-per-optimization unlock + Pro plan + switchable fee engine; new env vars FEE_*, CREEM_PRODUCT_SUBSCRIPTION, FREE_UNLOCK_SHOWS_LINKS (files: backend/app/services/billing.py, services/credits.py, integrations/creem.py, api/routes.py, api/schemas.py, tests/test_billing.py, tests/conftest.py, .env.example, JUDGING_LOG.md)
- 11:24 — rebased on Riccardo's unlock contract + shipping-estimate UI; requests marked done; next = unlock backend (files: docs/team/jaime.md)
- 11:15 — optimizer: out_of_stock reason, empty basket = infeasible; live deck probe findings → requests to Bassel/Riccardo (files: backend/app/optimizer/basket.py, backend/tests/test_optimizer.py, JUDGING_LOG.md)
- 11:07 — cross-platform local launcher (venv + deps + uvicorn + optional creem listen; strips foreign PYTHONPATH) so the team can test branches with one command (files: run.py, docs/team/jaime.md)
- 11:00 — CREEM test mode live: real checkout + signed webhook granted 50 credits once; JUDGING_LOG CREEM row refreshed (files: docs/team/jaime.md, JUDGING_LOG.md)
- 10:10 — v0 scaffold by lead agent (files: integrations/creem.py, services/credits.py, optimizer/*)
## Next
- Replay the same event from the dashboard/CLI to prove `duplicate` live (covered in tests, not yet live).
- Measure cost per action from `report.metrics` → validate pricing (ADR-006).
- P1: reconciliation (`GET` checkout) + CREEM Customer Credits mirror.
## Blocked
- (none)
## Requests to others
- [open] To Riccardo (**review**, J-20 touches your files): `api/routes.py` (`create_research`: subscribers reserve via `credits.reserve_with_window`; `GET /v1/credits` adds `plan`, `window`, `spendable`; billing routes use `billing.mock_payments()`), `tests/conftest.py` (pins `MOCK_PAYMENTS`, `WINDOW_*`). Contract update for `docs/contracts.md` (D-14): `GET /v1/credits` → `{available, reserved, spent, plan: free|pro, window: null|{limit, used, remaining, hours, next_free_at}, spendable, packs}`; research for subscribers spends the window first; the per-optimization unlock section is retired (PAY_PER_REPORT off). UI: token balance + window, "Buy tokens", "Subscribe"; drop the pay-to-unlock step.
- [obsolete 14:00, D-14] All earlier requests about the pay-per-optimization unlock, the per-card unlock and C2 `source_locked` fields.
- [open] To Riccardo: sign off contract C1 incl. card identity D-13 (TASKS.md R-02). D-10 decided by Jaime 13:24; D-12 decided as interim (local demo catalog until your search engine): please update the owned-dirs lists in `CLAUDE.md`/project brief. Please add `TASKS.md` + `contracts/README.md` to the session-start reading list in `CLAUDE.md` (owner-only file); `AGENTS.md` already says it.
- [open] To Bassel: define the per-card research page contract C2b (TASKS.md B-18, placeholder `AugmentedItem.research_page_url`); your deliverable = card list + best-source link per card + per-card research page, all free (D-10).
- [open] To Bassel: sign off contract C2 (TASKS.md B-01): average = mean of comparable asking prices, best listing = lowest qualifying unit price covering the quantity. Your next eligible tasks: B-01, B-05a, then B-06/B-07.
- [open] To Riccardo (**review**, I touched your files): `api/routes.py` (research endpoints call `billing.gate_report`; `create_research` uses `credits.sponsor_research` when `PAY_PER_REPORT` + deck; new `/v1/billing/subscribe`, `/v1/billing/plan`; `billing_return` passes `kind`/`job_id` through), `api/schemas.py` (`ResearchCreated.locked`, `CheckoutRequest.job_id`), `tests/conftest.py` (pins `PAY_PER_REPORT=false`, empty product IDs so `.env` can't leak into tests).
- [open] To Riccardo (contract additions to log): `report.preview.lines[] {card_id, name, image_url, quantity, market_unit_minor, market_source, best_unit_minor, avg_unit_minor, items_minor, fulfilled, missing}` + `items_minor, delivery_minor, shipping_estimated, market_total_minor`; `report.access {level: preview|basket|full, plan, fee {fee_minor, currency, model, waived, why}}`; `GET /v1/billing/plan`, `POST /v1/billing/subscribe`; checkout response adds `fee`, `job_id`; webhook outcomes `unlocked|duplicate_unlock|subscribed|subscription_updated`.
- [open] To Riccardo: **approve/merge branch `feat/jaime-demo-flow`**. It also adds 2 demo cards to your `backend/fixtures/demo_fixtures.json` (pure addition, same shape, `_meta.demo_catalog` label) and `GET /v1/cards/demo-catalog` in `routes.py` (mock mode only). Frontend: new files only in `frontend/`: `flow.html`, `flow.js`, `flow.css`; `app.js`/`index.html` untouched). It implements the UI spec below as a separate page; fold it into the main app or link it as you prefer. Also adds `CheckoutRequest.ui` and `?ui=flow` on `/v1/billing/subscribe` + `/v1/billing/return` (redirects to `/app/flow.html`).
- [ref] UI spec (implemented on the branch): 1) Deck page: card search bar on top (`GET /v1/cards/search`), results add to a list below with quantity steppers (later: min condition). 2) Research page: same list; table "Card · Market price · Best price found" from `report.preview.lines`, extra row "Delivery (all sellers)" = `delivery_minor` (chip if `shipping_estimated`), then "Manual search: baseline_total_minor · CardScout: basket_total_minor · You save: savings_minor", fee line from `report.access.fee`, button "Continue to payment". 3) Pay: `POST /v1/billing/checkout {job_id}` → show `checkout_url` in an **iframe** (CREEM sends `frame-ancestors *`), poll `GET /v1/research/{id}` until `report.locked` is false (the success redirect lands inside the iframe at `/app/?checkout=returned&kind=optimization&job_id=…`: if `window.top !== window`, `postMessage` to the parent). Mock mode: "Simulate payment" button. 4) Summary: savings + seller-grouped basket with buy links. 5) Plan badge from `GET /v1/billing/plan`, "Go Pro" → `POST /v1/billing/subscribe`.
- [open] To Bassel (**blocker for live demo**): `llm.py` SCHEMA `condition` → `{"anyOf":[{"type":"string","enum":["NM","LP","MP","HP","DMG","graded"]},{"type":"null"}]}`. Today every live `extract_listing` fails with Anthropic 400 "Enum value 'NM' does not match declared type ['string','null']". With that patch (tested in memory only) a deck run gave 9 live offers, 0 mocked.
- [open] To Bassel: `match_card` accepted Japanese printings (SV2a) as English 151 `sv3pt5-6` (match 1.0 / 0.8, `ebay.com/itm/115845870627`, `/236301939052`). Reject when language/set says Japanese.
- [done 11:19] To Riccardo: UI deck run should send `constraints.shipping_unknown: "estimate", shipping_estimate_minor: 499` (US single-card shipping assumption, already shown as "shipping estimated" chip). With "exclude", most live shop offers drop out (shops rarely state shipping) and the basket is partial with no savings.
- [done 11:19, accepted as "Pay-per-optimization unlock" in contracts.md] To Riccardo (contract proposal): per-job unlock: `POST /v1/billing/checkout {pack:"deck_optimization", job_id}` → webhook unlocks that job once; `GET /v1/research/{id}` withholds `report.basket` with `locked: true` until then.
- [open] To Riccardo: `run.py` is at the repo root (you own `scripts/` and `README.md`). OK to link it from the README "Run it" section, or move it to `scripts/`? (so a fresh clone finds it, before 16:00)
