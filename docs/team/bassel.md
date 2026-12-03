# Bassel
> Only Bassel (or their agent) edits this file. Update it with every commit.

- **Role:** A1: research agent + Keenable + catalog + LLM extraction · **Sponsor tool owner:** Keenable
- **Owns directories:** `backend/app/agent/`, `backend/app/integrations/keenable.py`, `backend/app/integrations/catalog.py`, `backend/app/integrations/llm.py`, `backend/app/services/normalize.py`
- **Last updated:** 11:33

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
- Put the organizer-provided Keenable key in `.env` as `KEENABLE_API_KEY` (removes the 1,000/h keyless cap), run `python3 scripts/sponsor_check.py keenable`.
- Run `pytest -q`, then a live single-card job; inspect 5 extractions by hand.
## Done
- v0 of every function written by the lead agent (keyless Keenable verified live at 10:15).
- 11:33 `llm.py` condition schema fixed (Jaime's blocker); pytest green. Live check pending: needs `ANTHROPIC_API_KEY` in `.env`.
## Log
<!-- Newest first: - HH:MM <branch if any> — <what changed and why> (files: <paths>) -->
- 11:33 — fix `condition` schema (anyOf string-enum|null): Anthropic 400 made every live extraction fail, per Jaime's request (files: backend/app/integrations/llm.py, JUDGING_LOG.md)
- 10:10 — v0 scaffold by lead agent (files: backend/app/agent/*, integrations/{keenable,catalog,llm}.py, services/normalize.py)
## Next
- Check `integrations/llm.py` against the installed anthropic SDK 2.16 (beta `messages.create` with `fallbacks`, `output_config`): the test suite doesn't exercise it. Run one real extraction early.
- Refresh the Keenable row in `JUDGING_LOG.md` after the first live run.
- **High:** TCGdex fallback in `catalog.py` (pokemontcg.io failed 2 of 3 calls at 10:10) + cache `get_card`.
- Prefer live fetch (`max_age_hours: 0`) for shop hosts, stored copy for eBay; show freshness.
- Shop query quality: add Shopify-style `/products/` preference; per-host dedupe.
## Blocked
- (none)
## Requests to others
<!-- Format: [open|done] To <name>: <what you need> (why, by when) -->
- (none)
