# Architecture decision notes

**ADR-001 One deployable backend container.** FastAPI + an in-process bounded worker pool (`ThreadPoolExecutor(max_workers=4)`); progress by polling `GET /v1/research/{id}?after_seq=`. No queue service until there's a measured need (spec §4, §15).

**ADR-002 Persistence.** SQLAlchemy 2; SQLite for local/tests, Postgres (Supabase) via `DATABASE_URL` in deploy. Schema via `create_all` for v0; Alembic migration is a checklist item. Rate limiting is in-process (one container).

**ADR-003 Auth.** Supabase JWT (HS256 with project JWT secret) when `SUPABASE_JWT_SECRET` is set; otherwise the dev-only `X-Demo-User` header. Every job read/cancel checks ownership and returns 404 for both "missing" and "not yours".

**ADR-004 Credits: CREEM checkout + internal transactional ledger.** CREEM has native Customer Credits (credit/debit with idempotency keys) but no reserve/hold primitive, and we need atomic reserve → consume → release per job. So the internal append-only ledger is authoritative and labeled as such. Grants come only from a signature-verified `checkout.completed` webhook, keyed per checkout (`creem-grant:<checkout_session_id>`), so retries, replays and manual resends (new event id) can't double-grant. Concurrency: user-row lock (`FOR UPDATE` on Postgres, `BEGIN IMMEDIATE` on SQLite). P1: mirror grants/settlements into a CREEM credits account for visibility.

**ADR-005 Failure/refund policy.** Credits are consumed only after a billable action succeeds; failed actions are free. Unused reservation is released at settlement. If a job fails before producing a report, all consumed credits are re-granted. A user-initiated cancel charges completed actions only (disclosed in UI). Provider refunds remove up to the refunded amount from the available balance.

**ADR-006 Pricing hypotheses (to validate).** 1 credit ≈ one Keenable call (+ one LLM extraction where relevant). Pack: 50 credits = €4.99 (test mode). A single-card report typically uses 8–12 credits, a 10-card deck ~30–40. Measure Keenable + Claude cost per action (`report.metrics`) before fixing prices.

**ADR-007 One currency per solve.** Offers in other currencies are reported as ineligible (`currency_mismatch`), not converted. FX with timestamped ECB rates is P1.

**ADR-008 Agent = deterministic policy + LLM extraction only.** The policy (`agent/policy.py`) chooses actions from transparent heuristics with reason codes; the LLM only turns page text into a JSON-schema object, has no tools, and its prices are cross-checked against the page text. Scraped content can't trigger tools, change URLs or set prices. LLM-proposed actions (still gated by the policy) are P1.

**ADR-009 Sources.** Catalog: pokemontcg.io (exact IDs, reference prices; flaky → TCGdex fallback planned). Listings: eBay via Keenable stored copies (live fetch blocked) and independent shops via Keenable search/fetch. TCGplayer/Cardmarket/price guides = reference aggregates only. Asking prices are never presented as sales history.

**ADR-010 Shipping model.** Offers carry `shipping_scope`: `per_item` (added to unit cost, typical for eBay) or `per_order` (fixed cost per seller, the max of that seller's quotes). Unknown shipping is excluded by default, or priced with a user-provided, labeled estimate. Never zero.

**ADR-011 Baseline.** "Cheapest listed price per card": the same eligible offers, buy each unit from the lowest-priced offer, then pay the real shipping. Reproducible and not inflated.
