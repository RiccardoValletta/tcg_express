// Fix (after freeze): the nav shows no developer elements. With DEV_TOKENS/DEV_PRO set on the server, the plan
// response carries `dev`, but no DEV badge appears; the demo user comes from ?user= instead of a nav text box.
const assert = require("assert"), fs = require("fs"), path = require("path");
const { loadFlow } = require("./harness");

const html = fs.readFileSync(path.join(__dirname, "..", "flow.html"), "utf8");
const nav = html.slice(html.indexOf("<header"), html.indexOf("</header>"));
assert.doesNotMatch(nav, /id="user"|devBadge|DEV/);                       // no dev controls in the markup

const { els, pending, run, store } = loadFlow({ search: "?user=judge-demo" });
assert.equal(store.cs_user, "judge-demo");                                // ?user= sets the demo user
const answer = (p, body) => p.resolve({ ok: true, status: 200, json: async () => body });
(async () => {
  const done = run("refreshPlan()");
  const plan = pending.find((p) => p.url.includes("/v1/billing/plan"));
  answer(plan, { plan: "pro", pay_per_report: false, subscription_available: true, dev: { pro: true, tokens: 500 } });
  for (let i = 0; i < 5; i++) { await new Promise((r) => setImmediate(r)); pending.splice(0).forEach((p) => answer(p, {})); }
  await done;
  assert.ok(!("devBadge" in els), "no DEV badge element");
  assert.ok(!Object.values(els).some((e) => /^DEV/.test(e.textContent || "")), "no DEV text anywhere");
  const bad = loadFlow({ search: "?user=%3Cscript%3E" });
  assert.equal(bad.store.cs_user, undefined);                             // unsafe names ignored
  console.log("nav_no_dev: ok");
})().catch((e) => { console.error(e); process.exit(1); });
