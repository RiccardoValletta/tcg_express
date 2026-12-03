# Sponsor API runbook
> **Owner:** Riccardo. Verified live 2026-12-03 09:55–10:15 (event time) from this machine. Smoke test: `python3 scripts/sponsor_check.py all`.

> **Organizers provide Keenable and CREEM credits/accounts.** Setting them up is owned by Bassel (Keenable) and Jaime (CREEM); they update this file and the sponsor rows in `JUDGING_LOG.md`. The keyless/sandbox paths below remain the fallback.

## Summary
| Sponsor / feature | Access | Verified | Used in step |
|---|---|---|---|
| Keenable search | keyless (`/public` + `X-Keenable-Title`) | ✓ 0.3 s, eBay item URLs + shop pages for "Charizard ex 199/165" | `search_listings`, `investigate_seller`, `find_comparables` |
| Keenable fetch (stored copy) | keyless | ✓ ~4 s, eBay item page with price, shipping, seller feedback | `extract_listing` |
| Keenable fetch live (`max_age_hours: 0`) | keyless | ✗ eBay + Cardmarket `target_blocked` (403); TCGplayer renders without listings | not used for those hosts |
| Pokémon TCG API (catalog, not a sponsor) | keyless | ⚠ flaky: 500/502 on 2 of 3 calls at 10:10; works on retry | `resolve_card`, `/v1/cards/search` |
| CREEM sandbox creation | no account | docs only: run `sponsor_check.py creem --create-sandbox` (human, writes `.env`) | setup |
| CREEM checkout | test key | docs verified; not yet called live | `/v1/billing/checkout` |
| CREEM webhook | webhook secret | docs verified; HMAC verified in tests | `/v1/webhooks/creem` |
| Claude (structured extraction) | API key | not yet: human runs `sponsor_check.py anthropic` | `extract_listing` |

## Keenable
- **Base URL:** `https://api.keenable.ai`. **Keyless:** `POST /v1/search/public`, `POST /v1/fetch/public` with `X-Keenable-Title: CardScout` (else `400 Missing app identifier`). **Keyed:** `/v1/search`, `/v1/fetch` with `X-API-Key: keen_…`. We send `User-Agent: CardScout-hackathon/0.1`.
- **Limits:** keyless 1,000 req/h and 10 req/s **per IP, shared**. 429 → wait `Retry-After`. 402 = out of credits: **don't retry**.
- **Privacy:** keyless queries/URLs are logged by Keenable: never send personal data in queries.
### Search
```bash
curl -s -X POST https://api.keenable.ai/v1/search/public -H 'X-Keenable-Title: CardScout' -H 'Content-Type: application/json' \
  -d '{"query":"\"Charizard ex\" 199/165 151 site:ebay.com","max_results":8}'
```
- **Response (observed):** `{"query","mode":"pro","results":[{"title","url","description":"","snippet","acquired_at":"2026-02-25T10:36:55Z"}]}`. `snippet` often contains price/seller text ("BjornShopTCG (3625) 100% positive feedback Price: $289.99 Free shipping").
- **Operators:** `site:a.com OR site:b.com`, `-site:x.com`, `"exact phrase"`. `OR` in capitals.
### Fetch
```bash
curl -s -X POST https://api.keenable.ai/v1/fetch/public -H 'X-Keenable-Title: CardScout' -H 'Content-Type: application/json' \
  -d '{"urls":["https://ebay.com/itm/335980554558"]}'
```
- **Response (observed):** `{"results":[{"url","title","content" (markdown),"description","author","image","favicon","truncated","total_chars"}]}`. A per-URL failure has `error: {status, code: "target_blocked", message, fix, retryable}` instead of `content`.
- **Gotchas:** with `retrieval.max_age_hours: 0` eBay/Cardmarket return `target_blocked`. Without it you get Keenable's stored copy: it works, but the page may be weeks old (`acquired_at` from search tells you when). Show freshness; never claim the listing is live. TCGplayer product pages load listings client-side: only "Market Price" is visible.
- **Independent shops seen in results:** coolstuffinc.com, magicmadhouse.co.uk, chaoscards.co.uk, ccgcastle.com, poromagia.com, alohacardshop.com, tcgking.nl, gameology.com.au, nobleknight.com (mostly Shopify-style product pages: price, stock, sometimes shipping).

## CREEM (test mode only)
- **Base URL:** `https://test-api.creem.io` (never `api.creem.io`). **Auth:** `x-api-key: creem_test_…`. Send a custom `User-Agent` (Python's default may get 403).
- **Sandbox without an account:** `POST https://test-api.creem.io/v1/sandboxes` (no key) → `{apiKey, storeId, claimToken, claimUrl, expiresAt (+7 days)}`. One per project; keep key + claim token private (`sponsor_check.py` writes them to `.env`). Riccardo claims the store at https://creem.io/claim before it expires.
- **Product:** `POST /v1/products {name, description, price: 499, currency: "EUR", billing_type: "onetime"}` → `id`. (`sponsor_check.py creem --create-product`)
- **Checkout:** `POST /v1/checkouts {product_id, request_id, units, success_url, metadata}` → `{id, status, checkout_url, …}`. We send `request_id` = our `checkout_sessions.id` and `metadata.user_id`.
- **Test cards:** `4111 1111 1111 1111` success · `4507 9900 0000 0028` declined · `…0010` insufficient funds · `…0044` bad CVC. Any future expiry/CVV.
- **Redirect:** `success_url?checkout_id&order_id&customer_id&product_id&signature` (SHA-256 of params + `salt={apiKey}`). We do **not** grant on redirect (spec §9).
- **Webhooks:** `creem-signature` = hex HMAC-SHA256(raw body, webhook secret). Retries: 30 s, 5 min, 30 min, 6 h (5 attempts, keep event `id`); **manual resends get a new `id`** → our grant key is per checkout. Respond 2xx within 15 s. Event `checkout.completed`: `object.{id, request_id, order{id,status,amount,currency}, product{id}, customer, metadata}`.
- **Working local setup (J-37, verified 17:00):** run `python run.py --creem`. It uses ONE fixed CLI-mode endpoint ("CardScout run.py listener", `deliveryMode: cli`, events `checkout.completed` + `subscription.*`), reads that endpoint's signing secret from CREEM (`creem webhooks secret <id>`) and gives it to the server, then runs `creem listen --webhook <id>`. **Why:** a plain `creem listen` creates a temporary endpoint with a NEW secret on every start, so `CREEM_WEBHOOK_SECRET` in `.env` stopped matching and every webhook was rejected (tokens then only arrived through the J-28 reconciliation on the next balance read). Same store everywhere: the CLI login (`~/.creem/config.json`), `CREEM_API_KEY` and the product IDs must belong to one store; `run.py` warns if the CLI key differs. On another machine (e.g. a different store), run `creem login` with the team's test key first, or the checkout and products won't match.
- **Registering the endpoint:** `POST /v1/webhooks {url, name, events: ["checkout.completed"]}` returns the signing secret once (key needs `webhooks:write`), or locally `creem listen --forward-to http://localhost:8000/v1/webhooks/creem` (CLI) which forwards with real signatures.
- **Native credits (not used yet):** `/v1/customer-credits/accounts` + `/credit` `/debit` with `idempotency_key`. No reserve/hold → see ADR-004.

## Anthropic
- Model `claude-opus-5-5` (override `ANTHROPIC_MODEL`). Structured output via `output_config.format` (JSON schema), `effort: "low"` for extraction, server-side refusal fallback (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`). Opus 5.5 rejects disabled thinking and forced `tool_choice`; we use neither.

## Taking over a role
1. Read their brief (plan, Now/Done/Log, Blocked). 2. Tell the team and log it. 3. Run `python3 scripts/sponsor_check.py <sponsor>`. 4. Work against `docs/contracts.md`; fixture fallback keeps the demo alive.
