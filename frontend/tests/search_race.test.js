// R-06a: run the real flow.js in a fake page; a slow older search must not overwrite the latest one,
// and "Searching…" shows while a request is in flight. Run: node frontend/tests/search_race.test.js
const assert = require("assert");
const { loadFlow } = require("./harness");
const { el, pending, run } = loadFlow();
const vm = { runInContext: (code) => run(code) }, ctx = null;

const answer = (p, names) => p.resolve({ ok: true, status: 200,
  json: async () => ({ candidates: names.map((n, i) => ({ catalog_id: `x-${n}-${i}`, name: n })), mocked: false }) });
const flush = () => new Promise((r) => setImmediate(r));

(async () => {
  vm.runInContext("demoCatalog = null", ctx);           // live mode: searches go to the API
  el("q").value = "pi";   const first = vm.runInContext("search()", ctx);
  assert.equal(el("qStatus").textContent, "Searching…");
  assert.match(el("qStatus").className, /busy/);
  el("q").value = "pika"; const second = vm.runInContext("search()", ctx);
  const [slow, fast] = pending.splice(0, 2);
  assert.match(slow.url, /q=pi$/); assert.match(fast.url, /q=pika$/);
  answer(fast, ["Pikachu"]); await flush(); await second;
  assert.match(el("results").innerHTML, /Pikachu/);
  assert.equal(el("qStatus").textContent, "1 cards");
  answer(slow, ["Pidgey", "Pinsir"]); await flush(); await first;   // older answer arrives late
  assert.match(el("results").innerHTML, /Pikachu/);                  // ...and is dropped
  assert.doesNotMatch(el("results").innerHTML, /Pidgey/);
  assert.equal(el("qStatus").textContent, "1 cards");
  console.log("search_race: ok");
})().catch((e) => { console.error(e); process.exit(1); });
