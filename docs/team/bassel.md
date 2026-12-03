# Bassel
> Only Bassel (or their agent) edits this file. Update it with every commit.

- **Role:** A1: research agent + Keenable + catalog + LLM extraction · **Sponsor tool owner:** Keenable
- **Owns directories:** `backend/app/agent/`, `backend/app/integrations/keenable.py`, `backend/app/integrations/catalog.py`, `backend/app/integrations/llm.py`, `backend/app/services/normalize.py` (+ `backend/fixtures/replay_deck.json`)
- **Last updated:** 17:12

## Context: what my part does
- **Input:** confirmed `catalog_id`s + quantity + constraints + token budget (reserved by the API, D-14).
- **Output:** offers with evidence + the event log (runner report); the shared research result **C2** `GET /v1/research/{job_id}/augmented` and the per-card research page **C2b** `GET /v1/research/{job_id}/cards/{card_id}` (both free once researched).
- **Who uses it:** the flow page summary + Riccardo's research page (B-13); Jaime's ranking/basket read the runner offers.
- **Fixtures:** `USE_MOCKS=true` or a failed live call → the **labeled replay** `backend/fixtures/replay_deck.json` (recorded live runs of the demo deck + card A; refresh with `cd backend && python -m app.agent.capture_replay`), else `demo_fixtures.json`. Always labeled `mocked`/`fixture`.

## How it works (current)
1. `search_listings`: Keenable search, `ebay` (ebay.com `/itm/` only) and `shops` (US shops in USD; price guides and non-US domains excluded via `exclude_domains`).
2. `extract_listing`: Keenable fetch → Claude JSON-schema extraction → code checks: price must be on the page, `match_card` (number, printed total, **language**), **image check** (photo of another card → not this card).
3. `policy.next_action`: deterministic; counts only offers the ranking can use, alternates eBay/shops, max 2 pages per shop, suspicious snippets last.
4. `investigate_seller` / `find_comparables`: Keenable search, links only, no verdicts; aggregates labeled as not sales.
5. Research numbers (D-15): `normalize.average_asking_price` + `best_qualifying_listing` (same currency, clearly this card, in stock; 0.3×/3× reference outliers never set the average or win; best = cheapest whose stated stock covers the quantity). Built into C2/C2b by `agent/augmented.py`.

## Definition of done: met
- Live `sv3pt5-199`, budget 12: 4 ranked offers from eBay + US shops (target ≥3) ✓; budget 3 vs 12 differ ✓ (`test_budget_changes_action_count`); live deck: complete basket, 0 mocked ✓.

## Milestones
- All met: 11:40 first live run · 12:24 live yield · 14:26 C2 signed off · 14:36 C2 endpoint · 15:12 labeled replay · 15:18 edge cases · 15:49 research page endpoint · 16:00 freeze.

## Now
- **After the 16:00 freeze: bug fixes only** (`fix/` branches). All my board tasks are DONE: B-01, B-05a, B-06, B-07, B-09 (+ B-09a re-scoped), B-10, B-10a, B-12, B-18. B-13 (research page UI) handed over to Riccardo, merged.
- **Post-freeze bug list (17:12):** nav dev items ✅ Riccardo #50 · shipping ✅ me #53 · token accounting ✅ Jaime #55 · Keenable topic check ✅ me #51 (stock in ranking: open, Jaime) · buying tokens: Jaime (#63 webhook endpoint) · pack animation ✅ Jaime #45/#54. Nothing of mine is open.
- Not working on the demo (Riccardo/Jaime own it). `.env`: `DEV_TOKENS`/`DEV_PRO` cleared 16:12.

## Done
- 17:08 Fix: the no-reference median outlier check (#56, merged without my review) no longer drops a cheap card's genuine cheapest offer: below a $5 median only the > 3× side is checked (PR #62, approved by Riccardo).
- 16:50 Fix: shipping is checked against the page like price; unbacked or conditional 'free' shipping becomes unknown, never 0 (PR #53).
- 16:45 Fix: off-topic search results (other cards, catch-all listings, non-card pages) are dropped before any token is spent reading them (PR #51).
- 16:15 Fix: a paid unlock (`PAY_PER_REPORT=true`, level `basket`) no longer gets 402 on C2 / the research page (Riccardo's repro, PR #47).
- 16:05 Fix: a listing whose photo is another card is excluded (hyped.cards $115 on card A, Riccardo's find, PR #44); card A replay re-captured live.
- 15:55 Fix: card ranking gets the catalog market price, so the $66.20 eBay Charizard is flagged and ranked last (Jaime's request, PR #40).
- 15:51 Fix: readable research page text ($0.23 money format, "An eBay listing (item …)") (PR #37).
- 15:49 B-12: research page endpoint, verified live (PR #32). 15:40 B-18: C2b contract (PR #31, D-17).
- 15:27 B-09a re-scoped as superseded by D-14 + B-09 (with Jaime).
- 15:18 B-10: research edge cases end to end (PR #27).
- 15:12 B-10a: labeled live replay + capture tool; a catalog fallback now labels a report `mixed` (PR #19).
- 14:48 B-09: C2 endpoint, verified live (PR #16).
- 14:26 B-01: C2 signed off, builder rules D-15 (PRs #6, #12).
- 14:09 B-06 + B-07: average asking price + best qualifying listing (PR #7).
- 13:41 B-05a + live yield: card 1 → 4 usable offers, Japanese printings rejected (PR #2).
- 11:33 Live extraction unblocked (`condition` schema, Jaime's blocker); 11:40 Keenable + Anthropic keys verified live.
- 10:10 v0 of every function (lead agent).

## Log
<!-- Newest first: - HH:MM <branch if any> — <what changed and why> (files: <paths>) -->
- 17:12 fix/bassel-brief-1710 — brief: bug-list status, Done times = merge times, Riccardo's median-review request closed (#56 merged by Jaime before review; follow-up #62 merged) (files: docs/team/bassel.md)
- 17:04 fix/bassel-median-min-price — follow-up to #56 (merged without my review): the median outlier fallback dropped genuine cheap offers (live Charmander 23¢/99¢/$1.00 → the real 23¢ excluded); below a $5 median only the > 3× side is checked now; C2 + research page consistent; 4 tests (files: backend/app/services/normalize.py, backend/app/agent/augmented.py, backend/tests/test_research_numbers.py, contracts/README.md, JUDGING_LOG.md)
- 16:48 fix/bassel-shipping-audit — shipping audit of all 24 recorded pages: every extracted value matched its page; added code checks like the price check (amount on page, 'free' backed by the page, 'free over $X' not applied below $X) → unbacked shipping becomes unknown, never 0 (files: backend/app/integrations/llm.py, backend/app/agent/tools.py, backend/tests/test_research_cases.py, JUDGING_LOG.md)
- 16:42 fix/bassel-keenable-topic-stock — bug fix: search results that don't name this card (+ number or set) are dropped before reading (`normalize.candidate_topic_problem`); live check over 10 demo cards: 2 of 278 dropped (Pidgeotto 017 for Pidgey 016, a 'Choose your card' listing), no real listing lost. Stock: policy/C2/basket already exclude sold-out; ranking doesn't → request to Jaime (files: backend/app/services/normalize.py, backend/app/agent/tools.py, backend/tests/test_research_cases.py, JUDGING_LOG.md)
- 16:18 fix/bassel-brief-tidy — brief brought up to date after the freeze: Now/Done/Next/Requests rewritten, stale items closed (files: docs/team/bassel.md)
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
**Post-freeze bug fixes (allowed):**
- Riccardo's optional request: when pokemontcg.io fails in `resolve_card`, take the card identity from `app.api.card_search.get(card_id)` (local card DB) instead of the demo fixture. Robustness for the live demo (the catalog returned 500s today).

**Known limitations (honest, not bugs):**
- Deck saving on the recorded data is $0: each card's cheapest offer is at a different shop. A saving needs shops carrying several deck cards.
- Many listings don't state stock or shipping; the best offer then prefers a listing with stated stock, and unknown shipping uses the labeled $4.99 estimate in deck mode.
- eBay pages come from Keenable's indexed copies (age shown); prices are asking prices, not sales.

**After the hackathon (P1 on the board, not started):** B-11 persist evidence per card, B-14 price history via Keenable time machine (`keenable.search(query_time=…)` verified: Charizard ex 199/165 $186.20 in Nov 2024), B-15 price chart, B-16 explain calculations in the UI, B-17 provenance tests. Parked ideas: buy/wait signal, shop age via time machine, tournament deck → cart, Keenable monitors. Keenable SELECT has no API-key REST endpoint (MCP or x402 only).

## Blocked
- (none)

## Requests to others
<!-- Format: [open|done] To <name>: <what you need> (why, by when) -->
- [done 17:12] From Riccardo: review the median-fallback PR (#56) → reviewed: it dropped genuine cheap offers; #56 was merged by Jaime before my review; fixed in #62 (approved by Riccardo, merged 17:08).
- [open] To Jaime + Riccardo: please wait for the owner's review before merging changes to someone else's code or decision (CLAUDE.md: shared/other person's dir → teammate approves first). (17:12)
- [open, still 17:12] To Jaime (bug): `ranking.rank_offers` ranks sold-out offers (quantity 0, caveat `out_of_stock`), even first. Repro: rank_offers([offer qty 0 $10, offer qty 2 $12], {currency: USD}) → ranked [soldout, instock]. The basket already excludes them (`out_of_stock`); please exclude them in ranking the same way. (16:42)
- [open, still 17:12] To Jaime: please tick off your old requests to me in `jaime.md` (5 still shown open); all are done (condition schema 11:33, Japanese printings 12:24, B-01 14:26, B-18 15:40, `reference_minor` 15:55).
- [open] To Riccardo: tick off your replay request in `riccardo.md` (done 15:12, PR #19).
- [open] To Riccardo (optional, after the hackathon): `POST /v1/research` could accept the C1 `basket_id` and store it in `job.input`; C2 then uses it instead of `research_<job_id>` (the builder already reads it).
- [done 16:15] To Riccardo: approve PR #47 (402 after paying) → merged.
- [done 15:49] To Riccardo: approve PR #32 (B-12 route) → merged. [done 14:48] B-09 route (PR #16) → merged.
- [done 15:40] To Riccardo: C2b contract PR #31 → merged (D-17).
- [done 15:55] To Jaime: outlier ranking → solved by passing `reference_minor` (PR #40).
- [done 14:45] To Riccardo: document `keenable.search(exclude_domains, query_time)` → PR #17.
- [done 14:26] To Riccardo + Jaime: C2 review notes → D-15 (PR #6).
