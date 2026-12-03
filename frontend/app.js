// TCG Express (formerly CardScout) local frontend (served by the backend at /app/). Owner: Riccardo. Contract: docs/contracts.md
"use strict";
const $ = (id) => document.getElementById(id);
const S = { lines: [], jobId: null, lastSeq: 0, poll: null, checkoutId: null };

const user = () => localStorage.getItem("cs_user") || "demo";
$("user").value = user();
$("user").addEventListener("change", (e) => { localStorage.setItem("cs_user", e.target.value.trim() || "demo"); refreshCredits(); checkLastRun(); });

async function api(path, opts = {}) {
  const res = await fetch(path, {
    ...opts,
    headers: { "Content-Type": "application/json", "X-Demo-User": user(), ...(opts.headers || {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  let data = null;
  try { data = await res.json(); } catch { /* empty */ }
  if (!res.ok) { const e = new Error((data && data.message) || res.statusText); e.status = res.status; e.data = data; throw e; }
  return data;
}

const money = (minor, cur = "USD") =>
  minor == null ? "unknown" : new Intl.NumberFormat("en-US", { style: "currency", currency: cur }).format(minor / 100);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");
const setStatus = (el, msg, cls = "") => { el.textContent = msg; el.className = "status " + cls; };

function goto(step) {
  for (let i = 1; i <= 4; i++) $("step" + i).classList.toggle("hidden", i !== step);
  document.querySelectorAll("#stepper li").forEach((li) => {
    const n = +li.dataset.step;
    li.classList.toggle("active", n === step);
    li.classList.toggle("done", n < step);
  });
  window.scrollTo({ top: 0, behavior: "smooth" });
}

async function refreshCredits() {
  try {
    const c = await api("/v1/credits");
    $("credits").textContent = `${c.available} credits` + (c.reserved ? ` (+${c.reserved} reserved)` : "");
    const pack = (c.packs || [])[0];
    if (pack) {  // show what the server actually sells (single-optimization product: Jaime, objective 2)
      $("price").textContent = new Intl.NumberFormat("en-IE", { style: "currency", currency: pack.currency }).format(pack.price_minor / 100);
      $("priceNote").textContent = `${pack.credits} research credits · one deck run uses up to 40`;
    }
    return c;
  } catch { $("credits").textContent = "– credits"; return null; }
}

async function health() {
  try {
    const h = await fetch("/health").then((r) => r.json());
    $("mode").textContent = h.use_mocks ? "replay mode" : "live";
    $("mode").className = "pill " + (h.use_mocks ? "warn" : "muted hidden");  // J-40: only the replay warning shows
  } catch { $("mode").textContent = "API offline"; $("mode").className = "pill warn"; }
}

// ---------- step 1: deck ----------
// Beginner suggestion: core Pokémon line of Charizard ex / Pidgeot ex, ranked #1 in CBR's
// "10 Best Pokémon TCG Decks for Beginners" (Nov 2026) and listed as a budget deck. Printings verified in the catalog.
const BEGINNER_DECK = {
  name: "Charizard ex / Pidgeot ex",
  text: ["4 Charmander (MEW) 4", "2 Charmeleon (MEW) 5", "3 Charizard ex (OBF) 125",
         "2 Pidgey (MEW) 16", "1 Pidgeotto (MEW) 17", "2 Pidgeot ex (OBF) 164"].join("\n"),
  why: "Ranked the #1 beginner deck by CBR (Nov 2026): one clear plan (Pidgeot ex finds any card each turn, Charizard ex gets stronger as you fall behind) and cheap to build.",
  source: "https://cbr.com/best-beginner-pokemon-tcg-decks-list",
};
$("suggest").onclick = () => {
  $("deck").value = BEGINNER_DECK.text;
  $("suggestNote").innerHTML = `<b>Suggested: ${esc(BEGINNER_DECK.name)} core (14 Pokémon).</b> ${esc(BEGINNER_DECK.why)}
    The 46 Trainer and Energy cards are not included (cheap staples). <a href="${esc(BEGINNER_DECK.source)}" target="_blank" rel="noopener noreferrer">Source ↗</a>`;
  $("suggestNote").classList.remove("hidden");
  $("parse").click();
};
$("parse").onclick = async () => {
  setStatus($("parseStatus"), "Checking cards…");
  $("lines").innerHTML = ""; $("parseErrors").innerHTML = ""; $("toPay").disabled = true;
  try {
    const r = await api("/v1/deck/parse", { method: "POST", body: { text: $("deck").value } });
    S.lines = r.items.map((it) => {
      const exact = it.candidates.filter((c) => it.number && String(c.collector_number) === String(it.number));
      const pick = exact.length === 1 ? exact[0] : (it.candidates.length === 1 ? it.candidates[0] : null);
      return { ...it, selected: pick ? pick.catalog_id : null };
    });
    renderLines();
    $("parseErrors").innerHTML = r.errors.map((e) => `<div class="err-line">Line ${e.line_no}: “${esc(e.raw)}”: ${esc(e.error)}</div>`).join("");
    setStatus($("parseStatus"), `${S.lines.length} card lines`, "ok");
  } catch (e) { setStatus($("parseStatus"), "Could not check deck: " + e.message, "err"); }
};

function renderLines() {
  $("lines").innerHTML = S.lines.map((ln, i) => `
    <div class="line">
      <div class="head"><div><b>${ln.quantity}× ${esc(ln.name)}</b> <span class="hint">${esc(ln.set || "")} ${esc(ln.number || "")}</span></div>
        <span class="hint">${ln.candidates.length ? (ln.selected ? "✓ identity confirmed" : "pick the exact card") : "no catalog match"}${ln.warning ? " · " + esc(ln.warning) : ""}</span></div>
      <div class="cands">${ln.candidates.map((c) => `
        <button class="cand ${ln.selected === c.catalog_id ? "sel" : ""}" data-line="${i}" data-id="${esc(c.catalog_id)}">
          <img src="${esc(safeUrl(c.image_url))}" alt="" loading="lazy">
          <div class="t">${esc(c.name)}</div>
          <div class="s">${esc(c.set_name)} #${esc(c.collector_number)}${c.printed_total ? "/" + c.printed_total : ""}</div>
          <div class="s">${esc(c.rarity || "")}</div>
        </button>`).join("")}</div>
    </div>`).join("");
  document.querySelectorAll(".cand").forEach((b) => b.onclick = () => {
    S.lines[+b.dataset.line].selected = b.dataset.id; renderLines();
  });
  $("toPay").disabled = !(S.lines.length && S.lines.every((l) => l.selected));
}

$("toPay").onclick = async () => { goto(2); const c = await refreshCredits(); if (c && c.available >= 1) unlockResearch(); };

// ---------- step 2: pay ----------
function unlockResearch() {
  setStatus($("payStatus"), "Payment verified: credits available", "ok");
  $("toResearch").disabled = false;
}

$("checkout").onclick = async () => {
  setStatus($("payStatus"), "Creating checkout…");
  try {
    const r = await api("/v1/billing/checkout", { method: "POST", body: { pack: "credits_small" } });
    S.checkoutId = r.checkout_id;
    localStorage.setItem("cs_pending_deck", JSON.stringify(S.lines));
    if (r.mocked) {
      $("simulate").classList.remove("hidden");
      $("simulate").dataset.url = new URL(r.checkout_url, location.origin).pathname;
      setStatus($("payStatus"), "Test mode without CREEM keys: simulate the payment.");
    } else {
      location.href = r.checkout_url; // CREEM hosted checkout; returns to /v1/billing/return → /app/?checkout=returned
    }
  } catch (e) { setStatus($("payStatus"), "Checkout failed: " + e.message, "err"); }
};

$("simulate").onclick = async () => {
  try {
    await fetch($("simulate").dataset.url, { method: "POST" });
    await waitForCredits();
  } catch (e) { setStatus($("payStatus"), "Simulation failed: " + e.message, "err"); }
};

async function waitForCredits(tries = 40) {
  setStatus($("payStatus"), "Waiting for the verified payment webhook…");
  for (let i = 0; i < tries; i++) {
    const c = await refreshCredits();
    if (c && c.available > 0) return unlockResearch();
    await new Promise((r) => setTimeout(r, 1500));
  }
  setStatus($("payStatus"), "No verified payment yet. If you paid, the webhook may be delayed.", "err");
}

// ---------- step 3: research ----------
$("toResearch").onclick = async () => {
  goto(3);
  $("timeline").innerHTML = ""; S.lastSeq = 0;
  try {
    const r = await api("/v1/research", { method: "POST", body: {
      mode: "deck",
      items: S.lines.map((l) => ({ catalog_id: l.selected, quantity: l.quantity })),
      constraints: { currency: "USD", shipping_unknown: "estimate", shipping_estimate_minor: 499, destination_country: "US" },
      max_credits: 40,
      idempotency_key: crypto.randomUUID(),
    } });
    S.jobId = r.job_id;
    pollJob();
  } catch (e) {
    if (e.status === 402) { goto(2); setStatus($("payStatus"), "Payment required: not enough credits for this research.", "err"); }
    else setStatus($("meterText"), "Could not start research: " + e.message, "err");
  }
};

function pollJob() {
  clearTimeout(S.poll);
  S.poll = setTimeout(async () => {
    try {
      const j = await api(`/v1/research/${S.jobId}?after_seq=${S.lastSeq}`);
      for (const ev of j.events) addEvent(ev);
      const pct = j.credits.budget ? Math.min(100, (100 * j.credits.used) / j.credits.budget) : 0;
      $("meterFill").style.width = pct + "%";
      $("meterText").textContent = `${j.status} · ${j.credits.used}/${j.credits.budget} credits used`;
      if (["succeeded", "failed", "cancelled"].includes(j.status)) {
        refreshCredits();
        if (j.report) { renderReport(j.report); goto(4); }
        else setStatus($("meterText"), `Research ${j.status}${j.error ? ": " + j.error : ""}. Unused credits were released.`, "err");
        return;
      }
    } catch (e) { setStatus($("meterText"), "Polling error: " + e.message, "err"); }
    pollJob();
  }, 1200);
}

function addEvent(ev) {
  S.lastSeq = Math.max(S.lastSeq, ev.seq);
  const icon = ev.status === "done" ? "✓" : ev.status === "error" ? "✗" : "•";
  const li = document.createElement("li");
  li.innerHTML = `<span>${icon}</span><span class="act">${esc(ev.action)}</span>
    <span class="msg">${ev.reason_code ? `<span class="chip">${esc(ev.reason_code)}</span>` : ""}${ev.mocked ? `<span class="chip warn">replay data</span>` : ""}${esc(ev.message)}</span>
    <span class="cr">${ev.credits ? ev.credits + " cr" : ""}</span>`;
  $("timeline").appendChild(li);
  $("timeline").scrollTop = $("timeline").scrollHeight;
}

$("cancel").onclick = async () => { if (S.jobId) await api(`/v1/research/${S.jobId}/cancel`, { method: "POST" }).catch(() => {}); };

// ---------- step 4: basket ----------
function renderReport(rep) {
  const b = rep.basket || {};
  const cur = b.currency || "USD";
  const cardName = (id) => (rep.cards[id] && rep.cards[id].card.name) || id;
  const offers = Object.fromEntries((rep.offers || []).map((o) => [o.offer_id, o]));

  $("banner").innerHTML = rep.data_label !== "live"
    ? `<div class="banner">${rep.data_label === "fixture" ? "Replay data: not live prices." : "Partly replay data: steps marked “replay data” did not come from a live lookup."}</div>` : "";
  if (b.partial) $("banner").innerHTML += `<div class="banner">Partial basket: some cards could not be fully sourced (see below).</div>`;

  const save = rep.savings_minor;
  $("totals").innerHTML = `
    <div class="stat"><div class="k">Basket total (cards + shipping)</div><div class="v">${money(b.total_minor, cur)}</div></div>
    <div class="stat"><div class="k">Baseline: cheapest listed price per card</div><div class="v">${money(rep.baseline && rep.baseline.total_minor, cur)}</div></div>
    <div class="stat save"><div class="k">You save</div><div class="v">${save == null ? "n/a" : money(save, cur)}</div></div>
    <div class="stat"><div class="k">Solver</div><div class="v" style="font-size:16px">${esc(b.status || "–")}${b.solver && b.solver.gap ? ` · gap ${(b.solver.gap * 100).toFixed(1)}%` : ""}</div>
      <div class="hint">${rep.metrics.actions} research steps · ${rep.metrics.credits_used} credits</div></div>`;

  $("groups").innerHTML = (b.basket || []).map((g) => {
    const [src, ...rest] = g.seller_key.split(":");
    const seller = rest.join(":") || src;
    return `<div class="seller"><div class="sh"><span>${esc(seller)} <span class="chip">${esc(src)}</span></span><span>${money(g.subtotal_minor, cur)}</span></div>
      <table><tr><th>Card</th><th class="n">Qty</th><th class="n">Unit</th><th class="n">Item shipping</th><th>Listing</th></tr>
      ${g.lines.map((l) => {
        const o = offers[l.offer_id] || {};
        return `<tr><td>${esc(cardName(l.card_id))} ${o.condition ? `<span class="chip">${esc(o.condition)}</span>` : ""}
            ${l.shipping_estimated ? `<span class="chip warn">shipping estimated</span>` : ""}${l.stock_assumed ? `<span class="chip warn">stock assumed</span>` : ""}
            ${o.observed_at ? `<div class="hint">seen ${esc(o.observed_at.slice(0, 10))}</div>` : ""}</td>
          <td class="n">${l.quantity}</td><td class="n">${money(l.unit_price_minor, cur)}</td>
          <td class="n">${l.item_shipping_minor ? money(l.item_shipping_minor, cur) : "–"}</td>
          <td><a href="${esc(safeUrl(l.url))}" target="_blank" rel="noopener noreferrer">View listing ↗</a></td></tr>`;
      }).join("")}
      <tr><td colspan="3">Order shipping</td><td class="n">${money(g.order_shipping_minor, cur)}</td><td></td></tr></table></div>`;
  }).join("") || `<p class="hint">No basket could be built from the eligible offers.</p>`;

  $("unfulfilled").innerHTML = (b.unfulfilled || []).length
    ? `<h3>Not fulfilled</h3><ul>${b.unfulfilled.map((u) => `<li>${esc(cardName(u.card_id))}: ${u.missing} missing</li>`).join("")}</ul>` : "";

  const excl = b.ineligible || [];
  $("excludedBox").classList.toggle("hidden", !excl.length);
  $("excluded").innerHTML = `<table><tr><th>Card</th><th>Source</th><th>Price</th><th>Reason</th></tr>${excl.map((x) => {
    const o = offers[x.offer_id] || {};
    return `<tr><td>${esc(cardName(o.card_id))}</td><td><a href="${esc(safeUrl(o.url))}" target="_blank" rel="noopener noreferrer">${esc(o.source || "?")}</a></td>
      <td>${money(o.price_minor, o.currency || cur)}</td><td><span class="chip">${esc(x.reason.replaceAll("_", " "))}</span></td></tr>`;
  }).join("")}</table>`;

  $("limits").innerHTML = `<h3>Limitations</h3><ul class="hint">${(rep.limitations || []).map((l) => `<li>${esc(l)}</li>`).join("")}</ul>`;
}

$("restart").onclick = () => { S.jobId = null; goto(1); checkLastRun(); };

// Demo safety: reopen the latest finished basket (keeps its own data label/banner).
async function checkLastRun() {
  try {
    const r = await api("/v1/research-latest?mode=deck");
    $("lastRun").classList.remove("hidden");
    $("lastRun").title = `finished ${r.finished_at || ""}`;
    $("lastRun").onclick = () => { renderReport(r.report); goto(4); };
  } catch { $("lastRun").classList.add("hidden"); }
}

// ---------- boot ----------
(async function boot() {
  await health();
  await refreshCredits();
  checkLastRun();
  const params = new URLSearchParams(location.search);
  if (params.get("checkout") === "returned") {
    const saved = localStorage.getItem("cs_pending_deck");
    if (saved) { S.lines = JSON.parse(saved); renderLines(); }
    history.replaceState(null, "", location.pathname);
    goto(2);
    waitForCredits();
  }
})();
