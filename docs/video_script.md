# CardScout: 2-minute video script
> **Owner:** Riccardo. Recording 16:30, YouTube upload by 17:30, link in the submission by 17:45. Mandatory, judged with the live pitch.
> Rule (CLAUDE.md): the video must show **real Keenable and CREEM (test mode) calls**. Never present demo/replay data as live.
> Voice-over ≈ 290 words (≈ 2:00 at a calm pace). Cut every wait in editing; never speed up text the viewer must read.

## Before recording (15 min)
1. `git pull` on the recording machine; `.env` has the live keys (Keenable, Anthropic, CREEM **test**), `USE_MOCKS=false`, **`PAY_PER_REPORT` empty** (token model, J-22) and **`DEV_TOKENS` / `DEV_PRO` empty** (otherwise a DEV badge shows).
2. Start with CREEM webhooks forwarded: `python run.py --creem`. Wait ~3–5 min so the 1,000 card images load (or `python3 scripts/prefetch_card_images.py --top 1000`).
3. Start as a fresh user so the token balance starts clean: open `http://localhost:8000/app/flow.html?user=judge-demo` once (the nav no longer has a user box; the browser remembers it).
4. Do one full **rehearsal run** right before recording: search → research → summary → card page. Check it finishes and the banner does **not** say "Demo data". If live research fails, record with the labeled replay instead and say "a recorded live run" (step 6 wording).
5. Browser: 1080p window, zoom 110–125 %, bookmarks bar hidden, notifications off. Clipboard: `Charizard ex 199/165`, `4111 1111 1111 1111`.
6. Price claims: say only what the screen shows. Don't use the replay's $115 Charizard ex 199/165 "best price" (its page image shows a different card; Bassel is excluding it).

## Shot list and voice-over
| Time | Screen (do) | Voice-over (say) |
|---|---|---|
| **0:00–0:12** | Landing page: fanned chase cards. Slow scroll to the chase grid. | "Building a Pokémon deck means hunting the same card across dozens of shops and eBay sellers, and you still don't know if you paid a fair price." |
| **0:12–0:22** | Click **Find your cards**. | "CardScout is a research agent that does that hunt for you, shows where every price comes from, and charges only for the research it actually does." |
| **0:22–0:40** | Type `pik`: results appear instantly with art. Clear, click **Suggest a beginner deck** (6 cards fill in). Add `Charizard ex 199/165` from the clipboard. | "Search covers over twenty thousand English cards, instantly, even offline. One click suggests a beginner deck, and we add the card a collector actually wants." |
| **0:40–0:58** | Click **Buy tokens** → CREEM test checkout opens inside the page → pay with 4111… → modal closes, token balance goes up. | "Research is paid in tokens through CREEM. This is a real CREEM test checkout. The tokens appear only after CREEM's signed webhook is verified on our server, never just because the browser came back. Subscribers get a token allowance that refills every five hours." |
| **0:58–1:20** | Click **Find the best prices**. Show the timeline: steps tagged **Keenable**, reason codes, token counter; the pack-opening animation. *(Cut the waiting: keep 2–3 s of steps, then jump to the result.)* | "Now the agent works with Keenable: it searches eBay and independent shops, reads each listing page, and a deterministic policy decides every next step, each with a reason and a token price. It stops when more research isn't worth it, and unused tokens go back." |
| **1:20–1:38** | Results table: average asking price vs best price found per card; **You save on the cards**; delivery row (point at the "estimated shipping" chip); "Cards not found" if shown. | "For every card: the average asking price we found, the best credible offer, and what you save. Shipping a shop doesn't state is never treated as free: it's an estimate, and it's labeled." |
| **1:38–1:52** | Summary: sellers with **Buy at seller** links. Click the Charizard name → research page: listings, why some were left out, evidence with source links and Keenable fetch times. | "You buy directly from each seller. Click any card and you see every listing we found, why some were left out, and the exact page each price came from." |
| **1:52–2:00** | Back to the landing page or the logo. | "CardScout: research you can check, paid only for what it finds. Built with Keenable and CREEM." |

## Editing notes
- Title card (1 s, optional): "CardScout · Keenable × CREEM · Arctic Express Hackathon".
- Captions: burn in the voice-over (judges may watch muted).
- If anything on screen says **Demo data** or **Replay**, keep it visible and say "recorded live run". Don't crop it out.
- Upload to YouTube as **Public** or **Unlisted** (check the submission rules), title "CardScout: a research agent for trading-card buyers (Keenable × CREEM)". Put the link in `JUDGING_LOG.md` → Demo and in the submission.

## Fallbacks
| Problem while recording | Do |
|---|---|
| Live research slow or failing | Re-record that segment with the labeled replay (`python run.py --mock`). Say "recorded live run" and keep the banner visible. |
| CREEM checkout iframe doesn't load | Close the modal, click **Buy tokens** again. The token modal has no "open in a new tab" link (only the old fee step has one), so if it still fails, stop and tell Jaime: the payment shot must be a real CREEM test checkout, not the simulated one. |
| Card images missing | Wait for the preload, or `scripts/prefetch_card_images.py --demo`; the page falls back to the original image links anyway. |
| Research page link shows an error | Check that `PAY_PER_REPORT` is empty (fee mode returns 402 until Bassel's fix). |
