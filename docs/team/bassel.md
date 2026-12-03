# Bassel
> Only Bassel (or their agent) edits this file. Update it with every commit.

- **Role:** A1: research agent + Keenable + catalog + LLM extraction · **Sponsor tool owner:** Keenable
- **Owns directories:** `backend/app/agent/`, `backend/app/integrations/keenable.py`, `backend/app/integrations/catalog.py`, `backend/app/integrations/llm.py`, `backend/app/services/normalize.py`
- **Last updated:** 13:58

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
1. **B-01** sign off C2 (`AugmentedBasket`/`Research`/`Listing`). Gate G1 needs it; B-18 and B-09 wait on it. Review notes to raise (see Requests):
   - `Listing.unit_price_minor` and `vendor_id` are required, but runner offers can have `price_minor: null` (price not on page) and `seller_key: null` (eBay without seller name). Builder rule: skip unpriced offers (count them as excluded); vendor fallback `ebay:item:<id>`.
   - Average over "allowed conditions": most eBay extractions have `condition: null`. Proposal: include unknown condition, and say so in `notes`.
   - Mean is skewed by suspicious outliers (e.g. $66.20 vs ~$300). Proposal: exclude listings < 0.3× or > 3× the catalog reference from the average, counted in `excluded_listing_count`.
   - **Source lock (Jaime, J-18 / revised D-10):** prices stay free, the source (vendor identity + listing URL) is paid (Pro, or $1.00 per card via CREEM). Propose: `Listing.listing_url`, `vendor_id`, `vendor_name` nullable + `source_locked: bool`, lock keyed by `research_job_id` + `card_id`; applies to C2 and C2b. Unlock state from `billing.unlocked_cards(session, job_id)`, Pro from `billing.plan(session, user_id)["plan"] == "pro"` (on main after Jaime's PR #4). Contract change goes on `docs/contract-c2-source-lock`, merged first.
2. ~~B-06 + B-07~~ done 13:58: `normalize.average_asking_price`, `normalize.best_qualifying_listing` (PR pending merge).
3. **B-09** (+ **B-09a**: free research via `billing.research_is_free(mode)`, PR #4) `GET /v1/research/{job_id}/augmented` → `AugmentedBasket` built from the job's offers (builder in `runner.py`; route in Riccardo's `routes.py`: ask first). Unblocks G3 (Jaime's quote, J-03).
4. **B-18** define C2b `CardResearchPage` (contract branch `docs/contract-c2b`, merged first), then **B-12** endpoint; **B-13** UI is in Riccardo's `frontend/` (D-12).
5. **B-10a** capture a good live deck run as `backend/fixtures/replay_deck.json` (`_meta.kind="replay"`), runner prefers it (Riccardo's request). **B-10** research fixture cases.
## Done
- 13:58 B-06 average asking price + B-07 best qualifying listing (helpers + 12 tests, reproduce the C2 fixture).
- v0 of every function written by the lead agent (keyless Keenable verified live at 10:15).
- 11:33 `llm.py` condition schema fixed (Jaime's blocker); pytest green. Verified live at 11:40.
- 11:40 Keenable key + Anthropic key verified; live card job `sv3pt5-199` ran end to end with 0 mocked steps.
- 12:24 Live yield: card 4 ranked offers (eBay + shops); demo deck complete optimal basket, 0 mocked; Japanese printings rejected.
## Log
<!-- Newest first: - HH:MM <branch if any> — <what changed and why> (files: <paths>) -->
- 13:58 feat/bassel-B-06-07-average-best — B-06 average asking price + B-07 best qualifying listing as pure helpers on C2 listings, D-14 rules (unknown condition included + noted, 0.3×/3× reference outliers excluded and never best); 12 tests incl. exact C2 fixture numbers (files: backend/app/services/normalize.py, backend/tests/test_research_numbers.py, TASKS.md, JUDGING_LOG.md)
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
- [open] To Riccardo: document optional `keenable.search(exclude_domains, query_time)` args in `docs/contracts.md` (merged in PR #2; backward compatible).
- [open] To Riccardo: B-09 needs a route `GET /v1/research/{job_id}/augmented` in `routes.py` (your file). OK if I add it in my PR as a thin call to a builder in `runner.py`, with your approval on the PR? (by 15:00)
- [open] To Riccardo + Jaime: C2 review notes for B-01 (unpriced/sellerless offers, null condition in the average, outlier exclusion, source lock fields), see Now → 1. Agree or object by 14:15, then I sign off G1 for C2.
