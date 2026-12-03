// TCG Express (formerly CardScout) motion layer (J-20, feat/jaime-J-20-page-identity).
// Purely presentational: it watches the DOM that flow.js renders and adds animations at each waiting step.
// It never calls the API, never changes data or text meaning, and does nothing under prefers-reduced-motion
// except the non-animated parts (loader overlays, busy states). Remove the <script> tag and the page works as before.
"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const attr = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const watch = (el, fn, opts) => el && new MutationObserver(fn).observe(el, opts);

  // ---------- 1. step transitions ----------
  document.querySelectorAll("main > section.card").forEach((sec) => {
    let wasHidden = sec.classList.contains("hidden");
    watch(sec, () => {
      const hidden = sec.classList.contains("hidden");
      if (wasHidden && !hidden) { sec.classList.remove("cs-enter"); void sec.offsetWidth; sec.classList.add("cs-enter"); }
      if (!hidden && sec.id === "step4") setTimeout(celebrate, 150);
      if (wasHidden && !hidden && sec.id === "step2") syncScan();
      wasHidden = hidden;
    }, { attributes: true, attributeFilter: ["class"] });
  });

  // ---------- 2. search: skeleton tiles if results take longer than a blink ----------
  const results = $("results"), q = $("q");
  let skelTimer = null, rendering = false;
  const skeletons = (n) => Array.from({ length: n }, () => `<div class="cs-skel" aria-hidden="true"><i></i><i></i><i></i></div>`).join("");
  q && q.addEventListener("input", () => {
    clearTimeout(skelTimer);
    if (q.value.trim().length < 2) return;
    skelTimer = setTimeout(() => { rendering = true; results.innerHTML = skeletons(6); rendering = false; }, 450);
  });
  watch(results, () => { if (!rendering) clearTimeout(skelTimer); }, { childList: true });

  // holo tilt + sheen on card tiles (pointer-following)
  if (!calm) {
    results && results.addEventListener("pointermove", (e) => {
      const tile = e.target.closest(".result"); if (!tile) return;
      const r = tile.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
      tile.style.setProperty("--mx", (x * 100).toFixed(1) + "%"); tile.style.setProperty("--my", (y * 100).toFixed(1) + "%");
      tile.style.setProperty("--ry", ((x - .5) * 10).toFixed(2) + "deg"); tile.style.setProperty("--rx", ((.5 - y) * 10).toFixed(2) + "deg");
    });
    results && results.addEventListener("pointerout", (e) => {
      const tile = e.target.closest(".result");
      if (tile && !tile.contains(e.relatedTarget)) ["--rx", "--ry"].forEach((p) => tile.style.removeProperty(p));
    });
  }

  // ---------- 3. busy buttons (beginner-deck lookup is a network call) ----------
  const busy = (btn) => watch(btn, () => btn.classList.toggle("cs-busy", btn.disabled), { attributes: true, attributeFilter: ["disabled"] });
  busy($("suggest"));

  // new or changed deck rows flash briefly
  const deck = $("deck");
  let lastRows = new Map(), primed = false;
  watch(deck, () => {
    const now = new Map();
    deck.querySelectorAll("tr").forEach((tr) => {
      const name = tr.querySelector("b"), qty = tr.querySelector("input");
      if (!name) return;
      const key = name.textContent + "|" + (tr.querySelector(".hint") || {}).textContent;
      now.set(key, qty ? qty.value : "");
      if (primed && lastRows.get(key) !== now.get(key)) tr.classList.add("cs-new");
    });
    lastRows = now; primed = true;
  }, { childList: true });

  // ---------- 4. research: card scanner while the agent works ----------
  const progress = $("progress"), timeline = $("timeline"), meterText = $("meterText");
  // (scan state lives with the pack-opening code below)
  // Flavor lines while the agent works (J-25). Playful, not status: the factual line below them counts the real steps.
  const FLAVOR = [
    "Ripping open booster packs…", "Sleeving the pulls…", "Double-sleeving the chase card…",
    "Checking corners for whitening…", "Squinting at the centering…", "Grading it in our heads: easy 10…",
    "Digging through the bulk bin…", "Rifling through the 25-cent box…", "Asking the shop what's in the back…",
    "Haggling over shipping…", "Sorting the binder by set number…", "Peeking at the rare slot…",
    "Counting energy cards nobody needs…", "Smelling the fresh pack ink…", "Trading two bulk rares for a dream…",
    "Holding the holo up to the light…", "Shuffling the deck, then shuffling it again…", "Not weighing packs. We'd never…",
    "Comparing price tags across the card shops…", "Minting a fresh top-loader…",
  ];
  let lastFlavor = -1;
  function nextFlavor() {
    let i; do { i = Math.floor(Math.random() * FLAVOR.length); } while (i === lastFlavor && FLAVOR.length > 1);
    lastFlavor = i; return FLAVOR[i];
  }
  let flavorTimer = null;
  // ---------- pack opening (J-26) ----------
  // Built from the deck the user is researching (flow.js keeps it in localStorage "cs_flow").
  // Each loop opens a different, realistic booster (see packContents); the user's deck cards show up in it.
  // Decorative only: the factual step counts sit below it.
  const RARITY_RANK = [[/special illustration|hyper|secret|gold/i, 6], [/illustration/i, 5], [/ultra|full art/i, 4],
    [/double rare|\bex\b|\bv(max|star)?\b/i, 3], [/holo|rare/i, 2]];
  const rank = (c) => { for (const [re, n] of RARITY_RANK) if (re.test(`${c.rarity || ""} ${c.name || ""}`)) return n; return 1; };
  // Pack library (J-31): every loop assembles a NEW booster at runtime from per-set pools (GET /v1/cards/pack-pool:
  // energy, commons, uncommons, rares = the hit slot). The user's deck cards are priority guests: each pack features
  // 1–2 of them, rotated so every deck card turns up over time, each in the slot of its rarity (an ex or better can be
  // the hit). Only cards whose image has already loaded are used, and no card repeats within a pack, so a pack never
  // shows blanks or the same card twice. Slots: 1 energy, 4 commons, 3 uncommons, 1 reverse holo, 1 hit.
  const PACK_SETS = ["sv3pt5", "sv3", "sv8pt5", "sv10", "sv8", "sv5", "sv6", "sv4pt5", "sv7", "sv9", "me1", "sv6pt5"];
  const asCard = (c) => ({ id: c.catalog_id, img: `/v1/cards/${encodeURIComponent(c.catalog_id)}/image`, fallback: "",
    name: c.name, rarity: c.rarity });
  const setOf = (id) => String(id || "").replace(/-[^-]*$/, "");
  const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
  const shuffle = (arr) => arr.map((v) => [Math.random(), v]).sort((x, y) => x[0] - y[0]).map((x) => x[1]);
  const loaded = new Set();                   // card ids whose art is in the browser cache
  function preload(c) {
    if (loaded.has(c.id)) return Promise.resolve(true);
    return new Promise((res) => { const i = new Image(); i.onload = () => { loaded.add(c.id); res(true); }; i.onerror = () => res(false); i.src = c.img; });
  }
  const pools = {};                           // set id -> {ready: Promise, data: {common, uncommon, rare, energy} | null}
  function loadPool(setId) {
    if (setId in pools) return pools[setId].ready;
    const entry = pools[setId] = { data: null, ready: null };
    entry.ready = fetch(`/v1/cards/pack-pool?set_id=${encodeURIComponent(setId)}`).then((r) => (r.ok ? r.json() : null)).then((d) => {
      if (!d) return;
      entry.data = { common: d.common.map(asCard), uncommon: d.uncommon.map(asCard), rare: (d.rare || []).map(asCard), energy: d.energy.map(asCard) };
      const all = [...entry.data.energy, ...entry.data.common, ...entry.data.uncommon, ...entry.data.rare];
      return Promise.race([Promise.all(all.map(preload)), new Promise((r) => setTimeout(r, 2500))]);
    }).catch(() => {});
    return entry.ready;
  }
  let hits = [], hitsReady = null;            // cached chase list: hit fallback when a set has no loaded rare yet
  function loadHits() {
    if (hitsReady) return hitsReady;
    hitsReady = fetch("/v1/cards/chase?limit=40").then((r) => (r.ok ? r.json() : { cards: [] }))
      .then((d) => { hits = (d.cards || []).filter((c) => c.cached && c.catalog_id).map(asCard); hits.slice(0, 12).forEach(preload); }).catch(() => {});
    return hitsReady;
  }
  function deckCards() {
    try {
      const seen = new Set();
      return (JSON.parse(localStorage.getItem("cs_flow") || "{}").items || []).map((it) => it.card || {}).filter((c) => c.catalog_id && !seen.has(c.catalog_id) && seen.add(c.catalog_id))
        .map((c) => ({ id: c.catalog_id, img: `/v1/cards/${encodeURIComponent(c.catalog_id)}/image`,
          fallback: /^https?:\/\//.test(c.image_url || "") ? c.image_url : "", name: c.name, rarity: c.rarity }));
    } catch { return []; }
  }
  const lastShown = new Map();               // card id -> pack number it last appeared in (least recent first)
  let packNo = 0;
  let deckQueue = [];                          // rotation: every deck card gets featured before any repeats
  function featured(deck) {
    if (!deck.length || (deck.length === 1 && Math.random() < 1 / 3)) return [];  // a lone card: 2 packs in 3
    const want = Math.min(deck.length, deck.length > 2 && Math.random() < 0.5 ? 2 : 1), out = [];
    for (let guard = 0; out.length < want && guard < deck.length * 3; guard++) {
      if (!deckQueue.length) deckQueue = shuffle(deck.map((c) => c.id));
      const c = deck.find((d) => d.id === deckQueue.shift());
      if (c && !out.includes(c)) out.push(c);
    }
    return out;
  }
  const slotOf = (c) => { const r = (c.rarity || "").toLowerCase(); return r === "uncommon" ? "uncommon" : rank(c) >= 3 ? "hit" : rank(c) >= 2 ? "rev" : "common"; };
  function packContents(deck) {
    const guests = featured(deck);
    deck.forEach((c) => { loadPool(setOf(c.id)); preload(c); });     // pools for the deck's sets…
    const ready = Object.entries(pools).filter(([, p]) => p.data).map(([id]) => id);
    const wanted = guests.length && Math.random() < 0.75 ? setOf(guests[0].id) : pick(ready.length ? ready : PACK_SETS);
    const setId = pools[wanted] && pools[wanted].data ? wanted : (ready.length ? pick(ready) : wanted);
    loadPool(pick(PACK_SETS));                                        // …and one more library set for the next packs
    const pool = (pools[setId] && pools[setId].data) || { common: [], uncommon: [], rare: [], energy: [] };
    const used = new Set(deck.map((c) => c.id));                      // deck cards only appear as guests
    const take = (list, n) => {                                       // n distinct, loaded, least recently shown
      const out = [];
      for (const c of shuffle(list).sort((x, y) => (lastShown.get(x.id) ?? -1) - (lastShown.get(y.id) ?? -1))) { if (out.length >= n) break; if (!used.has(c.id) && loaded.has(c.id)) { used.add(c.id); out.push(c); } }
      return out;
    };
    const g = { common: [], uncommon: [], rev: [], hit: [] };
    guests.forEach((c) => g[slotOf(c)].push(c));
    let chase = g.hit.shift() || take(pool.rare, 1)[0] || take(hits, 1)[0];
    g.rev.push(...g.hit);                                             // a second ex in the pack goes to the reverse slot
    if (!chase) chase = g.rev.shift() || g.uncommon.shift() || g.common.shift();
    if (!chase) return { cards: [], chase: null };
    const commons = [...g.common.slice(0, 4)]; commons.push(...take(pool.common, 4 - commons.length));
    const uncommons = [...g.uncommon.slice(0, 3)]; uncommons.push(...take(pool.uncommon, 3 - uncommons.length));
    const rev = g.rev[0] || g.common[4] || g.uncommon[3] || take([...pool.uncommon, ...pool.common], 1)[0];
    const cards = [...take(pool.energy, 1), ...shuffle(commons), ...shuffle(uncommons)];
    if (rev) cards.push({ ...rev, rev: true });
    packNo += 1;
    [...cards, chase].forEach((c) => lastShown.set(c.id, packNo));
    return { cards, chase: { ...chase, hit: true } };
  }
  const faceHtml = (c) => `<img src="${attr(c.img)}" ${c.fallback ? `data-fallback="${attr(c.fallback)}"` : ""} alt="" draggable="false">`;
  const cardHtml = (c, cls = "") => `<div class="pk-card ${cls}${c.rev ? " pk-rev" : ""}"><div class="pk-inner"><div class="pk-back"><b class="ae-word ae-top">tcg</b><b class="ae-word ae-bot">express</b></div>
    <div class="pk-face">${faceHtml(c)}</div></div></div>`;

  let scan = null, timers = [];
  const later = (ms, fn) => timers.push(setTimeout(fn, ms));
  // The opening follows how collectors open a pack for suspense: the cards come out face down, the last 2–4 cards
  // at the back are cut to the front (so the hits end up last), the stack is turned face up, and each front card is
  // peeled off (slid left, then pulled to a loose pile on the right, a bit further right each time, at a random
  // angle). The last card, the hit, is then drawn to the centre and shown with the holo effect.
  function playPack(stage) {
    if (!scan) return;
    const deck = deckCards();
    const { cards, chase } = packContents(deck);
    if (!chase) { later(800, () => playPack(stage)); return; }  // pools still loading
    const order = [...cards, { ...chase, chase: true }];          // reveal order: energy, commons, uncommons, reverse, hit
    const n = order.length, k = Math.min(n - 2, 2 + Math.floor(Math.random() * 3));  // cards cut from back to front
    const inPack = [...order.slice(k), ...order.slice(0, k)];     // as they sit in the pack: the cut block at the back
    stage.innerHTML = `<div class="pk-burst"></div>
      <div class="pk-pack"><div class="pk-crimp pk-top"></div><div class="pk-foil"><i></i><i></i><i></i><small class="ae-tag">booster pack</small><b class="ae-word"><span>tcg</span> express</b><small class="ae-tag ae-sub">pokémon · 10 cards</small></div><div class="pk-crimp"></div></div>
      ${inPack.map((c) => cardHtml(c, c.chase ? "pk-chase" : "").replace('class="pk-card', `data-i="${order.indexOf(c)}" class="pk-card`)).join("")}`;
    const pack = stage.querySelector(".pk-pack");
    const els = [];                                               // els[i] = card revealed i-th
    stage.querySelectorAll(".pk-card").forEach((el) => { els[+el.dataset.i] = el; });
    const w = stage.clientWidth, half = Math.min(w, 640) / 2;
    const stackX = -Math.min(150, half - 90), pileX = Math.min(20, half - 200), pileStep = Math.max(6, Math.min(18, (half - 70 - pileX) / Math.max(n - 2, 1)));
    const set = (el, x, y, r = 0, sc = 1) => { el.style.setProperty("--x", `${x}px`); el.style.setProperty("--y", `${y}px`); el.style.setProperty("--r", `${r}deg`); el.style.setProperty("--s", sc); };
    const depth = (i) => (i < k ? n - k + i : i - k);             // position in the pack, 0 = front
    const rnd = (a, b) => a + Math.random() * (b - a);
    els.forEach((el, i) => { el.style.zIndex = 50 - depth(i); set(el, depth(i) * 0.6, 70); });
    requestAnimationFrame(() => pack.classList.add("in"));
    later(800, () => pack.classList.add("wiggle"));
    later(1500, () => pack.classList.add("torn"));
    later(2000, () => {                                           // pulled out face down; the pack slides away behind
      pack.style.zIndex = 1;
      pack.classList.add("drop");
      els.forEach((el, i) => { el.classList.add("out"); set(el, depth(i) * 0.6, -6 - depth(i) * 1.2); });
    });
    later(2600, () => pack.remove());
    later(2800, () => els.forEach((el, i) => set(el, stackX + depth(i) * 0.6, -depth(i) * 1.2)));  // stack to the left
    const cut = els.slice(0, k);                                  // the back block
    later(3500, () => cut.forEach((el, j) => set(el, stackX - 95 - j * 2, 46 + j * 2, -12)));       // slide it out the bottom
    later(4050, () => cut.forEach((el, i) => { el.style.zIndex = 60 - i; set(el, stackX - 40, -40 - i * 1.2, -4); }));  // over the top
    later(4450, () => els.forEach((el, i) => set(el, stackX + i * 0.6, -i * 1.2)));                 // squared up: front = first reveal
    later(5000, () => els.forEach((el) => el.classList.add("flip")));                               // turn the stack face up
    let t = 5750;
    const hit = els[n - 1];
    els.slice(0, n - 2).forEach((el, i) => {                      // peel the front card: left, then onto the pile
      later(t, () => { el.style.zIndex = 100 + i; set(el, stackX - 70, -22, -10); });
      later(t + 300, () => set(el, pileX + i * pileStep, rnd(-6, 12), rnd(-10, 10), 0.8));
      t += 820;
    });
    // J-33 suspense: the last card covering the hit lifts, hovers and trembles over it, slowly slides a little
    // aside, and only then is whipped onto the pile. No glow before the reveal: the holo starts with the shine class.
    const cover = els[n - 2], ci = n - 2;
    if (cover) {
      t += 250;
      later(t, () => { cover.style.zIndex = 100 + ci; cover.classList.add("pk-tease"); set(cover, stackX + 4, -20, -1, 1.05); });
      later(t + 1000, () => { cover.classList.add("pk-slowmove"); set(cover, stackX - 30, -16, -5, 1.05); });
      later(t + 1900, () => { cover.classList.remove("pk-tease", "pk-slowmove"); cover.classList.add("pk-whip"); set(cover, stackX - 80, -26, -12); });
      later(t + 2120, () => set(cover, pileX + ci * pileStep, rnd(-6, 12), rnd(-10, 10), 0.8));
      t += 2300;
    }
    later(t + 350, () => { stage.classList.add("pk-hitting"); hit.style.zIndex = 300; set(hit, 0, -8, 0, 1.12); });
    later(t + 850, () => { hit.classList.add("shine"); stage.querySelector(".pk-burst").classList.add("go"); });
    later(t + 3600, () => { stage.classList.remove("pk-hitting"); els.forEach((el, i) => {   // off they go, next pack
      el.classList.add("gone");
      set(el, (i % 2 ? 1 : -1) * rnd(420, 620), rnd(-160, 120), rnd(-70, 70));
    }); });
    later(t + 4400, () => playPack(stage));
  }
  function staticPack(stage) {               // reduced motion: the result of a pack, no movement
    const { cards, chase } = packContents(deckCards());
    if (!chase) { later(800, () => staticPack(stage)); return; }
    stage.innerHTML = cards.map((c) => cardHtml(c, "out flip")).join("") + cardHtml(chase, "pk-chase out flip shine");
    const els = [...stage.querySelectorAll(".pk-card")], n = els.length - 1;
    els.slice(0, n).forEach((el, i) => { el.style.setProperty("--x", `${(i - (n - 1) / 2) * Math.min(56, (stage.clientWidth - 240) / Math.max(n - 1, 1))}px`); el.style.setProperty("--y", "18px");
      el.style.setProperty("--r", `${(i - (n - 1) / 2) * 6}deg`); el.style.setProperty("--s", ".72"); el.style.zIndex = 10 + i; });
    els[n].style.zIndex = 40; els[n].style.setProperty("--s", "1.05");
  }
  function startScan() {
    if (scan) return;
    scan = document.createElement("div");
    scan.className = "cs-scan cs-pack"; scan.setAttribute("aria-hidden", "true");
    scan.innerHTML = `<div class="pk-stage"></div>
      <div class="cs-say"><b>Scouting the best prices…</b><span class="cs-line">${nextFlavor()}</span>
      <span class="cs-facts"><span class="cs-count">0</span> research steps · <span class="cs-keen">0</span> via Keenable</span></div>`;
    progress.prepend(scan);
    const stage = scan.querySelector(".pk-stage");
    const me = scan;  // wait briefly for the first pools so the first pack is complete too
    const d0 = deckCards();
    loadHits();
    const first = Promise.all([...new Set([...d0.map((c) => setOf(c.id)), ...(d0.length ? [] : PACK_SETS.slice(0, 2))])].map(loadPool));
    Promise.race([first, new Promise((r) => setTimeout(r, 1500))])
      .then(() => { if (scan === me) (calm ? staticPack : playPack)(stage); });
    const line = scan.querySelector(".cs-line");
    flavorTimer = setInterval(() => {
      if (calm) { line.textContent = nextFlavor(); return; }
      line.classList.add("cs-swap");
      setTimeout(() => { line.textContent = nextFlavor(); line.classList.remove("cs-swap"); }, 250);
    }, calm ? 5000 : 2800);
  }
  function stopScan() { timers.forEach(clearTimeout); timers = []; clearInterval(flavorTimer); if (scan) scan.remove(); scan = null; }
  // the panel starts visible in the markup, so also sync when step 2 opens or the timeline is reset for a new run
  const syncScan = () => (progress.classList.contains("hidden") || $("step2").classList.contains("hidden") ? stopScan() : startScan());
  watch(progress, syncScan, { attributes: true, attributeFilter: ["class"] });
  watch(timeline, (muts) => {
    if (!timeline.children.length) { stopScan(); return syncScan(); }
    muts.forEach((m) => m.addedNodes.forEach((n) => n.nodeType === 1 && n.classList.add("cs-new")));
    if (!scan) return;
    scan.querySelector(".cs-count").textContent = timeline.children.length;
    scan.querySelector(".cs-keen").textContent = timeline.querySelectorAll(".chip.good").length;
  }, { childList: true });
  // a failed run keeps its error text visible: drop the scanner so the error isn't buried
  watch(meterText, () => { if (meterText.classList.contains("err")) stopScan(); }, { attributes: true, attributeFilter: ["class"] });

  // ---------- 5. checkout: branded loader until the embedded CREEM page has loaded ----------
  const payWrap = $("payFrameWrap"), modalBody = $("modalBody");
  function coverFrames(root) {
    root.querySelectorAll("iframe:not([data-cs])").forEach((f) => {
      f.dataset.cs = "1";
      const box = f.parentElement; if (getComputedStyle(box).position === "static") box.style.position = "relative";
      const cover = document.createElement("div");
      cover.className = "cs-load"; cover.innerHTML = `<div class="cs-ring"></div><div>Opening the secure CREEM checkout…</div>`;
      box.prepend(cover);
      const done = () => { cover.classList.add("gone"); setTimeout(() => cover.remove(), 500); };
      f.addEventListener("load", done, { once: true });
      setTimeout(done, 12000); // never hide the checkout behind a loader for long
    });
  }
  watch(payWrap, () => coverFrames(payWrap), { childList: true });
  watch(modalBody, () => coverFrames(modalBody), { childList: true });

  // payment status: pulse while waiting for the verified webhook
  const payStatus = $("payStatus");
  const pulse = () => {
    const t = payStatus.textContent.toLowerCase();
    const waiting = /waiting|creating|sending/.test(t) && !payStatus.classList.contains("err");
    if (waiting !== payStatus.classList.contains("cs-wait")) payStatus.classList.toggle("cs-wait", waiting);
  };
  watch(payStatus, pulse, { childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ["class"] });
  pulse();

  // ---------- 6. numbers count up (savings stats) ----------
  // a saving tile is only green when there is a real saving: zero, negative or unknown values get a neutral look
  const markSaving = (container) => container.querySelectorAll(".stat.save").forEach((st) => {
    const v = (st.querySelector(".v") || {}).textContent || "";
    st.classList.toggle("cs-nosave", !/^\$?[\d,.]+$/.test(v.trim()) || parseFloat(v.replace(/[^\d.]/g, "")) === 0);
  });
  function countUp(container) {
    markSaving(container);
    if (calm) return;
    container.querySelectorAll(".stat .v").forEach((v) => {
      const final = v.textContent, m = final.match(/^(-?)([^\d-]*)([\d,]+(?:\.\d+)?)(.*)$/);
      if (!m || v.dataset.csCounted === final) return;
      v.dataset.csCounted = final;
      const [, sign, pre, num, post] = m, target = parseFloat(num.replace(/,/g, "")), dec = (num.split(".")[1] || "").length;
      const fmt = new Intl.NumberFormat("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
      const t0 = performance.now(), dur = 900;
      const step = (t) => {
        const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3);
        v.textContent = p < 1 ? sign + pre + fmt.format(target * e) + post : final;
        if (p < 1 && v.dataset.csCounted === final) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
  }
  ["saveStats", "sumStats"].forEach((id) => { const el = $(id); watch(el, () => countUp(el), { childList: true }); });

  // ---------- 7. unlock celebration ----------
  let lastBurst = 0;
  function celebrate() {
    const net = document.querySelector("#sumStats .stat.save");
    if (calm || !net || net.classList.contains("cs-nosave") || Date.now() - lastBurst < 4000) return;
    lastBurst = Date.now();
    const colors = ["#22d3ee", "#6d4aff", "#f472b6", "#fbbf24", "#3fd29b"];
    const box = document.createElement("div"); box.className = "cs-burst"; box.setAttribute("aria-hidden", "true");
    box.innerHTML = Array.from({ length: 36 }, (_, i) => {
      const a = (i / 36) * Math.PI * 2 + Math.random() * .4, d = 160 + Math.random() * 220;
      return `<i style="--c:${colors[i % colors.length]};--dx:${(Math.cos(a) * d).toFixed(0)}px;--dy:${(Math.sin(a) * d + 120).toFixed(0)}px;--rot:${(Math.random() * 540).toFixed(0)}deg;animation-delay:${(Math.random() * .12).toFixed(2)}s"></i>`;
    }).join("");
    document.body.appendChild(box);
    setTimeout(() => box.remove(), 1700);
  }
})();
