// R-06a: run the real flow.js in a fake page; a slow older search must not overwrite the latest one,
// and "Searching…" shows while a request is in flight. Run: node frontend/tests/search_race.test.js
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

const els = {};
const el = (id) => els[id] || (els[id] = {
  id, value: "", textContent: "", innerHTML: "", className: "", disabled: false, style: {}, dataset: {},
  classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
  addEventListener() {}, querySelectorAll() { return []; }, querySelector() { return null; }, focus() {},
  scrollIntoView() {}, appendChild() {}, setAttribute() {},
});
const pending = [];  // fetches we resolve by hand, in the order we choose
const ctx = {
  console, setTimeout, clearTimeout, setInterval() { return 0; }, clearInterval() {}, URL, URLSearchParams,
  encodeURIComponent, JSON, Math, Date, Promise,
  crypto: { randomUUID: () => "00000000-0000-4000-8000-000000000000" },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  location: { origin: "http://x", search: "", href: "http://x/app/flow.html", pathname: "/app/flow.html" },
  document: { getElementById: el, addEventListener() {}, querySelectorAll: () => [], querySelector: () => null,
              createElement: () => el("_tmp" + Math.random()), body: el("body") },
  fetch: (url) => new Promise((resolve) => pending.push({ url: String(url), resolve })),
};
ctx.window = ctx; ctx.top = ctx; ctx.self = ctx; ctx.addEventListener = () => {}; ctx.removeEventListener = () => {};
vm.createContext(ctx);
const dir = path.join(__dirname, "..");
vm.runInContext(fs.readFileSync(path.join(dir, "basket.js"), "utf8"), ctx);
vm.runInContext(fs.readFileSync(path.join(dir, "flow.js"), "utf8"), ctx);
pending.length = 0;  // ignore boot-time calls (health, plan, …)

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
