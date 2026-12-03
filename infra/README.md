# Infra
- **Local:** SQLite (`backend/cardscout.db`), no services needed.
- **Deploy (pick the cheapest that works; no paid infra without explicit approval):** build `infra/Dockerfile` on a free tier (Render/Railway/Fly) with `DATABASE_URL` pointing at Supabase Postgres (`postgresql+psycopg://…`), `PUBLIC_BASE_URL`, `FRONTEND_ORIGINS` (Lovable preview URL), plus the keys from `.env.example`.
- **CREEM webhook:** register `${PUBLIC_BASE_URL}/v1/webhooks/creem` for `checkout.completed` in test mode, and put the secret in `CREEM_WEBHOOK_SECRET`. Locally: `creem listen --forward-to http://localhost:8000/v1/webhooks/creem`.
