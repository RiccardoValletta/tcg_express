# Frontend (Lovable)
Owner: Riccardo. Keep the React/TypeScript stack Lovable generates. The API contract is `docs/contracts.md`; the live schema is `GET {API}/openapi.json`.

## Prompt to paste into Lovable (first generation)
> Build "CardScout", a polished, mobile-responsive web app (not a chatbot) for buying Pokémon trading cards smartly. It talks to a REST API at `import.meta.env.VITE_API_BASE_URL` and sends the header `X-Demo-User: <username from a small login box, stored in localStorage>`.
> Screens:
> 1. **Search/dashboard**: search box → `GET /v1/cards/search?q=` → grid of card candidates (image, name, set, number, rarity, reference prices labeled "market aggregate, not sales"). Credits badge in the header from `GET /v1/credits`.
> 2. **Single-card research**: selected card + form (condition multi-select NM/LP/MP/HP/DMG/graded, max price, currency USD, shipping unknown: exclude/estimate + estimate amount, profile player/collector, research budget slider 3–30 credits) → `POST /v1/research {mode:"card", items:[{catalog_id}], constraints, max_credits, idempotency_key: uuid}`. Show 402 `insufficient_credits` as a "Buy credits" prompt.
> 3. **Deck import**: textarea for lines like `2 Card Name (SET) 123` → `POST /v1/deck/parse` → table where each line picks one candidate (must resolve ambiguity) + quantity → `POST /v1/research {mode:"deck"}`.
> 4. **Research progress**: poll `GET /v1/research/{id}?after_seq=N` every 1.5 s; timeline of events (action, reason_code, message, credits, a "fixture" badge when mocked); credits used/budget meter; Cancel button → `POST /v1/research/{id}/cancel`.
> 5. **Report**: for card mode, `report.ranking.ranked` as cards: landed price (price + shipping breakdown), seller reliability (level + why), risk flags, evidence completeness, freshness (`observed_at`), "View listing" link; an "Excluded offers" section with reasons; `report.limitations` list; a banner if `report.data_label` is "fixture" or "mixed". For deck mode, `report.basket.basket` grouped by seller with lines, shipping, subtotals, total vs `report.baseline.total_minor` and `report.savings_minor`, `unfulfilled` cards, solver status.
> 6. **Wallet**: balance (available/reserved/spent), packs from `GET /v1/credits`, Buy → `POST /v1/billing/checkout` → redirect to `checkout_url`; on return poll `/v1/credits` and say "credits appear after the payment is verified".
> All money is integer minor units: format with Intl.NumberFormat. Show loading, empty, partial, failure and insufficient-credit states. Never show estimates as facts.

## Working offline
Run the backend with `USE_MOCKS=true` for a full flow on labeled fixtures (checkout URLs point at `/v1/billing/mock-pay/{id}`, which must be POSTed: add a "Simulate payment (mock)" button when `mocked: true`).
