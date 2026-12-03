# Frontend (local web app)
Owner: Riccardo. Plain HTML/CSS/JS, no build step, served by the backend at **http://localhost:8000/app/** (same origin as the API, so no CORS/tunnel).
Lovable was dropped at 10:55 (event code rejected at checkout; see JUDGING_LOG.md).

Flow (First objectives): 1 Deck input → `POST /v1/deck/parse`, pick exact card per line · 2 Pay → `POST /v1/billing/checkout` (mock: "Simulate payment"; real: CREEM redirect → `/v1/billing/return` → back here, then poll `/v1/credits`) · 3 Research → `POST /v1/research` + poll events · 4 Basket → seller groups, totals, baseline, savings, excluded offers, limitations.

Run: `cd backend && USE_MOCKS=true uvicorn app.main:app --reload --port 8000`, open http://localhost:8000/.
When Jaime's single-optimization checkout lands, only step 2 in `app.js` changes.
