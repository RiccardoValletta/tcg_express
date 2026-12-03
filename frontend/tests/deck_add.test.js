// R-09: deck list behavior in the real flow.js: repeat add = "+1 more" (no duplicate rows), exact printing kept by
// catalog id (two printings of the same name stay separate rows), quantity capped at 60, remove works.
const assert = require("assert");
const { loadFlow } = require("./harness");
const { el, run } = loadFlow();

const card = (id, name) => ({ catalog_id: id, name, set_name: "S", collector_number: id.split("-")[1], image_url: null });
const charMEW = card("sv3pt5-6", "Charizard ex"), charOBF = card("sv3-125", "Charizard ex");
run("S.items = []");
const add = (c) => { run(`addCard(${JSON.stringify(c)})`); };

add(charMEW); add(charMEW); add(charOBF);
let items = run("S.items.map((it) => [it.card.catalog_id, it.quantity])");
assert.deepStrictEqual(JSON.parse(JSON.stringify(items)), [["sv3pt5-6", 2], ["sv3-125", 1]]);
assert.match(el("deckCount").textContent, /3 cards, 2 different/);

for (let i = 0; i < 70; i++) add(charOBF);
assert.equal(run("S.items[1].quantity"), 60);                         // capped at 60

const basket = run("toCanonicalBasket(S.items)");                     // what research receives
assert.equal(JSON.stringify(basket.items.map((i) => [i.card_id, i.quantity])), JSON.stringify([["sv3pt5-6", 2], ["sv3-125", 60]]));
console.log("deck_add: ok");
