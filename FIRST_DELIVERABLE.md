CardScout is technically ambitious enough for nine hours. The full spec is too broad for nine hours. I’d deliver a deterministic demo backed by a small, working backend today. The strongest technical story is the shipping-aware deck optimizer, with Keenable supplying the offers and CREEM unlocking the optimization.

The optimizer makes a decision a basic price comparison misses. The cheapest listing for each card can produce a more expensive basket once you pay shipping to several sellers. Show the optimizer finding a better basket, then compare its total with a baseline that uses the same eligible listings and includes shipping. That gives judges a concrete algorithm, a defensible number, and a reason someone might pay.

### What I’d ship today

1. One small deck, one TCG, one destination. Use Keenable to fetch offers from two sources if both are accessible early. Normalize card identity, price, stock, seller, and known shipping. Show source links and label any shipping assumptions.
2. One working CREEM test checkout. Sell a single paid optimization. Verify the payment server-side and unlock the report once. Defer the full credit wallet, usage metering, and subscriptions.
3. One deterministic optimization result. Show the seller-grouped basket, the card and shipping totals, and the difference against the baseline. Verify the solver against brute force on a tiny case. Prepare a clearly labeled replay using captured offers if the live lookup fails.

Save the adaptive research agent, standalone single-card reports, broader marketplace coverage, and production billing for later. The organizer rubric gives technical execution and CREEM + Keenable integration 20 points each, and Top 40 qualification comes from the main track. A repeatable demo helps, and a working backend for this one flow gives you evidence for both criteria today. CardScout spec · Organizer rubric

For the 90-second pitch and demo, lead with the before-and-after basket, then show where the offers came from and what CREEM unlocks. If the organizer wanted more technical depth, this gives them something specific to probe in Q&A: how you handle stock, seller-level shipping, and missing data while finding the cheapest feasible basket.