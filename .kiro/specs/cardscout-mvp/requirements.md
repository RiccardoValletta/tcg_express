# Requirements: CardScout MVP (EARS)

1. WHEN a user searches a card name, THE SYSTEM SHALL return catalog candidates with set, number, image and reference prices, free and rate limited.
2. WHEN a user submits paid research, THE SYSTEM SHALL atomically reserve `max_credits` and SHALL reject with 402 if the available balance is insufficient.
3. WHILE research runs, THE SYSTEM SHALL execute only policy-authorized actions, check budget, deadline, action limit and cancellation before each, and record an event with reason code and credits.
4. THE SYSTEM SHALL never consume more credits than reserved for the job, and SHALL release the unused reservation at settlement.
5. IF a job fails before producing a report, THEN THE SYSTEM SHALL return all consumed credits.
6. WHEN a CREEM `checkout.completed` webhook with a valid signature arrives, THE SYSTEM SHALL grant the pack's credits exactly once per checkout.
7. IF a webhook signature is invalid, THEN THE SYSTEM SHALL respond 401 and grant nothing.
8. THE SYSTEM SHALL extract offers from at least two independent source families via Keenable, each with URL, observed time and evidence.
9. THE SYSTEM SHALL treat unknown shipping as unknown (excluded or labeled estimate), never as zero.
10. WHEN optimizing a deck, THE SYSTEM SHALL return the optimal seller-grouped basket (or a labeled partial solution), solver status, and savings vs the cheapest-listed-price baseline over the same offers.
11. THE SYSTEM SHALL return 404 when a user reads or cancels another user's job.
12. THE SYSTEM SHALL never let page content select tools, URLs or prices.
