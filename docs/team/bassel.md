# Bassel
> Only Bassel (or their agent) edits this file. Update it with every commit.

- **Role:** A1: research agent + Keenable + catalog + LLM extraction · **Sponsor tool owner:** Keenable
- **Owns directories:** `backend/app/agent/`, `backend/app/integrations/keenable.py`, `backend/app/integrations/catalog.py`, `backend/app/integrations/llm.py`, `backend/app/services/normalize.py`
- **Last updated:** 16:09

## Context: what my part does
- **Input:** confirmed `catalog_id`s + quantity + constraints + credit budget · **Output:** `Offer[]` with evidence, and the event log, per `docs/contracts.md`
- **Who calls me / who uses my output:** `runner.run_job` is started by the API (Riccardo); offers go to Jaime's `ranking.rank_offers` / `basket.solve`.
- **Fixtures:** with `USE_MOCKS=true` the runner uses `backend/fixtures/demo_fixtures.json`; on a live failure it falls back to it **labeled** `mocked`.

## Plan per function
1. `search_listings`: Keenable search, variant `ebay` (`site:ebay.com`, `/itm/` only) and `shops` (excludes price guides/TCGplayer/Cardmarket). Fallback: fixture.
2. `extract_listing`: Keenable fetch (stored copy) → Claude JSON-schema extraction → `validate_extraction` (price must be in the page) → `match_card` (collector number + printed total must match) → Offer.
3. `investigate_seller`: Keenable search for independent mentions; links only, no verdicts.
4. `find_comparables`: price-guide pages labeled as aggregates (not sales).
5. `policy.next_action`: heuristics + reason codes; keep it deterministic.

## Definition of done
- `USE_MOCKS=false`: research on `sv3pt5-199` with budget 12 returns ≥3 live offers from ≥2 source families (eBay + a shop) with URLs and `observed_at`; budget 3 vs 12 gives different action counts.

## Milestones
- 11:00 first live extraction ✓ · 12:24 live yield ✓ · 14:15 B-01 sign-off · 15:00 B-06/B-07 + B-09 (C2 endpoint) · 15:45 B-18 + B-10a replay · 16:00 freeze

## Now
Source of truth for tasks: `TASKS.md` (B- rows). Order follows dependencies; all P0.
1. ~~B-01~~ done 14:26: C2 signed off, builder rules = D-15 (PR #6, merged at checkpoint-1).
2. ~~B-06 + B-07~~ done 13:58: `normalize.average_asking_price`, `normalize.best_qualifying_listing` (PR #7 merged).
3. ~~B-09~~ done 14:36: `GET /v1/research/{job_id}/augmented` → C2 (`agent/augmented.py`); PR awaits Riccardo's approval (route in `routes.py`). B-09a re-scoped 15:27: superseded under D-14 (tokens via `reserve_with_window`; C2 results free), DONE.
4. ~~B-18~~ + ~~B-12~~ done 15:37: C2b contract (PR #31) + `GET /v1/research/{job_id}/cards/{card_id}`; **B-13** (UI) handed over to Riccardo (his frontend), claimed by him.
5. ~~B-10a~~ done 14:59: `backend/fixtures/replay_deck.json` (live deck + card A, 0 mocked), runner prefers it, labeled replay. ~~B-10~~ done 15:17: research edge cases end to end (`test_research_cases.py`).
## Done
- 15:37 B-18 + B-12: per-card research page contract (C2b) and endpoint; C2 links to it.
- 15:17 B-10: edge cases (duplicate, wrong language, stale, missing price, other/unsupported currency, empty search) tested end to end through C2.
- 14:59 B-10a: labeled live replay captured (deck + card A), offline replay identical to the live runs; catalog fallback now labels a report `mixed`.
- 14:36 B-09: C2 producer + endpoint; live deck run returns valid C2 with 0 mocked steps.
- 14:26 B-01: C2 signed off (D-15 builder rules, no payload change); G1 C2 ticked.
- 13:58 B-06 average asking price + B-07 best qualifying listing (helpers + 12 tests, reproduce the C2 fixture).
- v0 of every function written by the lead agent (keyless Keenable verified live at 10:15).
- 11:33 `llm.py` condition schema fixed (Jaime's blocker); pytest green. Verified live at 11:40.
- 11:40 Keenable key + Anthropic key verified; live card job `sv3pt5-199` ran end to end with 0 mocked steps.
- 12:24 Live yield: card 4 ranked offers (eBay + shops); demo deck complete optimal basket, 0 mocked; Japanese printings rejected.
## Log
<!-- Newest first: - HH:MM <branch if any> — <what changed and why> (files: <paths>) -->
- 16:09 fix/bassel-c2-paid-access — bug fix (Riccardo's repro): with PAY_PER_REPORT=true a paid free-plan unlock (level `basket`) got 402 on /augmented and /cards/{card}; both now follow the report gate (only an unpaid preview is locked; links-hidden fee config stays locked) (files: backend/app/api/routes.py, backend/tests/test_augmented.py)
- 16:02 fix/bassel-image-identity — bug fix (Riccardo's find): a listing whose product image is another card's catalog image is identity-unconfirmed (`normalize.image_identity_conflict`, `image_shows_other_card:<set>/<n>`); card A replay re-captured live (11 live, 0 mocked): hyped.cards $115 excluded, C2 best tier1games $325; deck saving re-checked: still $0 (cheapest offers at different sellers) (files: backend/app/services/normalize.py, backend/app/agent/tools.py, backend/fixtures/replay_deck.json, backend/tests/test_research_cases.py, JUDGING_LOG.md)
- 15:54 fix/bassel-ranking-reference — card mode passes the catalog market price to `rank_offers` (Jaime's request): card A's $66.20 eBay listing now flagged `price_far_below_market` and ranked last (files: backend/app/agent/runner.py)
- 15:46 feat/bassel-B-12-research-page — B-12 verified live (3 pages valid, = C2, Keenable evidence); explanation text: $ money format, readable eBay seller (files: backend/app/agent/augmented.py, JUDGING_LOG.md)
- 15:37 feat/bassel-B-12-research-page — B-12: C2b page builder + route `GET /v1/research/{job_id}/cards/{card_id}`, C2 `research_page_url` set; 3 tests (files: backend/app/agent/augmented.py, backend/app/api/routes.py, backend/tests/test_research_page.py, TASKS.md, JUDGING_LOG.md)
- 15:35 docs/contract-c2b-research-page — B-18: C2b `CardResearchPage` proposed (model, fixture, schema, contract test, README, D-17); needs Jaime + Riccardo approval (files: backend/app/contracts.py, contracts/, backend/tests/test_contracts.py, TASKS.md)
- 15:27 — B-09a re-scoped with Jaime: superseded by D-14 + B-09, marked DONE (files: TASKS.md, docs/team/bassel.md)
- 15:17 feat/bassel-B-10-research-cases — B-10: end-to-end edge-case test through runner → C2; builder merges duplicates + notes stale page copies (>30 days) (files: backend/tests/test_research_cases.py, backend/app/agent/augmented.py, TASKS.md)
- 14:59 feat/bassel-B-10a-live-replay — B-10a: capture tool `agent/capture_replay.py`, replay_deck.json (live deck + card A), runner overlays replay + 'Replay:' limitation; resolve_card fallback counted as mocked; conftest pins tests to synthetic fixtures; 3 tests (files: backend/app/agent/{capture_replay,runner}.py, backend/fixtures/replay_deck.json, backend/tests/{test_replay,conftest}.py, TASKS.md, JUDGING_LOG.md)
- 14:36 feat/bassel-B-09-augmented — B-09: C2 builder (`agent/augmented.py`) + route `GET /v1/research/{job_id}/augmented` (owner 404, 409 unfinished, 402 locked); 7 tests; live deck run valid C2, 0 mocked (files: backend/app/agent/augmented.py, backend/app/api/routes.py, backend/tests/test_augmented.py, TASKS.md, JUDGING_LOG.md)
- 14:26 feat/bassel-B-01-c2-signoff — B-01 done: C2 sign-off line in contracts/README.md changelog, G1 C2 ticked (files: contracts/README.md, TASKS.md, docs/team/bassel.md)
- 14:10 docs/contract-c2-source-lock — PR #6 revised per Jaime + Riccardo: source lock removed (D-14 tokens only), builder rules kept as D-15 + 'no reference → skip outlier check'; rebased on main (files: contracts/README.md, TASKS.md, docs/team/bassel.md)
- 13:58 feat/bassel-B-06-07-average-best — B-06 average asking price + B-07 best qualifying listing as pure helpers on C2 listings, D-15 rules (unknown condition included + noted, 0.3×/3× reference outliers excluded and never best); 12 tests incl. exact C2 fixture numbers (files: backend/app/services/normalize.py, backend/tests/test_research_numbers.py, TASKS.md, JUDGING_LOG.md)
- 13:50 — brief re-planned against TASKS.md (B-01 → B-06/07 → B-09 → B-18/B-12 → B-10a); claimed B-01; added Jaime's source-lock request (J-18) to the C2 review (files: docs/team/bassel.md, TASKS.md)
- 13:33 feat/bassel-B-05a-live-yield — rebased on contracts v1/task board; B-05a marked DONE in TASKS.md; pytest 83 passed, `run.py --mock` demo deck OK (files: TASKS.md, JUDGING_LOG.md)
- 12:24 — live yield fix: policy counts only rankable offers, balances eBay/shops, caps per host, deprioritizes junk/implausible snippets; US/USD shop query with Keenable exclude_domains; match_card rejects other-language printings (Jaime's request). Card 1→4 ranked; deck basket complete, 0 mocked (files: backend/app/agent/{policy,tools,runner}.py, integrations/keenable.py, services/normalize.py, tests/test_units.py, JUDGING_LOG.md)
- 11:40 — keys verified (Keenable keyed + Anthropic); first fully live card job: 10 live actions, 0 mocked, but only 1 ranked offer (files: JUDGING_LOG.md)
- 11:33 — fix `condition` schema (anyOf string-enum|null): Anthropic 400 made every live extraction fail, per Jaime's request (files: backend/app/integrations/llm.py, JUDGING_LOG.md)
- 10:10 — v0 scaffold by lead agent (files: backend/app/agent/*, integrations/{keenable,catalog,llm}.py, services/normalize.py)
## Next
- After the P0s above (P1, needs approval before 16:00): **B-14** history via Keenable time machine (`keenable.search(query_time=…)` works with our key, verified 11:55: Charizard ex 199/165 $186.20 at superanimestore, Nov 2024), then B-15 chart, B-16 explain calculations, B-11 persist evidence.
- Quality, if time: `price_far_below_reference` caveat at extraction (the $66.20 eBay case); a shop search for shops carrying several deck cards (live deck savings were $0).
- Ideas parked (not on the board): buy/wait `market_signal`, shop age via time machine, tournament deck → cart, Keenable monitors (pitch only). SELECT has no API-key REST endpoint (MCP or x402 only): not for the backend.
- Dropped: TCGdex fallback (R-03 by Riccardo covers catalog retries + local demo catalog).
## Blocked
- (none)
## Requests to others
<!-- Format: [open|done] To <name>: <what you need> (why, by when) -->
- [done 15:40] To Riccardo: C2b contract PR #31 approved and merged (D-17).
- [open] To Riccardo: approve PR #32 (B-12 route in `routes.py`) before 16:00.
- [done 15:54] To Jaime: outlier ranking → solved by passing `reference_minor` from the runner (your request, PR fix/bassel-ranking-reference).
- [done] To Riccardo: runner prefers `replay_deck.json` over demo fixtures (B-10a, your request).
- [done 14:45] To Riccardo: document optional `keenable.search(exclude_domains, query_time)` args in `docs/contracts.md` → done in PR #17.
- [open] To Riccardo: please approve the B-09 route `GET /v1/research/{job_id}/augmented` in `routes.py` (thin wrapper, 17 lines) on the B-09 PR.
- [open] To Riccardo: C2 `basket_id` falls back to `research_<job_id>` because `POST /v1/research` doesn't carry the C1 `basket_id`. Optional: accept `basket_id` in the research request and store it in `job.input`; the builder already reads it.
- [done 14:26] To Riccardo + Jaime: C2 review notes for B-01 → D-15, approved and merged (PR #6).
