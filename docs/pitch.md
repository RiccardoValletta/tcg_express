# Pitch, demo script and video
> **Owner:** Riccardo. Format (from JUDGING_LOG template): Round 1 = 90 s pitch+demo + 90 s Q&A; Final = 2 min 30 s. Video: 2 min, YouTube, mandatory, due 18:00 with a public repo and a short description. Judge-facing evidence lives in `JUDGING_LOG.md`.

## Pitch (draft)
**Problem.** Buying cards online is a research job: the cheapest single listing isn't the cheapest deck once shipping across five sellers is counted, and collectors pay hundreds for cards on thin evidence.
**Solution.** CardScout is a buyer-side research agent with a wallet. You give it a card or a deck and a credit budget. It researches live listings, verifies identity and seller evidence, and returns a ranked report or an optimal seller-grouped basket with links and measured savings.
**How it works.** CREEM sells credit packs and its signed webhooks fund a ledger the agent must reserve against before every action. Keenable searches and reads marketplace and shop pages live. Claude turns pages into checked structured facts, and OR-Tools CP-SAT turns the evidence into the cheapest feasible basket.
**Why it matters.** It's an economically bounded agent: research depth follows the budget, every action is metered and explained, and savings are measured against a fair baseline. Trading cards come first; figures, vinyl and retro games use the same procurement interfaces later.
(Market numbers: verify GemRate sources before using; merchandise GMV ≠ software TAM.)

## Live demo
| Time | Do | Say |
|---|---|---|
| 0:00 | Wallet → buy 50 credits → test card 4111… | "Credits appear only after CREEM's signed webhook; the redirect is not trusted." |
| 0:40 | Search "Charizard ex 199/165" → pick 151 #199 → budget 12 | "Identity is resolved before we spend anything." |
| 1:00 | Progress log | "Each step has a reason code and a price; it stops when more research isn't worth it." |
| 1:40 | Report | "Landed cost, seller evidence, risk flags, links, freshness. Unknown shipping is excluded, not free." |
| 2:20 | Paste deck → budget 40 | "One solve, seller-grouped basket, savings vs buying each card at its cheapest price." |
| 3:00 | Same card at budget 3 | "Smaller budget, fewer actions, honest stop reason." |

**Before stage:** fresh real run < 10 min before · `.env` live keys + `USE_MOCKS=false` · zoom 125% · inputs on the clipboard.
**If something breaks:** don't debug on stage; say it once, load the replay fixture (`USE_MOCKS=true`), and keep going. Fixture runs are labeled.

## Video plan
1. Problem · 2. Real run (cut the waiting) · 3. Architecture + sponsors · 4. Closing line + team

## Likely Q&A
- *Do you scrape eBay?* No: Keenable's index and fetch; when a site blocks live reads we use stored copies and show their age.
- *Can the LLM be tricked by a listing?* It has no tools, its prices are checked against the page text, and a deterministic policy picks every action.
- *What if a payment webhook is replayed?* Grants are keyed per checkout; duplicates and resends are no-ops (tested).
- *Is the saving real?* Same eligible offers for both sides; the baseline is cheapest listed price per card plus real shipping.
