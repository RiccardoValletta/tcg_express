// Shared fake page for frontend tests: loads the real basket.js + flow.js into a Node VM with stub DOM/fetch.
// `pending` collects fetch calls so a test can answer them in any order. Used by *.test.js (run from pytest).
const fs = require("fs"), path = require("path"), vm = require("vm");

function loadFlow(opts = {}) {
  const els = {};
  const el = (id) => els[id] || (els[id] = {
    id, value: "", textContent: "", innerHTML: "", className: "", disabled: false, style: {}, dataset: {},
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    addEventListener() {}, querySelectorAll() { return []; }, querySelector() { return null; }, focus() {},
    scrollIntoView() {}, appendChild() {}, setAttribute() {},
  });
  const pending = [];
  const store = {};
  const ctx = {
    console, setTimeout, clearTimeout, setInterval() { return 0; }, clearInterval() {}, URL, URLSearchParams,
    encodeURIComponent, JSON, Math, Date, Promise,
    crypto: { randomUUID: () => "00000000-0000-4000-8000-000000000000" },
    localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
    location: { origin: "http://x", search: opts.search || "", href: "http://x/app/flow.html" + (opts.search || ""), pathname: "/app/flow.html" },
    document: { getElementById: el, addEventListener() {}, querySelectorAll: () => [], querySelector: () => null,
                createElement: () => el("_tmp" + Math.random()), body: el("body") },
    fetch: (url) => new Promise((resolve) => pending.push({ url: String(url), resolve })),
  };
  Object.assign(ctx, { window: ctx, top: ctx, self: ctx, addEventListener() {}, removeEventListener() {} });
  vm.createContext(ctx);
  const dir = path.join(__dirname, "..");
  for (const f of ["basket.js", "flow.js"]) vm.runInContext(fs.readFileSync(path.join(dir, f), "utf8"), ctx);
  pending.length = 0;  // ignore boot-time calls (health, plan, …)
  return { ctx, el, els, pending, run: (code) => vm.runInContext(code, ctx), store };
}

module.exports = { loadFlow };
