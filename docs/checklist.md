# Implementation checklist (running)

## First objectives (10:21)
- [ ] O1 live offers: demo deck, US/USD, eBay + 1 shop via Keenable, normalized, links, shipping labels (Bassel)
- [ ] O2 one CREEM test checkout → verified webhook → unlock one optimization report once (Jaime)
- [ ] O3 basket + totals + baseline diff; brute-force test green (Jaime)
- [ ] O4 labeled replay from captured live offers (Bassel capture, Riccardo wiring)

## P0
- [x] Repo scaffolding, team docs, contracts, sponsor runbook, ADRs
- [x] Sponsor docs verified (Keenable keyless search+fetch live ✓; CREEM docs ✓; catalog live ⚠ flaky)
- [x] Data model (spec §7) + SQLite/Postgres engine
- [x] Keenable adapter · catalog adapter (retries) · LLM structured extraction with code validation
- [x] Deterministic policy + bounded runner (budget/time/action/cancel limits, reason codes, fixture fallback)
- [x] Credit ledger (grant/reserve/consume/release/refund, idempotent, locked)
- [x] CREEM checkout + verified webhook (exactly-once per checkout) + mock checkout
- [x] CP-SAT basket + baseline + ranking
- [x] API v1 per contract, typed errors, ownership checks, idempotent research, rate limits
- [x] Tests: optimizer vs brute force, ledger concurrency, webhook duplicates, ownership, budgets→action counts, injection
- [ ] **Human:** `pip install` + `pytest -q` green (agent sandbox can't install)
- [ ] **Human:** CREEM sandbox + product + webhook secret (`scripts/sponsor_check.py creem --create-sandbox --create-product`)
- [ ] **Human:** `ANTHROPIC_API_KEY` in `.env` → `sponsor_check.py anthropic`
- [ ] First live single-card run (USE_MOCKS=false) → check extraction quality on 5 real pages (Bassel)
- [ ] TCGdex catalog fallback + cache `get_card` (Bassel)
- [ ] Lovable frontend: search → research progress → report/basket → wallet (Riccardo)
- [ ] Public deploy + CREEM webhook registration (Riccardo/Jaime)
- [ ] Replay fixture "Load last run" + demo script rehearsal

## P1
- [ ] Alembic initial migration (autogenerate from `models/orm.py`)
- [ ] SSE progress stream (polling works now)
- [ ] Live shop fetch (`max_age_hours: 0`) for non-blocking shops; per-host rate limiting
- [ ] Seller investigation: parse feedback numbers from independent pages
- [ ] Mirror ledger to CREEM Customer Credits; reconciliation job
- [ ] FX normalization; saved research list; more marketplaces

## Assumptions
- USD default currency (most observed listings are US eBay/shops).
- Unknown stock = 1 available copy (labeled).
- Signup bonus credits = 0 by default (`SIGNUP_BONUS_CREDITS` to enable for demos).
