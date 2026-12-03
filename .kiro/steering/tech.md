# Tech steering
- Backend: Python 3.11+, FastAPI, SQLAlchemy 2, OR-Tools CP-SAT, httpx, Anthropic SDK (`claude-opus-5-5`, JSON-schema output). Tests: `cd backend && pytest -q` (offline, `USE_MOCKS=true`).
- Money: integer minor units + ISO currency. Timestamps: UTC ISO 8601. Unknown: `null`.
- Sponsor facts live in `docs/sponsors.md`; never invent endpoints. Contracts in `docs/contracts.md` are the source of truth.
- Module functions raise on failure; unfinished ones raise `NotImplementedError`. Only the runner falls back to fixtures, and labels it.
- Secrets only from env; never log them.
