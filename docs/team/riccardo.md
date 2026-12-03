# Riccardo
> Only Riccardo (or their agent) edits this file. Update it with every commit.

- **Role:** Lead: API/orchestration, Lovable frontend, infra, fixtures, scripts, docs, pitch · **Sponsor tool owner:** —
- **Owns directories:** `backend/app/api/`, `backend/app/models/`, `backend/app/{main,config,db}.py`, `backend/app/services/deck_parser.py`, `backend/fixtures/`, `frontend/`, `infra/`, `scripts/`, `docs/` (except others' briefs), `.kiro/`, `README.md`
- **Last updated:** 16:51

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
- Task board (`TASKS.md`, R- rows), in order: R-05a search endpoint tests → R-06a search loading state → R-04b live partial search → R-03a TCGdex fallback; then R-05b (card detail) and R-08 (deck page sends C1, needs Bassel's B-01).
- Housekeeping from Jaime's requests: owned-dirs + reading list in `CLAUDE.md`/project brief (D-12), log Jaime's API additions in `docs/contracts.md`, review Jaime's edits to `routes.py`/`schemas.py`/`conftest.py`.
## Done
- 16:42 fix: nav shows no developer elements (DEV badge, user box removed; `?user=` sets the demo user); backend DEV_* overrides unchanged.
- 15:40 B-13 (from Bassel): per-card research page `/app/card.html` (C2b), linked from the summary.
- 15:23 R-09: search + deck validation tests (ambiguous printings, variants, catalog down, duplicate add, latency).
- 15:16 R-05b: `GET /v1/cards/{card_id}` → CanonicalCard.
- 15:14 R-06a: "Searching…" indicator + stale search answers dropped (Node test of the real flow.js).
- 15:04 R-08: deck page sends a C1 basket; research keeps basket_id for C2; fixed 422 handler crash.
- 14:59 R-11a: app preloads the top 1000 card images on start (demo, 80% newest, 20% chase); 1000/1000 cached here.
- 14:35 R-11: card image cache (`/v1/cards/{id}/image`, pokemontcg.io → TCGdex fallback, prefetch script); deck page uses it.
- 14:20 R-05a: 8 endpoint tests for `/v1/cards/search` (local DB, quotas, demo mode, labeled fallback).
- 14:00 R-10: local card database (20,776 English cards, 282 KB) + instant partial search for `/v1/cards/search` and `/v1/deck/parse`; replaces R-04b.
- 13:37 R-02: C1 (card + basket format, incl. card identity D-13) signed off; real producer `app/api/canonical.py` + 5 tests.
- Repo pushed, teammates added. Scaffolding, sponsor verification, backend v0, tests, docs.
## Log
- 16:51 fix/riccardo-outlier-median-fallback — outlier check falls back to the median of ≥3 listings when there is no catalog reference (one extreme asking price no longer inflates the average and the saving); PR awaits Bassel (normalize.py, augmented.py are his) (files: backend/app/services/normalize.py, backend/app/agent/augmented.py, backend/tests/test_outlier_median.py, contracts/README.md, TASKS.md, JUDGING_LOG.md)
- 16:42 fix/riccardo-nav-dev-elements — removed the DEV badge (Jaime's J-23) and the User box from the deck page nav; demo user via `flow.html?user=`; video script step 3 updated (files: frontend/flow.html, frontend/flow.js, frontend/tests/nav_no_dev.test.js, frontend/tests/harness.js, docs/video_script.md, JUDGING_LOG.md)
- 16:02 docs/video-script — 2-min video script (token model, live Keenable + CREEM test checkout, shot list, voice-over, fallbacks) (files: docs/video_script.md)
- 15:47 docs/contract-cards-chase — reviewed Jaime's #33 after the fact (public rate-limited chase endpoint, escaped landing page, CTA → flow.html): OK; documented /v1/cards/chase + landing redirect; approved Bassel's #32 (B-12) (files: docs/contracts.md)
- 15:40 feat/riccardo-B-13-research-page — per-card research page rendering C2b, sample-file fallback labeled, summary links (files: frontend/card.html, frontend/card.js, frontend/fixtures/card_research_page.demo.json, frontend/flow.js, frontend/tests/research_page.test.js, TASKS.md, JUDGING_LOG.md)
- 15:35 — R-12 not possible: pokemontcg.io closed new registrations (API deprecated); PR #30 closed unmerged (files: TASKS.md)
- 15:23 feat/riccardo-R-09-search-basket-validation — validation tests for search + deck list; shared Node harness for frontend tests (files: backend/tests/test_search_validation.py, frontend/tests/harness.js, frontend/tests/deck_add.test.js, frontend/tests/search_race.test.js, TASKS.md)
- 15:16 feat/riccardo-R-05b-card-detail — card detail endpoint returning a C1 CanonicalCard (files: backend/app/api/routes.py, backend/tests/test_card_detail.py, docs/contracts.md, TASKS.md)
- 15:14 feat/riccardo-R-06a-search-loading — search loading state, latest-query-wins; frontend Node tests run from pytest (files: frontend/flow.js, frontend/flow.css, frontend/tests/search_race.test.js, backend/tests/test_frontend_js.py, TASKS.md)
- 15:04 feat/riccardo-R-08-basket-handoff — C1 basket from the deck page (basket.js) → POST /v1/research {basket}; basket_id kept for C2 (Bassel's request); 422 handler no longer crashes on custom validator errors (files: frontend/basket.js, frontend/flow.js, frontend/flow.html, backend/app/api/schemas.py, backend/app/api/routes.py, backend/app/main.py, backend/tests/test_basket_handoff.py, docs/contracts.md, contracts/README.md, TASKS.md, JUDGING_LOG.md)
- 14:59 feat/riccardo-R-11a-preload-images — background preload of 1000 card images at startup + `--top N`; new env PRELOAD_CARD_IMAGES; tests pin it to 0 (files: backend/app/api/card_images.py, backend/app/main.py, scripts/prefetch_card_images.py, backend/tests/test_card_images.py, backend/tests/conftest.py, .env.example, TASKS.md, JUDGING_LOG.md)
- 14:44 docs/contract-keenable-search-args — documented keenable.search exclude_domains/query_time (Bassel's request); approved Bassel's PR #16 (B-09 route in routes.py) (files: docs/contracts.md)
- 14:35 feat/riccardo-R-11-image-cache — card image cache served from our disk, TCGdex fallback, prefetch script, flow.js cardImg; new env CARD_IMAGE_DIR (files: backend/app/api/card_images.py, backend/app/api/routes.py, scripts/prefetch_card_images.py, frontend/flow.js, backend/tests/test_card_images.py, .env.example, README.md, docs/contracts.md, TASKS.md, JUDGING_LOG.md)
- 14:20 feat/riccardo-R-05a-search-tests — search endpoint tests: hit, empty, 422, local vs upstream rate limits, demo mode, catalog-down labeled fallback / 502 (files: backend/tests/test_search_api.py, TASKS.md)
- 14:00 feat/riccardo-R-10-local-card-db — local card database from pokemontcg-data (API deprecated, offline 2027-03-01): instant offline partial search, no upstream quota; new data file + build script (files: scripts/build_card_db.py, backend/fixtures/cards_en.json.gz, backend/app/api/card_search.py, backend/app/api/routes.py, backend/tests/test_card_search.py, docs/contracts.md, README.md, TASKS.md)
- 13:37 feat/riccardo-R-02-c1-signoff — signed off C1; live catalog gives set_code "MEW", so set_id now comes from the catalog id and the printed code is a manufacturer alias; producer + tests (files: backend/app/api/canonical.py, backend/tests/test_canonical.py, contracts/README.md, TASKS.md)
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
- [open] To Bassel: review/approve the median-fallback PR (D-15 revision; your `normalize.py`/`augmented.py`).
- [open] To Bassel: optional: when pokemontcg.io fails in `resolve_card`, use `app.api.card_search.get(card_id)` for the card identity (same shape, `reference_prices: []`) instead of the fixture fallback. The API goes offline 2027-03-01.
- [open] To Jaime: implement the backend of the accepted "Pay-per-optimization unlock" contract (docs/contracts.md); tell me when it's on main and I'll switch the UI.
- [done 14:59, PR #19] To Bassel: make `runner._fixtures()` prefer `backend/fixtures/replay_deck.json` (your captured live offers) over `demo_fixtures.json` when it exists, so the fallback replays real captured data (Objective 4).
