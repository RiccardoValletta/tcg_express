# Project brief: CardScout
> **Owner:** Riccardo. Only the owner edits this file; others raise a Request in their own brief. Last updated: 10:10 (Dec 3)

## Challenge
- **Official (Arctic Express Hackathon, Hackiterate page):** Main track Keenable × CREEM: every team must build with **both** CREEM and Keenable, and both must be central. Qualification for the top 40 is main-track only.
- **Submit by 18:00 today:** public GitHub repo (no commits from before the event), short description, **2-min demo video on YouTube** (mandatory, but judges score the live presentation).
- **Judging:** Round 1 at 18:15, 3 min per team: 1:30 pitch+demo (live or recording) + 1:30 Q&A; top 2 per room → Final at 20:00, 2:30 on stage, not a second more. Criteria 5×20: technical execution, CREEM+Keenable integration, business logic, creativity, demo.
- **Workshops today:** CREEM 10:30 · Keenable 11:30 · AWS/Kiro 13:00. CREEM payment access: https://www.creem.io/arctic-express-26 (Jaime). Keenable SELECT and Time Machine are highlighted by the organizers (Bassel: Time Machine price history = possible "fair price over time" evidence, P1).
- **Assignment:** `docs/spec.md` (CardScout implementation spec). **Required sponsor APIs:** Keenable (owner: Bassel), CREEM (owner: Jaime).
- **Tooling asked for by the spec:** Lovable (frontend), Kiro (backend specs/tests; see `.kiro/`), one GitHub repo, Python/FastAPI, OR-Tools CP-SAT, Supabase/Postgres.

## Problem and solution
- **Problem:** TCG players overpay assembling decks (cheapest card ≠ cheapest basket once shipping is counted across sellers); collectors buy blind, without evidence on seller, condition or fair price.
- **Our solution:** a buyer-side research agent that pays for its own market research with credits (CREEM), gathers live listing evidence (Keenable), then turns it into a ranked report or an optimal seller-grouped basket (CP-SAT) with links, caveats and measured savings.
- **Why it's interesting:** an economically bounded agent: the budget decides how much research happens, every action is metered, and the decision is deterministic and auditable.

## First objectives (by ≈12:00 e2e-green), in this order
1. **Live offers (Bassel).** One small deck, one TCG (Pokémon), one destination (**US, USD**). Keenable fetches offers from **two sources** (eBay + one independent shop) if both are accessible early. Normalize card identity, price, stock, seller and known shipping. Show source links and **label every shipping assumption** (unknown ≠ 0).
2. **One CREEM test checkout (Jaime).** Sell **one paid deck optimization** (single one-time product). Verify the payment server-side (signed webhook) and **unlock that job's report exactly once**. **Deferred:** full credit wallet/packs, usage metering, subscriptions.
3. **One deterministic optimization (Jaime).** A seller-grouped basket with card + shipping totals and the difference vs the baseline. Solver verified against brute force on a tiny case (`tests/test_optimizer.py`).
4. **Labeled replay (Bassel captures, Riccardo wires).** Save the captured live offers from a good run as a clearly labeled replay used when the live lookup fails.
Demo deck (Objective 1): `4 Charmander (MEW) 4` / `3 Charmeleon (MEW) 5` / `2 Charizard ex (MEW) 6`, destination US.

## The demo path (build this first)
- **Sample input A (single card):** search `Charizard ex 199/165` → pick `sv3pt5-199` → budget 12 credits.
- **Expected output A:**
  1. Catalog identity with image and reference prices (free preliminary).
  2. Live progress: `search_listings` (eBay), `search_listings` (shops), `extract_listing` ×N, `investigate_seller`. Each step shows a reason code and its credits.
  3. Ranked offers with landed price, seller reliability, risk flags, evidence links and freshness. Offers with unknown shipping are listed as excluded, not as free.
  4. Credits: reserved 12, used ≤12, the rest released.
- **Sample input B (deck):** `4 Charmander (MEW) 4` / `3 Charmeleon (MEW) 5` / `2 Charizard ex (MEW) 6`, budget 40.
- **Expected output B:** a seller-grouped basket, its total vs the "cheapest listed price per card" baseline, savings, unfulfilled cards (if any), and the solver status.
- **Steps the judge sees:** 1. buy credits (CREEM test checkout, card 4111…) → balance updates only after the verified webhook. 2. run A live. 3. run B. 4. show budget 3 vs 12 → different action counts and stop reasons.

## Scope
- **Must have (by ≈12:00 e2e-green):** the four First objectives above + minimal UI for them (deck input → pay → progress → basket).
- **Should have (by 16:00):** single-card report (demo path A), deploy, TCGdex catalog fallback, Supabase auth, seller investigation polish.
- **Deferred (only if core is done):** credit wallet/packs and per-action metering in the UI, subscriptions, saved research.
- **Won't do:** automated purchases, escrow, subscriptions/monitoring (P2), photo ID, multi-agent, other TCGs.

## Roles and ownership
| Person | Role | Owns | Brief |
|---|---|---|---|
| Bassel | A1: research agent + Keenable + catalog + LLM extraction | `backend/app/agent/`, `backend/app/integrations/{keenable,catalog,llm}.py`, `backend/app/services/normalize.py` | `docs/team/bassel.md` |
| Jaime | A2: CREEM + credit ledger + optimizer/ranking | `backend/app/integrations/creem.py`, `backend/app/services/credits.py`, `backend/app/optimizer/` | `docs/team/jaime.md` |
| Riccardo | Lead: API, Lovable frontend, infra, fixtures, scripts, docs, pitch | `backend/app/{api,models}/`, `backend/app/{main,config,db}.py`, `backend/app/services/deck_parser.py`, `backend/fixtures/`, `frontend/`, `infra/`, `scripts/`, `docs/`, `.kiro/`, `README.md` | `docs/team/riccardo.md` |
`docs/contracts.md` owner: Riccardo. Append-only shared files: `backend/requirements.txt`, `.env.example`, README Credits. Tests: each owner keeps `backend/tests/` green for their module.

## Architecture
See `docs/decisions.md` and the diagram in `README.md`. Keenable is called in `search_listings`, `extract_listing` (fetch), `investigate_seller` and `find_comparables`. Claude is used only for structured extraction. CREEM is called on checkout and calls us back through the webhook.

## Judging fit
| Criterion | How we score |
|---|---|
| Technical execution | Bounded agent + CP-SAT optimum checked against brute force + exactly-once ledger, with tests |
| Sponsor integration | Keenable search+fetch live in every run; CREEM checkout + signed webhook drive the credits |
| Business logic/pricing | Credit packs, per-action metering, reserve/settle, no charge for failed work |
| Creativity | The budget decides how deep the research goes; savings measured against a fair baseline |
| Demo | Live run + labeled replay fixture fallback |

## Schedule
| Time | Milestone |
|---|---|
| 10:15 scaffolding pushed · 12:00 e2e-green → branch mode · 16:00 freeze · 16:30–17:30 record 2-min video + YouTube · 17:45 submit (repo public, description, video link) · **18:00 hard deadline** · 18:15 Round 1 |

## Open questions
- **Sponsor credits/accounts** are provided by the organizers. (owners: Bassel = Keenable, Jaime = CREEM; next: keys into each person's `.env`, run `scripts/sponsor_check.py`, refresh `JUDGING_LOG.md` rows)
- **pokemontcg.io is flaky** (500/502 on 2 of 3 calls at 10:10). (owner: Bassel, next: add TCGdex fallback `api.tcgdex.net/v2/en/cards/{id}` with an id map (`sv3pt5-199` ↔ `sv03.5-199`) + cache `get_card`, fallback: fixtures for demo cards)
- **Keenable live fetch is blocked by eBay/Cardmarket** (`target_blocked`); stored copies work but may be stale. (owner: Bassel, next: show `acquired_at` freshness prominently, prefer shop pages with live fetch `max_age_hours: 0`, fallback: label "indexed copy")
- **TCGplayer listings render client-side**; Keenable only sees market price. Treated as reference only. (owner: Bassel)
- **Lovable ↔ monorepo sync**: Lovable syncs its own GitHub repo; unclear if it can target `frontend/` of this repo. (owner: Riccardo, next: check Lovable GitHub settings; fallback: separate Lovable repo, linked from README, or git subtree)
- **Public URL for CREEM webhook + Lovable preview** (https preview can't call http://localhost). (owner: Riccardo/Jaime, next: `creem listen --forward-to` CLI for local webhook, deploy backend to Render/Railway/Fly free tier; fallback: ngrok)
- **CREEM native Customer Credits** exist (credit/debit with idempotency, no reserve). (owner: Jaime, next: P1 mirror grants/settled consumption to a CREEM credits account; fallback: internal ledger only, as labeled)
- **Unit economics:** measure Keenable/LLM cost per action during runs before fixing credit prices. (owner: Jaime)

## Status
- **Done:** scaffolding, sponsor docs verified, backend v0 (all modules), tests written, fixtures. **In progress:** human runs pytest + live checks. **Cut:** —

## Decisions log (newest first)
- 10:43: Official rules confirmed from the event page (rubric, submission, pitch timing); repo must be **public** before submission.
- 10:21: First objectives set: deck-first, US destination, 2 Keenable sources, one paid optimization via CREEM (wallet/metering deferred), brute-force-verified basket, labeled replay.
- 10:15: Added `JUDGING_LOG.md` + team rule to update it with every integration, judging-relevant decision or deploy.
- 10:15: Sponsor setup (organizer credits) owned by Bassel/Jaime; keyless/sandbox paths kept as fallback.
- 10:15: TCG = Pokémon; catalog = pokemontcg.io (keyless, exact IDs) (spec default; verified live).
- 10:15: Sources = eBay via Keenable stored copies + independent shops via Keenable search/fetch (Cardmarket/eBay live fetch blocked; TCGplayer listings JS-only).
- 10:15: Internal ledger authoritative, CREEM checkout + verified webhook grants (ADR-004).
- 10:15: Single currency per solve (USD default) (ADR-007).
- 10:15: Ownership follows the spec's 3-way split (frontend / research agent+Keenable / backend+CREEM+optimizer).
