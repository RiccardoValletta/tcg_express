// B-13: the research page renders every part of a C2b CardResearchPage, escapes text, and labels demo data.
const assert = require("assert"), path = require("path");
const { renderResearchPage } = require(path.join(__dirname, "..", "card.js"));
const page = require(path.join(__dirname, "..", "fixtures", "card_research_page.demo.json"));

const html = renderResearchPage(page);
assert.match(html, /Charmander/);                                     // card
assert.match(html, /Average asking price \(3 listings\)/);            // research numbers (never "market value")
assert.match(html, /\$0\.27/);
assert.match(html, /Best offer:<\/b> ShopA at \$0\.25/);              // best offer + its link
assert.match(html, /href="https:\/\/shopa\.example\/products\/sv3pt5-4"/);
assert.equal((html.match(/<tr class=/g) || []).length, page.listings.length);  // every listing
assert.match(html, /Mean of 3 asking prices/);                         // plain-language explanation
assert.match(html, /Evidence/); assert.match(html, /price: <b>0\.25<\/b>/);    // evidence with source + time
assert.match(html, /Demo data/);                                       // fixture badge (data_label)
assert.match(renderResearchPage(page, { sample: true }), /Example data from the contract sample file/);

const ex = { ...page, exclusions: [{ reason: "price_outlier", count: 1 }], research: { ...page.research, excluded_listing_count: 1 } };
assert.match(renderResearchPage(ex), /1 × suspected wrong item/);       // exclusion reasons in words
const evil = { ...page, card: { ...page.card, name: "<img src=x onerror=alert(1)>" },
  listings: page.listings.map((l) => ({ ...l, listing_url: "javascript:alert(1)" })) };
const h2 = renderResearchPage(evil);
assert.doesNotMatch(h2, /<img src=x/); assert.doesNotMatch(h2, /javascript:/);  // text escaped, unsafe links dropped
console.log("research_page: ok");
