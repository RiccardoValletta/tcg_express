// B-13 (Riccardo): one card's research page. Renders a C2b `CardResearchPage` (contracts/README.md → C2b) from
// GET /v1/research/{job}/cards/{card}. Without a job (or ?sample=1) it shows the contract's example file, clearly labeled.
(function (root) {
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");
  const money = (m, cur) => (m == null ? "–" : new Intl.NumberFormat("en-US", { style: "currency", currency: cur || "USD" }).format(m / 100));
  const day = (iso) => (iso ? String(iso).replace("T", " ").replace(/:\d\dZ$/, " UTC").replace(/Z$/, " UTC") : "–");
  const REASON = { no_price: "no price stated", identity_unconfirmed: "not clearly this exact card", unsupported_currency: "currency we can't show",
    other_currency: "other currency", sold_out: "sold out", condition_not_allowed: "condition not allowed",
    price_outlier: "suspected wrong item (price far from reference)", duplicate: "duplicate listing merged" };
  const STATUS = { complete: "Complete", partial: "Partial", no_offers: "No offers found", failed: "Research failed" };

  function badge(p, sample) {
    if (sample) return `<div class="banner">Example data from the contract sample file: not a real research run.</div>`;
    if (p.data_label === "fixture") return `<div class="banner">Demo data: placeholder or replayed listings, not live prices.</div>`;
    if (p.data_label === "mixed") return `<div class="banner">Partly demo data: some steps used replayed or placeholder data.</div>`;
    return "";
  }

  function listingRow(li, cur, bestId) {
    const ship = li.shipping_minor == null ? "unknown" : money(li.shipping_minor, li.currency || cur) + (li.shipping_scope === "per_item" ? " / item" : li.shipping_scope === "per_order" ? " / order" : "");
    const stock = li.quantity_available == null ? "not stated" : li.quantity_available;
    return `<tr class="${li.listing_id === bestId ? "bestrow" : ""}">
      <td>${esc(li.vendor_name || li.vendor_id || li.source)}${li.listing_id === bestId ? ` <span class="chip good">best offer</span>` : ""}${li.mocked ? ` <span class="chip warn">demo</span>` : ""}
        <div class="hint">${esc(li.source || "")}</div></td>
      <td class="n">${money(li.unit_price_minor, li.currency || cur)}</td><td>${esc(li.condition || "not stated")}</td>
      <td class="n">${esc(stock)}</td><td class="n">${esc(ship)}</td>
      <td class="hint">${esc(day(li.observed_at))}${li.page_acquired_at ? `<div>indexed copy ${esc(day(li.page_acquired_at))}</div>` : ""}</td>
      <td>${li.listing_url ? `<a href="${esc(safeUrl(li.listing_url))}" target="_blank" rel="noopener">open ↗</a>` : ""}</td></tr>`;
  }

  // CardResearchPage -> HTML. Pure (no DOM), so it can be tested in Node.
  function renderResearchPage(p, opts = {}) {
    const cur = p.currency, r = p.research || {}, c = p.card || {}, best = p.best_listing;
    const bestId = best && best.listing_id;
    const img = c.card_id ? `<img class="cardart" src="/v1/cards/${encodeURIComponent(c.card_id)}/image" data-fallback="${esc(safeUrl(c.image_url))}" alt="">` : "";
    return `${badge(p, opts.sample)}
    <div class="rp-head">${img}<div>
      <h2>${esc(c.name)} <span class="hint">${esc(c.set_name || "")} #${esc(c.number || "")}${c.printed_total ? "/" + esc(c.printed_total) : ""}</span></h2>
      <p class="hint">Researched ${esc(day(p.researched_at))} · ${esc(STATUS[r.status] || r.status || "")} · ${esc(c.quantity)} wanted · asking prices, not completed sales</p>
    </div></div>
    <div class="totals">
      <div class="stat"><div class="k">Average asking price (${esc(r.comparable_listing_count)} listing${r.comparable_listing_count === 1 ? "" : "s"})</div><div class="v">${money(r.average_asking_price_minor, cur)}</div></div>
      <div class="stat ours"><div class="k">Best offer</div><div class="v">${best ? money(best.unit_price_minor, best.currency || cur) : "–"}</div></div>
      <div class="stat"><div class="k">Left out of the numbers</div><div class="v">${esc(r.excluded_listing_count ?? 0)}</div></div>
    </div>
    ${best ? `<div class="bestbox"><b>Best offer:</b> ${esc(best.vendor_name || best.vendor_id || best.source)} at ${money(best.unit_price_minor, best.currency || cur)}
      ${p.best_listing_covers_quantity === false ? `<span class="chip warn">stock doesn't cover all ${esc(c.quantity)} copies</span>` : ""}
      ${best.listing_url ? ` · <a href="${esc(safeUrl(best.listing_url))}" target="_blank" rel="noopener">Buy at seller ↗</a>` : ""}</div>`
      : `<div class="banner">No qualifying offer for this card.</div>`}
    <h3 class="sub">Why these numbers</h3>
    <p>${esc((p.explanation || {}).average)}</p><p>${esc((p.explanation || {}).best_listing)}</p>
    ${(r.notes || []).length ? `<ul class="hint">${r.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}
    <h3 class="sub">All listings found (${(p.listings || []).length})</h3>
    <table><tr><th>Seller</th><th class="n">Price</th><th>Condition</th><th class="n">Stock</th><th class="n">Shipping</th><th>Seen</th><th></th></tr>
      ${(p.listings || []).map((li) => listingRow(li, cur, bestId)).join("") || `<tr><td colspan="7" class="hint">No listings.</td></tr>`}</table>
    <h3 class="sub">Left out, by reason</h3>
    ${(p.exclusions || []).length ? `<ul>${p.exclusions.map((e) => `<li>${esc(e.count)} × ${esc(REASON[e.reason] || e.reason.replace(/_/g, " "))}</li>`).join("")}</ul>`
      : `<p class="hint">Nothing was left out.</p>`}
    <h3 class="sub">Evidence</h3>
    <table><tr><th>Value</th><th>From</th><th>Source</th><th>Retrieved</th><th class="n">Confidence</th></tr>
      ${(p.evidence || []).map((e) => `<tr><td>${esc(e.field)}: <b>${esc(e.value ?? "–")}</b></td>
        <td><a href="${esc(safeUrl(e.url))}" target="_blank" rel="noopener">${esc((e.url || "").replace(/^https?:\/\//, "").slice(0, 48))}</a></td>
        <td>${esc(e.source_type === "keenable_fetch" ? "Keenable fetch" : e.source_type)}${e.source_type === "fixture" ? ` <span class="chip warn">demo</span>` : ""}</td>
        <td class="hint">${esc(day(e.retrieved_at))}</td><td class="n">${esc(Math.round((e.confidence || 0) * 100))}%</td></tr>`).join("")
        || `<tr><td colspan="5" class="hint">No evidence recorded.</td></tr>`}</table>`;
  }

  root.renderResearchPage = renderResearchPage;
  if (typeof module !== "undefined") module.exports = { renderResearchPage };

  // ---------- browser boot ----------
  if (typeof document === "undefined" || !document.getElementById("rp")) return;
  const q = new URLSearchParams(location.search), job = q.get("job"), card = q.get("card");
  const out = document.getElementById("rp"), status = document.getElementById("rpStatus");
  document.addEventListener("error", (e) => {  // card art: our cache first, catalog link as fallback
    const t = e.target;
    if (t.tagName === "IMG" && t.dataset.fallback) { const f = t.dataset.fallback; delete t.dataset.fallback; if (f !== "#") t.src = f; }
  }, true);
  async function load() {
    if (job && card && q.get("sample") !== "1") {
      const res = await fetch(`/v1/research/${encodeURIComponent(job)}/cards/${encodeURIComponent(card)}`,
        { headers: { "X-Demo-User": localStorage.getItem("cs_user") || "demo" } });
      if (res.ok) { out.innerHTML = renderResearchPage(await res.json()); status.textContent = ""; return; }
      status.textContent = res.status === 404 ? "This research page isn't available (unknown job or card, or not yours)." : `Couldn't load the research page (${res.status}).`;
      return;
    }
    const sample = await (await fetch("fixtures/card_research_page.demo.json")).json();
    out.innerHTML = renderResearchPage(sample, { sample: true });
    status.textContent = "";
  }
  load().catch((e) => { status.textContent = "Couldn't load the research page: " + e.message; });
})(typeof window !== "undefined" ? window : globalThis);
