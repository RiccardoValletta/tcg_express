# TCG Express
> Formerly **CardScout** (renamed for the Arctic Express demo); internal names, docs and logs may still say CardScout.

For trading-card players and collectors: a budget-bounded research agent that finds, verifies and optimizes card purchases across marketplaces (Pokémon TCG first).

**Spec:** `docs/spec.md` · **Demo video:** TBD

## Run it (fresh clone → demo)
```bash
git clone <repo-url> && cd <repo>
cp .env.example .env            # fill in keys (see docs/sponsors.md); never commit .env
python3 -m venv .venv && source .venv/bin/activate && pip install -r backend/requirements.txt
cd backend && pytest -q         # all tests run offline in fixture mode
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Open http://localhost:8000/ (the web app at `/app/`; API docs at `/docs`). No keys? `USE_MOCKS=true uvicorn app.main:app --port 8000` runs the whole flow on **labeled fixtures**, including a mock checkout.

Quick API walkthrough (dev auth header):
```bash
H='X-Demo-User: alice'
curl -s -H "$H" 'localhost:8000/v1/cards/search?q=Charizard%20ex%20199/165'
curl -s -H "$H" -XPOST localhost:8000/v1/billing/checkout -H 'content-type: application/json' -d '{"pack":"credits_small"}'
#  → open checkout_url, pay with 4111 1111 1111 1111 (test mode), or in mock mode: POST /v1/billing/mock-pay/<checkout_id>
curl -s -H "$H" -XPOST localhost:8000/v1/research -H 'content-type: application/json' \
  -d '{"mode":"card","items":[{"catalog_id":"sv3pt5-199"}],"max_credits":12,"idempotency_key":"demo-0001"}'
curl -s -H "$H" localhost:8000/v1/research/<job_id>
```
One-command launcher (Jaime): `python run.py` (live), `--mock`, `--creem` (also runs `creem listen`), `--test`, `--reload`, `--open`.

Sponsor smoke test (stdlib only, never prints secrets): `python3 scripts/sponsor_check.py all`.

## How it works
```mermaid
flowchart TD
  UI[Web app /app/] --> API[FastAPI /v1]
  API --> DB[(Postgres / SQLite)]
  API --> JOB[Bounded research worker]
  JOB --> POL[Deterministic policy: next action + reason code]
  JOB --> K[Keenable search + fetch]
  JOB --> LLM[Claude: JSON-schema extraction, no tools]
  JOB --> OPT[CP-SAT basket / ranking]
  JOB -->|reserve · consume · release| LEDGER[(Credit ledger)]
  API --> C[CREEM checkout, test mode]
  C -->|signed webhook, exactly-once grant| API
  DB -->|polling ?after_seq=| UI
```
Decisions: `docs/decisions.md` · Contracts: `docs/contracts.md` · Checklist: `docs/checklist.md`.

## Team
- Bassel: research agent + Keenable · Jaime: CREEM + credits + optimizer · Riccardo: lead, API, frontend, infra

## Credits
- Keenable: web search and page fetch for listing evidence
- CREEM: checkout, test mode, webhooks
- Anthropic Claude: structured listing extraction
- Pokémon TCG API (pokemontcg.io): card catalog and reference prices
- Google OR-Tools (CP-SAT): basket optimization
- PokemonTCG/pokemon-tcg-data (GitHub): local card database (names, sets, numbers, image links), built by `scripts/build_card_db.py`
- TCGdex (api.tcgdex.net, assets.tcgdex.net): fallback source for card images (card art © The Pokémon Company; cached for display, not redistributed)
- FastAPI, SQLAlchemy, httpx, Pydantic, PyJWT
- Unbounded typeface (Google Fonts, SIL Open Font License), self-hosted in `frontend/fonts/` for the pack lettering
- Arctic Express hackathon key art (aurora, snow and train): cropped into `frontend/img/` for the research animation's pack and card back
