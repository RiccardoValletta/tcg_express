# Riccardo
> Only Riccardo (or their agent) edits this file. Update it with every commit.

- **Role:** Lead: API/orchestration, Lovable frontend, infra, fixtures, scripts, docs, pitch · **Sponsor tool owner:** —
- **Owns directories:** `backend/app/api/`, `backend/app/models/`, `backend/app/{main,config,db}.py`, `backend/app/services/deck_parser.py`, `backend/fixtures/`, `frontend/`, `infra/`, `scripts/`, `docs/` (except others' briefs), `.kiro/`, `README.md`
- **Last updated:** 10:10

## Context: what my part does
- **Input:** user actions in the web app · **Output:** HTTP API per `docs/contracts.md`, the UI, deploy, demo
- **Who calls me / who uses my output:** everyone builds against `contracts.md`; judges see the UI.
- **Fixtures:** `USE_MOCKS=true` runs the full flow offline, including mock checkout.

## Plan per function
1. Lovable app (see `frontend/README.md` for the prompt): Search → Card research → Deck import → Progress → Report/Basket → Wallet.
2. Deploy backend (Render/Railway/Fly free tier or AWS only if cheaper) with Postgres (Supabase) + `PUBLIC_BASE_URL`.
3. Supabase auth wiring (`SUPABASE_JWT_SECRET`).
4. Demo script + replay fixture + pitch.

## Definition of done
- Fresh clone → README commands → demo inputs A and B work in the browser with live Keenable + CREEM test mode, no mock badge on must-have steps.

## Milestones
- 09:40 push scaffolding · 11:00 Lovable screens on fixtures · 12:00 e2e-green · 15:00 deploy · 16:00 freeze + video

## Now
- UI for the accepted unlock flow: deck → research → locked preview (totals + savings, no links) → Pay €1.99 → unlocked basket. Waiting on Jaime's backend; build against the contract.
- Local UI done (`frontend/`, at `/app/`): test with live data once Bassel/Jaime land; record the video at 16:30.
- Update `docs/contracts.md` for Jaime's paid-unlock endpoint once agreed; wire the replay (Objective 4).
## Done
- 14:00 R-10: local card database (20,776 English cards, 282 KB) + instant partial search for `/v1/cards/search` and `/v1/deck/parse`; replaces R-04b.
- Repo pushed, teammates added. Scaffolding, sponsor verification, backend v0, tests, docs.
## Log
- 14:00 feat/riccardo-R-10-local-card-db — local card database from pokemontcg-data (API deprecated, offline 2027-03-01): instant offline partial search, no upstream quota; new data file + build script (files: scripts/build_card_db.py, backend/fixtures/cards_en.json.gz, backend/app/api/card_search.py, backend/app/api/routes.py, backend/tests/test_card_search.py, docs/contracts.md, README.md, TASKS.md)
<!-- Newest first: - HH:MM <branch if any> — <what changed and why> (files: <paths>) -->
- 12:21 — demo = Jaime's flow page: beginner-deck button, open timeline with reason codes + Keenable tags, / → flow (files: frontend/flow.*, backend/app/main.py)
- 12:19 — live lookup: set-code map, parallel + cached deck check (75 s → 7 s), release DB lock before network calls (files: backend/app/api/routes.py, deps.py, services/deck_parser.py)
- 11:19 — accepted pay-per-optimization contract; UI deck request now uses labeled shipping estimate $4.99; run.py linked in README (files: docs/contracts.md, frontend/app.js, README.md)
- 11:17 — "Suggest a beginner deck" button (Charizard ex / Pidgeot ex core) + synthetic replay offers (files: frontend/*, backend/fixtures/demo_fixtures.json)
- 11:01 — "Show last result" (GET /v1/research-latest) for demo safety + test (files: backend/app/api/routes.py, frontend/*, backend/tests/test_api.py)
- 10:58 — Lovable dropped; local deck-flow UI served at /app/, billing return redirects into it (files: frontend/*, backend/app/main.py, backend/app/api/routes.py)
- 10:28 — deps installed, pytest 52 passed; JUDGING_LOG updated (files: JUDGING_LOG.md, docs/checklist.md)
- 10:10 — scaffolding + backend v0 by lead agent (files: everything)
## Next
- Lovable: generate UI against `docs/contracts.md` + `frontend/fixtures/`.
- Confirm official rubric and pitch timing.
## Blocked
- (none)
## Requests to others
- [open] To Bassel: optional: when pokemontcg.io fails in `resolve_card`, use `app.api.card_search.get(card_id)` for the card identity (same shape, `reference_prices: []`) instead of the fixture fallback. The API goes offline 2027-03-01.
- [open] To Jaime: implement the backend of the accepted "Pay-per-optimization unlock" contract (docs/contracts.md); tell me when it's on main and I'll switch the UI.
- [open] To Bassel: make `runner._fixtures()` prefer `backend/fixtures/replay_deck.json` (your captured live offers) over `demo_fixtures.json` when it exists, so the fallback replays real captured data (Objective 4).
