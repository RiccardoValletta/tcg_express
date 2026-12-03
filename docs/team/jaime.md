# Jaime
> Only Jaime (or their agent) edits this file. Update it with every commit.

- **Role:** A2: CREEM + credit ledger + optimizer/ranking · **Sponsor tool owner:** CREEM
- **Owns directories:** `backend/app/integrations/creem.py`, `backend/app/services/credits.py`, `backend/app/optimizer/`
- **Last updated:** 11:24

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
- **Next up:** build the accepted "Pay-per-optimization unlock" backend (`docs/contracts.md`): `CREEM_PRODUCT_OPTIMIZATION`, `PAY_PER_REPORT`, locked preview, `checkout {job_id}`, webhook unlock once, tests.
- **Objective 2:** one CREEM test checkout selling **one paid deck optimization** (one-time product). Server-side verified webhook unlocks **that job's report exactly once**. Full wallet/packs, metering, subscriptions are deferred. Suggested: reuse the existing exactly-once webhook path; send `job_id` in checkout `metadata`/`request_id`; report stays locked (`402 payment_required`) until paid. Propose the API change to Riccardo (contract owner) first.
- **Objective 3:** basket + card/shipping totals + difference vs baseline; keep `tests/test_optimizer.py` (brute force) green.
## Done
- Optimizer: sold-out offers listed as `out_of_stock`; an empty basket is `infeasible` (never "optimal, total 0"); 3 new tests. Live deck probe: with a labeled $4.99/order estimate the captured live offers give a full basket $20.52 vs baseline $22.51.
- `run.py` (repo root): one cross-platform launcher for everyone: `python run.py` (live), `--mock`, `--creem`, `--test`, `--reload`, `--open`.
- CREEM test mode set up: test key, product (`CREEM_PRODUCT_CREDITS_SMALL`), webhook secret via `creem listen --forward-to http://localhost:8000/v1/webhooks/creem`.
- **First live CREEM test payment verified (11:00):** real checkout → card 4111… → signed `checkout.completed` forwarded → `verified=1, outcome=granted` → balance 0 → 50. No code changes needed; payload shape matched `process_creem_event`.
- v0 written by the lead agent; webhook/ledger/optimizer tests written.
## Log
<!-- Newest first: - HH:MM <branch if any> — <what changed and why> (files: <paths>) -->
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
- [open] To Bassel (**blocker for live demo**): `llm.py` SCHEMA `condition` → `{"anyOf":[{"type":"string","enum":["NM","LP","MP","HP","DMG","graded"]},{"type":"null"}]}`. Today every live `extract_listing` fails with Anthropic 400 "Enum value 'NM' does not match declared type ['string','null']". With that patch (tested in memory only) a deck run gave 9 live offers, 0 mocked.
- [open] To Bassel: `match_card` accepted Japanese printings (SV2a) as English 151 `sv3pt5-6` (match 1.0 / 0.8, `ebay.com/itm/115845870627`, `/236301939052`). Reject when language/set says Japanese.
- [done 11:19] To Riccardo: UI deck run should send `constraints.shipping_unknown: "estimate", shipping_estimate_minor: 499` (US single-card shipping assumption, already shown as "shipping estimated" chip). With "exclude", most live shop offers drop out (shops rarely state shipping) and the basket is partial with no savings.
- [done 11:19, accepted as "Pay-per-optimization unlock" in contracts.md] To Riccardo (contract proposal): per-job unlock: `POST /v1/billing/checkout {pack:"deck_optimization", job_id}` → webhook unlocks that job once; `GET /v1/research/{id}` withholds `report.basket` with `locked: true` until then.
- [open] To Riccardo: `run.py` is at the repo root (you own `scripts/` and `README.md`). OK to link it from the README "Run it" section, or move it to `scripts/`? (so a fresh clone finds it, before 16:00)
