// TCG Express (formerly CardScout) demo flow: deck → research (spends tokens, D-14) → best prices → sellers + buy links.
// Token model (default, PAY_PER_REPORT unset/false): research is paid with tokens, results and links are public.
// Legacy fee mode (PAY_PER_REPORT=true): locked preview → pay (embedded CREEM) → unlocked basket; kept working.
"use strict";
const $ = (id) => document.getElementById(id);
const S = { searchSeq: 0, items: [], jobId: null, lastSeq: 0, poll: null, payPoll: null, report: null, plan: "free", mocked: false, searchCache: {},
  feeMode: false, credits: null };

// Demo identity (no login yet): sent as X-Demo-User. Not shown in the nav; to start as a fresh user (e.g. for a
// recording) open flow.html?user=judge-demo once: it is remembered in this browser.
(() => {
  const u = (new URLSearchParams(location.search).get("user") || "").trim();
  if (/^[A-Za-z0-9_.-]{1,32}$/.test(u)) localStorage.setItem("cs_user", u);
  const hold = new URLSearchParams(location.search).get("hold");  // demo recording: ?hold=<s>, ?hold=0 to turn off
  if (hold != null && /^\d{1,3}$/.test(hold)) localStorage.setItem("cs_hold", hold);
})();
const user = () => localStorage.getItem("cs_user") || "demo";

async function api(path, opts = {}) {
  const res = await fetch(path, { ...opts,
    headers: { "Content-Type": "application/json", "X-Demo-User": user(), ...(opts.headers || {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined });
  let data = null;
  try { data = await res.json(); } catch { /* empty */ }
  if (!res.ok) { const e = new Error((data && data.message) || res.statusText); e.status = res.status; e.data = data; throw e; }
  return data;
}
const money = (m, cur = "USD") => (m == null ? "–" : new Intl.NumberFormat("en-US", { style: "currency", currency: cur }).format(m / 100));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");
// R-11: card art from our own image cache; if it can't serve one, the browser falls back to the catalog link.
const cardImg = (id, fallback, extra = "") =>
  `<img src="/v1/cards/${encodeURIComponent(id || "")}/image" data-fallback="${esc(safeUrl(fallback))}" alt="" ${extra}>`;
document.addEventListener("error", (e) => {
  const t = e.target;
  if (t.tagName === "IMG" && t.dataset.fallback) {
    const f = t.dataset.fallback; delete t.dataset.fallback;
    if (f !== "#") t.src = f;
  }
}, true);
const setStatus = (el, msg, cls = "") => { el.textContent = msg; el.className = "status " + cls; };
const save = () => localStorage.setItem("cs_flow", JSON.stringify({ items: S.items, jobId: S.jobId }));

function goto(step) {
  for (let i = 1; i <= 4; i++) $("step" + i).classList.toggle("hidden", i !== step);
  document.querySelectorAll("#stepper li").forEach((li) => {
    const n = +li.dataset.step; li.classList.toggle("active", n === step); li.classList.toggle("done", n < step);
  });
  window.scrollTo({ top: 0, behavior: "smooth" });
}

// ---------- header: plan + mode ----------
async function refreshPlan() {
  try {
    const p = await api("/v1/billing/plan");
    S.plan = p.plan;
    $("plan").textContent = p.plan === "pro" ? "Pro" : "Free plan";
    $("plan").className = "pill" + (p.plan === "pro" ? " pro" : "");
    $("goPro").classList.toggle("hidden", p.plan === "pro" || !p.subscription_available);
    S.feeMode = !!p.pay_per_report;
    // DEV_TOKENS / DEV_PRO (testing shortcuts) still work on the server, but the nav shows no dev elements;
    // GET /v1/billing/plan reports them in `dev` for anyone who needs to check.
    $("payStep").classList.toggle("hidden", !S.feeMode);
    document.querySelectorAll("#stepper li[data-step='4']").forEach((li) => { li.textContent = S.feeMode ? "4 · Summary" : "3 · Buy"; });
    if (S.feeMode) $("costHint").textContent = "Legacy fee mode (PAY_PER_REPORT=true): research is free, you pay to unlock the optimized basket.";
    await refreshTokens();
    return p;
  } catch { return null; }
}
// Tokens (D-14): signup tokens + CREEM token packs; Pro adds a rolling window that is spent first.
async function refreshTokens() {
  try {
    const c = await api("/v1/credits");
    S.credits = c;
    const spend = c.spendable ?? c.available;
    const w = c.window;
    $("tokens").textContent = `${spend} tokens` + (w ? ` · Pro ${w.remaining}/${w.limit} per ${w.hours} h` : "");
    $("tokens").className = "pill" + (spend < +$("depth").value ? " warn" : "");
    $("tokens").title = w ? `${c.available} purchased tokens + ${w.remaining} left in your ${w.hours}-hour Pro window (used first)`
      : `${c.available} tokens available, ${c.reserved} held by running research`;
    return c;
  } catch { return null; }
}
(async () => {
  try {
    const h = await api("/health");
    S.mocked = h.use_mocks;
    $("mode").textContent = h.use_mocks ? "demo data · simulated payments" : "live · CREEM test mode";
    $("mode").className = "pill " + (h.use_mocks ? "warn" : "muted hidden");  // J-40: only the demo-data warning shows in the nav
    if (h.use_mocks) await loadDemoCatalog(); else await loadBrowse();
    search(true);
  } catch { $("mode").textContent = "API offline"; $("mode").className = "pill warn"; }
  await refreshPlan();
})();

// ---------- step 1: card browser + deck (J-30) ----------
// The browser opens pre-filled: demo mode = the replay card set; live = every card whose art is cached locally
// (GET /v1/cards/cached). Typing filters that list instantly; in live mode the full catalog search is merged in
// below the local matches, so cards without cached art are still findable. 15 cards per page.
const PAGE_SIZE = 15;  // 3 rows of 5 on a laptop screen
let qTimer = null;
$("q").addEventListener("input", () => { clearTimeout(qTimer); qTimer = setTimeout(() => search(true), 250); });
let browseCards = null;
let demoCatalog = null;  // kept for the beginner-deck code path (mock mode)
async function loadDemoCatalog() {
  try { demoCatalog = (await api("/v1/cards/demo-catalog")).cards; } catch { demoCatalog = null; }
  browseCards = demoCatalog;
}
async function loadBrowse() {
  // cached cards first; an older server (no /cards/cached) or an empty cache falls back to the chase list
  for (const url of ["/v1/cards/cached", "/v1/cards/chase?limit=60"]) {
    try { const cards = (await api(url)).cards || []; if (cards.length) { browseCards = cards; return; } } catch { /* next */ }
  }
  browseCards = null;
}
function filterCards(list, q) {
  const terms = q.toLowerCase().replace(/[#/]/g, " ").split(/\s+/).filter(Boolean);
  if (!terms.length) return list;
  return list.filter((c) => {
    const hay = `${c.name} ${c.set_name || ""} ${c.set_code || ""} ${c.collector_number || ""} ${c.rarity || ""}`.toLowerCase();
    const words = hay.split(/\s+/);
    return terms.every((t) => (/^\d+$/.test(t) ? words.includes(t) : hay.includes(t)));
  });
}
const filterDemo = (q) => filterCards(demoCatalog || [], q);
async function search(newQuery = false) {
  const q = $("q").value.trim();
  if (newQuery) S.page = 0;
  const local = browseCards ? filterCards(browseCards, q) : [];
  const label = S.mocked ? "demo cards" : "cards ready";
  if (browseCards) {
    renderResults(local);
    setStatus($("qStatus"), q ? `${local.length} of ${browseCards.length} ${label}` : `${browseCards.length} ${label}`);
  }
  if (S.mocked || q.length < 2) {
    if (!browseCards && q.length < 2) {  // nothing preloaded: invite a search instead of "No card found"
      S.lastCands = []; $("pager").classList.add("hidden");
      $("results").innerHTML = `<p class="hint">Type a card name above to search the catalog.</p>`;
      setStatus($("qStatus"), "");
    }
    return;
  }
  // live: merge the full catalog search below the local matches
  const seq = ++S.searchSeq;  // R-06a: only the latest query may render (a slow older answer is dropped)
  const key = q.toLowerCase();
  if (!S.searchCache[key] && !local.length) setStatus($("qStatus"), "Searching…", "busy");
  try {
    const r = S.searchCache[key] || await api("/v1/cards/search?q=" + encodeURIComponent(q));
    S.searchCache[key] = r;
    if (seq !== S.searchSeq) return;
    const seen = new Set(local.map((c) => c.catalog_id));
    const merged = local.concat((r.candidates || []).filter((c) => !seen.has(c.catalog_id)));
    renderResults(merged);
    setStatus($("qStatus"), `${merged.length} cards` + (r.mocked ? " · demo catalog" : ""));
  } catch (e) {
    if (seq !== S.searchSeq) return;
    if (!local.length) setStatus($("qStatus"), e.status === 429 ? "Too many searches: wait a moment" : "Search failed: " + e.message, "err");
  }
}
function renderResults(cands) {
  S.lastCands = cands;
  const pages = Math.max(1, Math.ceil(cands.length / PAGE_SIZE));
  S.page = Math.min(Math.max(S.page || 0, 0), pages - 1);
  const start = S.page * PAGE_SIZE, shown = cands.slice(start, start + PAGE_SIZE);
  $("results").innerHTML = shown.length ? shown.map((c, j) => {
    const inDeck = S.items.find((it) => it.card.catalog_id === c.catalog_id);
    return `<div class="result ${inDeck ? "indeck" : ""}">
      ${cardImg(c.catalog_id, c.image_url, 'loading="lazy"')}
      <div class="t">${esc(c.name)}</div>
      <div class="s">${esc(c.set_name || "")} #${esc(c.collector_number || "")}${c.printed_total ? "/" + c.printed_total : ""}</div>
      <button data-i="${start + j}" class="${inDeck ? "" : "primary"} small">${inDeck ? "+1 more" : "Add"}</button></div>`;
  }).join("") : `<p class="hint">No card found.</p>`;
  $("results").querySelectorAll("button").forEach((b) => b.onclick = () => addCard(cands[+b.dataset.i]));
  $("pager").classList.toggle("hidden", pages <= 1);
  $("pgText").textContent = `Page ${S.page + 1} of ${pages}`;
  $("pgPrev").disabled = S.page === 0;
  $("pgNext").disabled = S.page >= pages - 1;
}
const turnPage = (d) => { S.page = (S.page || 0) + d; renderResults(S.lastCands || []); $("results").scrollIntoView({ block: "nearest" }); };
$("pgPrev").onclick = () => turnPage(-1);
$("pgNext").onclick = () => turnPage(1);
const rerenderResults = () => { if (S.lastCands) renderResults(S.lastCands); };
const TRASH_SVG = `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/></svg>`;
function addCard(card) {
  const it = S.items.find((x) => x.card.catalog_id === card.catalog_id);
  if (it) it.quantity = Math.min(it.quantity + 1, 60); else S.items.push({ card, quantity: 1 });
  renderDeck(); rerenderResults();
}
function renderDeck() {
  const n = S.items.reduce((a, it) => a + it.quantity, 0);
  $("deckCount").textContent = n ? `· ${n} cards, ${S.items.length} different` : "";
  $("deck").innerHTML = S.items.length ? S.items.map((it, i) => `<tr>
      <td>${cardImg(it.card.catalog_id, it.card.image_url)}</td>
      <td><b>${esc(it.card.name)}</b> <span class="hint">${esc(it.card.set_name || "")} #${esc(it.card.collector_number || "")}</span></td>
      <td class="n"><span class="qty"><button data-i="${i}" data-d="-1">−</button>
        <input data-i="${i}" value="${it.quantity}" inputmode="numeric"><button data-i="${i}" data-d="1">+</button></span></td>
      <td class="n"><button class="trash" data-rm="${i}" title="Remove ${esc(it.card.name)}" aria-label="Remove ${esc(it.card.name)}">${TRASH_SVG}</button></td></tr>`).join("")
    : `<tr><td colspan="4" class="hint">No cards yet: click “Add” on a card.</td></tr>`;
  $("deck").querySelectorAll("button[data-d]").forEach((b) => b.onclick = () => {
    const it = S.items[+b.dataset.i]; it.quantity = Math.max(1, Math.min(60, it.quantity + +b.dataset.d)); renderDeck();
  });
  $("deck").querySelectorAll("input").forEach((inp) => inp.onchange = () => {
    const v = parseInt(inp.value, 10); S.items[+inp.dataset.i].quantity = Math.max(1, Math.min(60, isNaN(v) ? 1 : v)); renderDeck();
  });
  $("deck").querySelectorAll("button[data-rm]").forEach((b) => b.onclick = () => { S.items.splice(+b.dataset.rm, 1); renderDeck(); rerenderResults(); });
  $("toResearch").disabled = !S.items.length;
  autoDepth();
  save();
}
// Research depth follows the deck size (~6 research actions per distinct card) until the user moves the slider.
let depthTouched = false;
const depthText = () => {
  $("depthText").textContent = `up to ${$("depth").value} tokens · more sources checked · unused tokens come back`;
  if (S.credits) $("tokens").classList.toggle("warn", (S.credits.spendable ?? S.credits.available) < +$("depth").value);
};
const autoDepth = () => { if (!depthTouched) { $("depth").value = Math.min(100, Math.max(20, 10 * S.items.length)); depthText(); } };
$("depth").oninput = () => { depthTouched = true; depthText(); }; depthText();

const KEENABLE_STEPS = new Set(["search_listings", "extract_listing", "investigate_seller", "find_comparables"]);

// ---------- beginner deck suggestion (Riccardo) ----------
// Core Pokémon line of Charizard ex / Pidgeot ex: #1 in CBR's "10 Best Pokémon TCG Decks for Beginners" (Nov 2026),
// also listed as a budget deck. Printings verified in the catalog. Resolved via POST /v1/deck/parse (live or demo).
const BEGINNER_DECK = {
  name: "Charizard ex / Pidgeot ex",
  text: ["4 Charmander (MEW) 4", "2 Charmeleon (MEW) 5", "3 Charizard ex (OBF) 125",
         "2 Pidgey (MEW) 16", "1 Pidgeotto (MEW) 17", "2 Pidgeot ex (OBF) 164"].join("\n"),
  why: "Ranked the #1 beginner deck by CBR (Nov 2026): one clear plan and cheap to build.",
  source: "https://cbr.com/best-beginner-pokemon-tcg-decks-list",
};
$("suggest").onclick = async () => {
  setStatus($("qStatus"), "Finding the beginner deck cards…");
  $("suggest").disabled = true;
  try {
    const r = await api("/v1/deck/parse", { method: "POST", body: { text: BEGINNER_DECK.text } });
    const picked = [], missing = [];
    for (const it of r.items) {
      const exact = it.candidates.filter((c) => String(c.collector_number) === String(it.number));
      const card = exact.length ? exact[0] : null;
      if (card) picked.push({ card, quantity: it.quantity }); else missing.push(it.raw);
    }
    S.items = picked;
    renderDeck(); search();
    $("suggestNote").innerHTML = `<b>Suggested: ${esc(BEGINNER_DECK.name)} core (${picked.reduce((a, x) => a + x.quantity, 0)} Pokémon).</b>
      ${esc(BEGINNER_DECK.why)} Trainer and Energy cards are not included. <a href="${esc(BEGINNER_DECK.source)}" target="_blank" rel="noopener noreferrer">Source ↗</a>`
      + (missing.length ? ` <span class="chip warn">not found: ${esc(missing.join(", "))}</span>` : "");
    $("suggestNote").classList.remove("hidden");
    setStatus($("qStatus"), `${picked.length} cards added`, "ok");
  } catch (e) { setStatus($("qStatus"), "Could not load the suggestion: " + e.message, "err"); }
  $("suggest").disabled = false;
};

const CONDS = { "": null, NM: ["NM"], LP: ["NM", "LP"], MP: ["NM", "LP", "MP"] };

// ---------- step 2: research ----------
$("toResearch").onclick = async () => {
  $("noTokens").classList.add("hidden");
  goto(2);
  $("results2").classList.add("hidden"); $("progress").classList.remove("hidden");
  $("timeline").innerHTML = ""; S.lastSeq = 0; $("meterFill").style.width = "0";
  const cons = { currency: "USD", shipping_unknown: "estimate", shipping_estimate_minor: 499, destination_country: "US" };
  if (CONDS[$("cond").value]) cons.conditions = CONDS[$("cond").value];
  try {
    const r = await api("/v1/research", { method: "POST", body: {
      mode: "deck", basket: toCanonicalBasket(S.items, { minCondition: $("cond").value || null }),  // C1 (R-08)
      constraints: cons, max_credits: +$("depth").value, idempotency_key: crypto.randomUUID() } });
    S.jobId = r.job_id; S.startedAt = Date.now(); save(); pollJob(); refreshTokens();
  } catch (e) {
    if (e.status === 402) return outOfTokens(e.data && e.data.details);
    setStatus($("meterText"), "Could not start research: " + e.message, "err");
  }
};
function outOfTokens(d) {
  goto(1);
  const need = d && d.requested, have = d && d.available;
  $("noTokens").innerHTML = `<div class="banner">Not enough tokens for this research${need != null ? `: it needs up to ${need}, you have ${have}` : ""}.
    Lower the research budget, or top up: <button class="small primary" onclick="buyTokens()">Buy tokens</button>
    <button class="small" onclick="goPro()">Go Pro</button></div>`;
  $("noTokens").classList.remove("hidden");
  refreshTokens();
}
function pollJob() {
  clearTimeout(S.poll);
  S.poll = setTimeout(async () => {
    try {
      const j = await api(`/v1/research/${S.jobId}?after_seq=${S.lastSeq}`);
      for (const ev of j.events) {
        S.lastSeq = Math.max(S.lastSeq, ev.seq);
        const li = document.createElement("li");
        li.innerHTML = `<span>${ev.status === "error" ? "✗" : "✓"}</span><span class="act">${esc(ev.action)}</span>
          <span class="msg">${KEENABLE_STEPS.has(ev.action) && !ev.mocked ? `<span class="chip good">Keenable</span>` : ""}${ev.reason_code ? `<span class="chip">${esc(ev.reason_code.replaceAll("_", " "))}</span>` : ""}${ev.mocked ? `<span class="chip warn">demo data</span>` : ""}${esc(ev.message)}</span><span class="cr">${ev.credits ? ev.credits + " cr" : ""}</span>`;
        $("timeline").appendChild(li);
        $("timeline").scrollTop = $("timeline").scrollHeight;
      }
      const used = j.credits.used, budget = j.credits.budget;
      $("meterFill").style.width = Math.min(100, (100 * used) / budget) + "%";
      setStatus($("meterText"), `${j.status}: ${used} of ${budget} tokens used`);
      if (["succeeded", "failed", "cancelled"].includes(j.status)) {
        if (j.status !== "succeeded" || !j.report) {   // J-34: only failed research is free; a cancel pays for the steps it ran
          refreshTokens();
          const why = j.status === "failed" ? `${j.error || ""} (failed research is free: all ${used} tokens returned)`
            : `stopped after ${used} of ${budget} tokens; the other ${budget - used} came back`;
          return setStatus($("meterText"), `Research ${j.status}: ${why}`, "err");
        }
        // demo recording only: ?hold=<seconds> keeps the research animation on screen at least that long
        const hold = 1000 * +(localStorage.getItem("cs_hold") ?? 22) - (Date.now() - (S.startedAt || 0));
        setTimeout(() => { S.report = j.report; renderPrices(j.report); refreshTokens(); }, Math.max(0, hold));
      } else pollJob();
    } catch (e) { setStatus($("meterText"), "Lost contact with the API: " + e.message, "err"); }
  }, 900);
}
// D-16 saving: cards only, research average vs best price found, over the cards the research priced.
function savingStats(cmp, cur) {
  const scope = cmp.cards_compared < cmp.cards_total ? ` · ${cmp.cards_compared} of ${cmp.cards_total} cards` : "";
  return `
    <div class="stat"><div class="k">Market average (cards only${scope})</div><div class="v">${money(cmp.market_minor, cur)}</div></div>
    <div class="stat ours"><div class="k">Best prices found (cards only${scope})</div><div class="v">${money(cmp.ours_minor, cur)}</div></div>
    <div class="stat save"><div class="k">You save on the cards</div><div class="v">${cmp.savings_minor == null ? "–" : money(cmp.savings_minor, cur)}</div></div>`;
}
// B-13: each card in the summary links to its research page (C2b, /v1/research/{job}/cards/{card})
const researchLink = (cardId, label) => S.jobId && cardId
  ? `<a href="card.html?job=${encodeURIComponent(S.jobId)}&card=${encodeURIComponent(cardId)}" title="How we found this price">${esc(label)}</a>`
  : esc(label);
function notFoundHtml(list) {
  if (!list || !list.length) return "";
  return `<div class="notfound"><h3 class="sub">Cards not found</h3>
    <p class="hint">Not included in the saving above. Try again later or search for them by hand.</p>
    <ul>${list.map((n) => `<li><b>${esc(n.quantity)}× ${esc(n.name || n.card_id)}</b> <span class="hint">· ${esc(n.reason)}</span></li>`).join("")}</ul></div>`;
}
const REJECT_WHY = { currency_mismatch: "other currency", identity_unconfirmed: "not clearly this exact card", price_unknown: "no price stated",
  out_of_stock: "sold out", condition_not_allowed: "condition not allowed", landed_cost_unknown: "shipping unknown", over_max_price: "over your max price" };
function renderPrices(rep) {
  const p = rep.preview;
  if (!p) { // a card-mode report or an older server: nothing to tabulate
    $("progress").classList.add("hidden"); $("results2").classList.remove("hidden");
    $("banner2").innerHTML = `<div class="banner">This report has no deck price summary.</div>`;
    return;
  }
  const cur = p.currency;
  $("progress").classList.add("hidden"); $("results2").classList.remove("hidden");
  $("banner2").innerHTML = (rep.data_label !== "live" ? `<div class="banner">${rep.data_label === "fixture" ? "Demo data: placeholder listings, not live prices." : "Partly demo data."}</div>` : "")
    + (p.partial ? `<div class="banner">Some cards couldn't be fully sourced: see the quantities marked missing.</div>` : "");
  const cmp = p.comparison;
  $("priceRows").innerHTML = p.lines.map((ln) => {
    const avg = cmp ? ln.research_avg_unit_minor : ln.market_unit_minor, best = cmp ? ln.research_best_unit_minor : ln.best_unit_minor;
    const line = cmp ? ln.best_line_minor : ln.items_minor;
    return `<tr>
    <td><div class="pcard">${ln.card_id ? cardImg(ln.card_id, ln.image_url) : ""}<div><b>${esc(ln.name)}</b> <span class="hint">${esc(ln.set_name || "")} #${esc(ln.collector_number || "")}</span>
      ${ln.missing ? `<span class="chip warn">${ln.missing} missing</span>` : ""}
      ${cmp && best != null && ln.best_note ? `<span class="chip" title="${esc(ln.best_note)}">cheapest with ${ln.quantity}+ in stock</span>` : ""}
      ${cmp && best != null && ln.best_covers_quantity === false && ln.quantity > 1 ? `<span class="chip" title="${esc(ln.stock_note || "The listing with the best price doesn't state enough stock for every copy.")}">stock at this price not confirmed</span>` : ""}</div></div></td>
    <td class="n">${ln.quantity}</td>
    <td class="n" title="${cmp ? `average of ${ln.comparable_listings} comparable listing(s) found` : ""}">${money(avg, cur)}</td>
    <td class="n best">${money(best, cur)}</td>
    <td class="n">${money(line, cur)}</td></tr>`;
  }).join("");
  const counted = cmp ? `${cmp.cards_compared} of ${cmp.cards_total} cards` : "";
  $("priceFoot").innerHTML = cmp ? `
    <tr><td colspan="4">Cards at the best price found <span class="hint">(${counted})</span></td><td class="n">${money(cmp.ours_minor, cur)}</td></tr>
    <tr><td colspan="4">Delivery, all sellers (${p.sellers} ${p.sellers === 1 ? "seller" : "sellers"})
      ${p.shipping_estimated ? `<span class="chip warn">includes estimated shipping</span>` : ""}</td><td class="n">${money(p.delivery_minor, cur)}</td></tr>
    <tr><td colspan="4">You pay the sellers <span class="hint">(seller-grouped basket, cards + delivery${p.items_minor != null && cmp.ours_minor != null && p.items_minor > cmp.ours_minor ? "; some copies cost more because the best-price listings have limited stock" : ""})</span></td><td class="n">${money(p.basket_total_minor, cur)}</td></tr>` : `
    <tr><td colspan="4">Cards subtotal</td><td class="n">${money(p.items_minor, cur)}</td></tr>
    <tr><td colspan="4">Delivery, all sellers (${p.sellers} ${p.sellers === 1 ? "seller" : "sellers"})
      ${p.shipping_estimated ? `<span class="chip warn">includes estimated shipping</span>` : ""}</td><td class="n">${money(p.delivery_minor, cur)}</td></tr>
    <tr><td colspan="4">Total with TCG Express</td><td class="n">${money(p.basket_total_minor, cur)}</td></tr>`;
  $("saveStats").innerHTML = cmp ? savingStats(cmp, cur) : `
    <div class="stat"><div class="k">Manual search (cheapest listing per card + its shipping)</div><div class="v">${money(p.baseline_total_minor, cur)}</div></div>
    <div class="stat ours"><div class="k">With TCG Express (optimized basket)</div><div class="v">${money(p.basket_total_minor, cur)}</div></div>
    <div class="stat save"><div class="k">You save</div><div class="v">${p.savings_minor == null ? "–" : money(p.savings_minor, cur)}</div></div>`;
  $("notFound2").innerHTML = notFoundHtml(p.not_found);
  const a = rep.access || {}, fee = a.fee || {}, m = rep.metrics || {};
  $("feeLine").innerHTML = !S.feeMode && !rep.locked
    ? `<span>Research used <b>${m.credits_used ?? "–"}</b> of ${m.credits_budget ?? "–"} tokens${m.credits_budget != null && m.credits_used != null ? ` · ${m.credits_budget - m.credits_used} returned` : ""}. Sellers and buy links are on the next page.</span><b>${m.credits_used ?? "–"} tokens</b>`
    : rep.locked
    ? `<span>Service fee to unlock the seller-grouped basket and buy links <span class="hint">(${esc(fee.why || "")})</span></span><b>${money(fee.fee_minor, fee.currency)}</b>`
    : `<span>${a.plan === "pro" ? "Pro plan: no service fee, every source included." : "Already unlocked."}</span><b>${money(0, cur)}</b>`;
  $("toPay").textContent = rep.locked ? "Continue to payment →" : "See sellers and buy links →";
}
$("back1").onclick = () => goto(1);
$("toPay").onclick = () => (S.report && !S.report.locked ? showSummary() : startPayment());

// ---------- step 3: pay (embedded CREEM checkout) ----------
async function startPayment() {
  goto(3);
  const fee = (S.report.access || {}).fee || {};
  $("payWhat").textContent = `One optimized basket · ${money(fee.fee_minor, fee.currency)} · paid with CREEM (test mode: card 4111 1111 1111 1111, any future date, any CVC).`;
  setStatus($("payStatus"), "Creating checkout…");
  try {
    const c = await api("/v1/billing/checkout", { method: "POST", body: { job_id: S.jobId, ui: "flow" } });
    if (c.mocked) {
      $("payFrameWrap").innerHTML = `<div class="mockpay"><b>Simulated CREEM checkout</b>
        <div class="fakecard">TCG Express deck optimization<br><b>${money(c.fee.fee_minor, c.fee.currency)}</b><br><span class="hint">Demo mode (USE_MOCKS=true): no real payment. In live mode the real CREEM checkout is embedded here.</span></div>
        <button id="simPay" class="primary">Simulate successful payment</button></div>`;
      $("simPay").onclick = async () => {
        setStatus($("payStatus"), "Sending the (simulated, server-side) payment event…");
        const r = await fetch(new URL(c.checkout_url, location.origin).pathname, { method: "POST" }).then((x) => x.json());
        setStatus($("payStatus"), "Payment event: " + r.outcome); waitForUnlock();
      };
    } else {
      $("payFrameWrap").innerHTML = `<iframe src="${esc(safeUrl(c.checkout_url))}" title="CREEM checkout" allow="payment *"></iframe>
        <p class="hint" style="padding:6px 12px">Checkout not loading? <a href="${esc(safeUrl(c.checkout_url))}" target="_blank" rel="noopener">Open it in a new tab</a>; this page unlocks automatically.</p>`;
      waitForUnlock();
    }
    setStatus($("payStatus"), "Waiting for the verified payment…");
  } catch (e) {
    if (e.data && e.data.error === "already_unlocked") return refreshReport().then(showSummary);
    setStatus($("payStatus"), "Checkout failed: " + e.message, "err");
  }
}
async function refreshReport() { const j = await api(`/v1/research/${S.jobId}`); S.report = j.report; return j.report; }
function waitForUnlock() {
  clearTimeout(S.payPoll);
  S.payPoll = setTimeout(async () => {
    try {
      const rep = await refreshReport();
      if (rep && !rep.locked) { setStatus($("payStatus"), "Payment verified ✓", "ok"); return showSummary(); }
    } catch { /* keep polling */ }
    waitForUnlock();
  }, 1500);
}
window.addEventListener("message", (e) => {
  if (e.origin === location.origin && e.data && e.data.type === "cardscout-checkout-returned") {
    setStatus($("payStatus"), "Payment submitted: waiting for CREEM's verified webhook…"); if (S.feeMode) waitForUnlock(); refreshPlan();
  }
});
$("back2").onclick = () => { clearTimeout(S.payPoll); goto(2); };

// ---------- step 4: summary ----------
function showSummary() {
  clearTimeout(S.payPoll);
  goto(4);
  const rep = S.report, p = rep.preview, cur = p.currency, a = rep.access || {};
  const tokenMode = !rep.access;
  const paid = tokenMode || a.plan === "pro" ? 0 : ((a.fee || {}).fee_minor || 0);
  const net = p.savings_minor == null ? null : p.savings_minor - (a.fee && a.fee.currency === cur ? paid : 0);
  const m = rep.metrics || {};
  const cmp = p.comparison;
  $("sumStats").innerHTML = cmp ? `
    ${savingStats(cmp, cur)}
    <div class="stat"><div class="k">You pay the sellers (all cards found + delivery)</div><div class="v">${money(p.basket_total_minor, cur)}</div></div>` : `
    <div class="stat"><div class="k">Manual search would cost</div><div class="v">${money(p.baseline_total_minor, cur)}</div></div>
    <div class="stat ours"><div class="k">You pay the sellers</div><div class="v">${money(p.basket_total_minor, cur)}</div></div>
    ${tokenMode ? `<div class="stat"><div class="k">Research tokens used</div><div class="v">${m.credits_used ?? "–"}</div></div>`
      : `<div class="stat"><div class="k">TCG Express fee</div><div class="v">${money(paid, cur)}</div></div>`}
    <div class="stat save"><div class="k">${tokenMode ? "You save" : "Net saving"}</div><div class="v">${money(net, cur)}</div></div>`;
  $("sumNote").textContent = `${p.cards} cards · ${p.sellers} seller${p.sellers === 1 ? "" : "s"} · ${p.offers_found} listings compared` + (p.shipping_estimated ? " · some shipping is estimated" : "")
    + (cmp && p.delivery_minor != null ? ` · delivery ${money(p.delivery_minor, cur)} is paid on top of the cards` : "")
    + (cmp ? ` · research used ${m.credits_used ?? "–"} tokens` : "");
  const offers = Object.fromEntries((rep.offers || []).map((o) => [o.offer_id, o]));
  const name = (id) => (rep.cards && rep.cards[id] && rep.cards[id].card.name) || id;
  $("sellers").innerHTML = (rep.basket.basket || []).map((g) => {
    const first = g.lines.find((l) => l.url);
    const o0 = offers[(g.lines[0] || {}).offer_id] || {};
    const sellerName = o0.seller_name
      ? esc(o0.seller_name) + (o0.source && o0.source !== o0.seller_name ? ` <span class="hint">· ${esc(o0.source)}</span>` : "")
      : esc(o0.source || g.seller_key);
    return `<div class="seller"><div class="sh"><span>${sellerName}</span><span>${money(g.subtotal_minor, cur)}</span></div>
      <table><tr><th>Card</th><th class="n">Qty</th><th class="n">Unit</th><th>Listing</th></tr>
      ${g.lines.map((l) => `<tr><td>${researchLink(l.card_id, name(l.card_id))} ${l.shipping_estimated ? `<span class="chip warn">shipping estimated</span>` : ""}${l.stock_assumed ? `<span class="chip warn" title="The listing doesn't state its stock, so we count it as 1 copy">stock assumed: 1</span>` : ""}</td>
        <td class="n">${l.quantity}</td><td class="n">${money(l.unit_price_minor, cur)}</td>
        <td>${l.url ? `<a href="${esc(safeUrl(l.url))}" target="_blank" rel="noopener">Buy at seller ↗</a>` : (tokenMode ? `<span class="hint">no link found</span>` : `<span class="hint">link is a Pro feature</span>`)}
          ${offers[l.offer_id] && offers[l.offer_id].observed_at ? `<span class="hint"> · seen ${esc(offers[l.offer_id].observed_at.slice(0, 10))}</span>` : ""}</td></tr>`).join("")}
      <tr><td colspan="2">Order shipping</td><td class="n">${money(g.order_shipping_minor, cur)}</td><td>${first ? "" : ""}</td></tr></table></div>`;
  }).join("");
  $("unfulfilled").innerHTML = p.not_found ? notFoundHtml(p.not_found) : (rep.basket.unfulfilled || []).length
    ? `<div class="banner">Not found: ${rep.basket.unfulfilled.map((u) => `${u.missing}× ${esc(name(u.card_id))}`).join(", ")}</div>` : "";
  const rejected = Object.fromEntries((rep.basket.ineligible || []).map((i) => [i.offer_id, i.reason]));
  if (tokenMode || a.level === "full") {
    $("allSources").innerHTML = `<h3 class="sub">All sources found ${tokenMode ? "" : `<span class="chip good">Pro</span>`}</h3>
      <table><tr><th>Card</th><th>Source</th><th class="n">Price</th><th class="n">Shipping</th><th></th></tr>
      ${(rep.offers || []).map((o) => `<tr class="${rejected[o.offer_id] ? "rejected" : ""}"><td>${esc(name(o.card_id))}</td><td>${esc(o.seller_name || o.source)}
        ${rejected[o.offer_id] ? `<span class="chip warn" title="Not used in the basket">not used: ${esc(REJECT_WHY[rejected[o.offer_id]] || rejected[o.offer_id].replace(/_/g, " "))}</span>` : ""}</td>
        <td class="n">${money(o.price_minor, o.currency || cur)}</td><td class="n">${o.shipping_minor == null ? "unknown" : money(o.shipping_minor, o.currency || cur)}</td>
        <td><a href="${esc(safeUrl(o.url))}" target="_blank" rel="noopener">open ↗</a></td></tr>`).join("")}</table>`;
  } else {
    $("allSources").innerHTML = rep.offers_hidden ? `<div class="locknote">${rep.offers_hidden} more listings were compared for this deck.
      <b>Go Pro</b> to see every source and skip the service fee. <button class="small" onclick="goPro()">Go Pro</button></div>` : "";
  }
}
$("restart").onclick = () => { S.jobId = null; S.report = null; save(); goto(1); };

// ---------- token pack (CREEM one-time) ----------
async function buyTokens() {
  try {
    const pack = ((S.credits && S.credits.packs) || [])[0] || { pack: "credits_small" };
    const c = await api("/v1/billing/checkout", { method: "POST", body: { pack: pack.pack, ui: "flow" } });
    $("modal").classList.remove("hidden"); $("modalTitle").textContent = "Buy research tokens";
    const what = pack.credits ? `${pack.credits} tokens · ${money(pack.price_minor, pack.currency)}` : "Token pack";
    if (c.mocked) {
      $("modalBody").innerHTML = `<div class="mockpay"><b>Simulated CREEM checkout</b>
        <div class="fakecard">${esc(what)}<br><span class="hint">Demo mode: no real payment. Tokens are added only after the (simulated) signed webhook.</span></div>
        <button id="simPack" class="primary">Simulate successful payment</button></div>`;
      $("simPack").onclick = async () => { await fetch(new URL(c.checkout_url, location.origin).pathname, { method: "POST" }); await afterTopUp(); };
    } else {
      $("modalBody").innerHTML = `<p class="hint" style="padding:8px 14px">${esc(what)} · CREEM test mode: card 4111 1111 1111 1111. Tokens appear after CREEM's verified webhook.</p>
        <iframe src="${esc(safeUrl(c.checkout_url))}" title="CREEM checkout" allow="payment *"></iframe>`;
      const before = (S.credits && S.credits.available) || 0;
      const tick = async () => { const n = await refreshTokens(); if (n && n.available > before) return afterTopUp(); if (!$("modal").classList.contains("hidden")) setTimeout(tick, 2000); };
      setTimeout(tick, 2000);
    }
  } catch (e) { alert("Could not start the checkout: " + e.message); }
}
async function afterTopUp() { $("modal").classList.add("hidden"); $("noTokens").classList.add("hidden"); await refreshTokens(); }
window.buyTokens = buyTokens;
$("buyTokens").onclick = buyTokens;

// ---------- Pro subscription ----------
async function goPro() {
  try {
    const c = await api("/v1/billing/subscribe?ui=flow", { method: "POST" });
    $("modal").classList.remove("hidden"); $("modalTitle").textContent = "TCG Express Pro";
    if (c.mocked) {
      $("modalBody").innerHTML = `<div class="mockpay"><b>Simulated CREEM subscription checkout</b>
        <div class="fakecard">TCG Express Pro · monthly<br><span class="hint">A fresh allowance of research tokens every few hours, used before your purchased tokens. Demo mode: no real payment.</span></div>
        <button id="simSub" class="primary">Simulate subscription</button></div>`;
      $("simSub").onclick = async () => { await fetch(new URL(c.checkout_url, location.origin).pathname, { method: "POST" }); await afterPro(); };
    } else {
      $("modalBody").innerHTML = `<iframe src="${esc(safeUrl(c.checkout_url))}" title="CREEM subscription" allow="payment *"></iframe>`;
      const tick = async () => { const p = await refreshPlan(); if (p && p.plan === "pro") return afterPro(); if (!$("modal").classList.contains("hidden")) setTimeout(tick, 2000); };
      setTimeout(tick, 2000);
    }
  } catch (e) { alert("Could not start the subscription: " + e.message); }
}
async function afterPro() {
  $("modal").classList.add("hidden"); $("noTokens").classList.add("hidden"); await refreshPlan();
  if (S.jobId) { await refreshReport(); if (!$("step2").classList.contains("hidden")) renderPrices(S.report); else if (!$("step4").classList.contains("hidden") || !$("step3").classList.contains("hidden")) showSummary(); }
}
window.goPro = goPro;
$("goPro").onclick = goPro;
$("modalClose").onclick = () => $("modal").classList.add("hidden");

// ---------- boot: restore deck; handle the CREEM return (inside the iframe or after a full redirect) ----------
(function boot() {
  const params = new URLSearchParams(location.search);
  try { const st = JSON.parse(localStorage.getItem("cs_flow") || "{}"); S.items = st.items || []; S.jobId = st.jobId || null; } catch { /* fresh */ }
  if (params.get("checkout") === "returned") {
    if (window.top !== window) { // we are the success page inside the embedded checkout
      window.parent.postMessage({ type: "cardscout-checkout-returned", kind: params.get("kind"), job_id: params.get("job_id") }, location.origin);
      document.body.innerHTML = `<div class="mockpay"><b>Payment submitted ✓</b><p class="hint">Waiting for the verified webhook…</p></div>`;
      return;
    }
    history.replaceState(null, "", location.pathname);
    if (params.get("kind") === "optimization" && (params.get("job_id") || S.jobId)) {
      S.jobId = params.get("job_id") || S.jobId; save();
      goto(3); $("payWhat").textContent = "Returned from CREEM."; setStatus($("payStatus"), "Waiting for the verified payment…");
      renderDeck(); return waitForUnlock();
    }
  }
  // J-32: "?add=<catalog_id>" from a landing-page card: add it once, then clean the URL so a reload doesn't add it again.
  const addId = params.get("add");
  if (addId) {
    history.replaceState(null, "", location.pathname);
    let card = null;
    try { card = JSON.parse(sessionStorage.getItem("cs_add") || "null"); sessionStorage.removeItem("cs_add"); } catch { /* none */ }
    if (card && card.catalog_id === addId) { addCard(card); return; }
    renderDeck();
    return api(`/v1/cards/${encodeURIComponent(addId)}`).then((c) => { // C1 CanonicalCard → the deck's card shape
      if (c && c.card_id === addId) addCard({ catalog_id: c.card_id, game: "pokemon", name: c.name, set_name: c.set_name,
        set_code: c.set_id, collector_number: c.number, printed_total: c.printed_total, rarity: c.rarity,
        language: c.language, release_date: null, image_url: c.image_url, reference_prices: [] });
    }).catch(() => {});
  }
  renderDeck();
})();
