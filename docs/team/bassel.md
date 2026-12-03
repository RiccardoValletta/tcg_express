# Bassel
> Only Bassel (or their agent) edits this file. Update it with every commit.

- **Role:** A1: research agent + Keenable + catalog + LLM extraction · **Sponsor tool owner:** Keenable
- **Owns directories:** `backend/app/agent/`, `backend/app/integrations/keenable.py`, `backend/app/integrations/catalog.py`, `backend/app/integrations/llm.py`, `backend/app/services/normalize.py`
- **Last updated:** 13:33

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
- 11:00 first live extraction on 5 real pages · 12:00 e2e-green · 14:00 TCGdex fallback + extraction-quality fixes · 16:00 freeze

## Now
- **Objective 1 (see project_brief → First objectives):** live offers for the demo deck from eBay + one shop via Keenable, destination US/USD; normalized identity, price, stock, seller, known shipping; source links; shipping assumptions labeled.
- **Objective 4:** after a good live run, save the captured offers as a labeled replay `backend/fixtures/replay_deck.json` (same shape as `demo_fixtures.json`, `_meta.kind = "replay"`, capture timestamp). You own that file.
- Fix live offer yield (see Next), then run the demo deck live and capture `replay_deck.json`.
## Done
- v0 of every function written by the lead agent (keyless Keenable verified live at 10:15).
- 11:33 `llm.py` condition schema fixed (Jaime's blocker); pytest green. Verified live at 11:40.
- 11:40 Keenable key + Anthropic key verified; live card job `sv3pt5-199` ran end to end with 0 mocked steps.
- 12:24 Live yield: card 4 ranked offers (eBay + shops); demo deck complete optimal basket, 0 mocked; Japanese printings rejected.
## Log
<!-- Newest first: - HH:MM <branch if any> — <what changed and why> (files: <paths>) -->
- 13:33 feat/bassel-B-05a-live-yield — rebased on contracts v1/task board; B-05a marked DONE in TASKS.md; pytest 83 passed, `run.py --mock` demo deck OK (files: TASKS.md, JUDGING_LOG.md)
- 12:24 — live yield fix: policy counts only rankable offers, balances eBay/shops, caps per host, deprioritizes junk/implausible snippets; US/USD shop query with Keenable exclude_domains; match_card rejects other-language printings (Jaime's request). Card 1→4 ranked; deck basket complete, 0 mocked (files: backend/app/agent/{policy,tools,runner}.py, integrations/keenable.py, services/normalize.py, tests/test_units.py, JUDGING_LOG.md)
- 11:40 — keys verified (Keenable keyed + Anthropic); first fully live card job: 10 live actions, 0 mocked, but only 1 ranked offer (files: JUDGING_LOG.md)
- 11:33 — fix `condition` schema (anyOf string-enum|null): Anthropic 400 made every live extraction fail, per Jaime's request (files: backend/app/integrations/llm.py, JUDGING_LOG.md)
- 10:10 — v0 scaffold by lead agent (files: backend/app/agent/*, integrations/{keenable,catalog,llm}.py, services/normalize.py)
## Next
- **High:** suspicious cheap offers can rank first when the budget runs out before `anomalous_price` investigation (e.g. eBay Charizard ex 199/165 at $66.20). Consider a `price_far_below_reference` caveat at extraction.
- **High:** deck savings were $0: each card's cheapest offer is at a different seller. Add a shop search that finds shops carrying several deck cards, so the basket can group them.
- Time-machine price history in `find_comparables` + shop age in `investigate_seller` (agreed plan, step 2).
- Ask Riccardo: `market_signal` field in the contract + UI (buy/wait).
- Ask Riccardo to document the new optional `keenable.search(exclude_domains, query_time)` args in contracts.md.
- **High:** TCGdex fallback in `catalog.py` (pokemontcg.io failed 2 of 3 calls at 10:10) + cache `get_card`.
- Prefer live fetch (`max_age_hours: 0`) for shop hosts, stored copy for eBay; show freshness.
- Shop query quality: add Shopify-style `/products/` preference; per-host dedupe.
## Blocked
- (none)
## Requests to others
<!-- Format: [open|done] To <name>: <what you need> (why, by when) -->
- (none)
