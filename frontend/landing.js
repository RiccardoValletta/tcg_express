// Landing page (J-26): fanned hero cards + "Top chase cards" grid from GET /v1/cards/chase.
// Images come from our own cache (/v1/cards/{id}/image); the catalog link is only a fallback.
(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https:\/\//.test(u || "") ? u : "");
  const img = (id) => `/v1/cards/${encodeURIComponent(id)}/image`;
  // Hero centre: the demo card (always cached); sides: the first two chase cards. Fallback if the API is down.
  const HERO_CENTER = "sv3pt5-199";
  const HERO_FALLBACK = ["sv3pt5-6", "sv3pt5-199", "sv3pt5-151"];

  function fallbackOnError(el, url) {
    el.addEventListener("error", () => { const f = safeUrl(url); if (f && el.src !== f) el.src = f; }, { once: true });
  }

  function setHero(ids) {
    const [l, m, r] = ["left", "mid", "right"].map((k) => document.querySelector(`.fan-card.${k}`));
    [[l, ids[0]], [m, ids[1]], [r, ids[2]]].forEach(([el, id]) => {
      if (!id) return;
      el.src = img(id);
      const a = el.closest("a.fan-link");
      if (a) { a.href = addHref(id); a.dataset.add = id; }
    });
  }

  // J-32: clicking a card opens the deck builder with that card added. The card's catalog record travels in
  // sessionStorage (same origin); the URL only carries its id, and flow.js checks the two match.
  const byId = new Map();
  const addHref = (id) => `flow.html?add=${encodeURIComponent(id)}`;
  function remember(c) { if (c && c.catalog_id) byId.set(c.catalog_id, c); }
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[data-add]");
    if (!a) return;
    const c = byId.get(a.dataset.add);
    try { if (c) sessionStorage.setItem("cs_add", JSON.stringify(c)); } catch { /* storage off: flow.js looks the id up */ }
  });

  function render(cards, note) {
    if (note) $("chaseNote").textContent = note;
    if (!cards.length) {
      $("chaseGrid").innerHTML = `<div class="chase-empty muted">No chase cards to show right now.</div>`;
      return;
    }
    cards.forEach(remember);
    $("chaseGrid").innerHTML = cards.map((c) => `
      <a class="chase-card" href="${addHref(c.catalog_id)}" data-add="${esc(c.catalog_id)}" title="Add ${esc(c.name)} to your deck">
        <img src="${img(c.catalog_id)}" data-fallback="${esc(safeUrl(c.image_url))}" alt="${esc(c.name)}" loading="lazy">
        <figcaption>
          <div class="name">${esc(c.name)}</div>
          <div class="meta">${esc(c.set_name || c.set_code || "")}${c.collector_number ? ` · #${esc(c.collector_number)}` : ""}</div>
          ${c.rarity ? `<span class="rarity">${esc(c.rarity)}</span>` : ""}
          <span class="add">+ Add to deck</span>
        </figcaption>
      </a>`).join("");
    $("chaseGrid").querySelectorAll("img[data-fallback]").forEach((el) => fallbackOnError(el, el.dataset.fallback));
  }

  setHero(HERO_FALLBACK);
  fetch("/v1/cards/chase?limit=24")
    .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
    .then((d) => {
      const cards = d.cards || [];
      cards.forEach(remember);
      const sides = cards.filter((c) => c.catalog_id !== HERO_CENTER && c.cached).slice(0, 2).map((c) => c.catalog_id);
      if (sides.length === 2) setHero([sides[0], HERO_CENTER, sides[1]]);
      render(cards, "The rarest printings from the newest sets, ranked by rarity, not by price.");
    })
    .catch(() => render([], null));
})();
