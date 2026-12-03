// CardScout motion layer (J-20, feat/jaime-J-20-page-identity).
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
  // Two cases, same show: a multi-card deck puts a few deck cards + cached real filler cards in each pack and the rarest deck card
  // is the holo chase; a single card is itself the chase. Decorative only: the factual step counts sit below it.
  const RARITY_RANK = [[/special illustration|hyper|secret|gold/i, 6], [/illustration/i, 5], [/ultra|full art/i, 4],
    [/double rare|\bex\b|\bv(max|star)?\b/i, 3], [/holo|rare/i, 2]];
  const rank = (c) => { for (const [re, n] of RARITY_RANK) if (re.test(`${c.rarity || ""} ${c.name || ""}`)) return n; return 1; };
  // Filler cards: real cards whose art is already in our image cache (landing page's chase list), so they load
  // instantly. Fetched once; until it arrives (or if it fails) the deck's own cards fill the pack.
  let fillerPool = null, fillersReady = null;
  function loadFillers() {
    if (fillersReady) return fillersReady;
    fillerPool = [];
    fillersReady = fetch("/v1/cards/chase?limit=40").then((r) => (r.ok ? r.json() : { cards: [] })).then((d) => {
      fillerPool = (d.cards || []).filter((c) => c.cached && c.catalog_id).map((c) => ({ id: c.catalog_id,
        img: `/v1/cards/${encodeURIComponent(c.catalog_id)}/image`, fallback: "", name: c.name, rarity: c.rarity, filler: true }));
      fillerPool.slice(0, 12).forEach((c) => { const i = new Image(); i.src = c.img; });
    }).catch(() => {});
    return fillersReady;
  }
  function deckCards() {
    try {
      return (JSON.parse(localStorage.getItem("cs_flow") || "{}").items || []).map((it) => it.card || {}).filter((c) => c.catalog_id)
        .map((c) => ({ id: c.catalog_id, img: `/v1/cards/${encodeURIComponent(c.catalog_id)}/image`,
          fallback: /^https?:\/\//.test(c.image_url || "") ? c.image_url : "", name: c.name, rarity: c.rarity }));
    } catch { return []; }
  }
  const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
  const shuffle = (arr) => arr.map((v) => [Math.random(), v]).sort((x, y) => x[0] - y[0]).map((x) => x[1]);
  function packContents(deck) {
    const pool = fillerPool || [];
    if (!deck.length) {                       // nothing to research yet: a pack of cached real cards
      const cards = shuffle(pool).slice(0, 6);
      return cards.length ? { cards: cards.slice(1), chase: cards[0] } : { cards: [], chase: null };
    }
    const top = Math.max(...deck.map(rank));
    const chase = pick(deck.filter((c) => rank(c) === top));
    const others = shuffle(deck.filter((c) => c !== chase)).slice(0, 4);
    const fill = shuffle(pool.filter((c) => !deck.some((d) => d.id === c.id))).slice(0, 5 - others.length);
    const cards = [...others, ...fill];
    const spare = shuffle(deck.filter((c) => c !== chase && !cards.includes(c)));
    while (cards.length < 5) cards.push(spare.pop() || pick(deck));  // no filler list: deck cards, repeats last
    return { cards: shuffle(cards), chase };
  }
  const faceHtml = (c) => `<img src="${attr(c.img)}" ${c.fallback ? `data-fallback="${attr(c.fallback)}"` : ""} alt="" draggable="false">`;
  const cardHtml = (c, cls = "") => `<div class="pk-card ${cls}"><div class="pk-inner"><div class="pk-back"><span>CS</span></div>
    <div class="pk-face">${faceHtml(c)}</div></div></div>`;

  let scan = null, timers = [];
  const later = (ms, fn) => timers.push(setTimeout(fn, ms));
  function playPack(stage) {
    if (!scan) return;
    const deck = deckCards();
    const { cards, chase } = packContents(deck);
    if (!chase) { later(800, () => playPack(stage)); return; }  // filler list still loading
    stage.innerHTML = `<div class="pk-burst"></div>
      <div class="pk-pack"><div class="pk-crimp pk-top"></div><div class="pk-foil"><b>CardScout</b><small>BOOSTER · DECK SCOUT</small></div><div class="pk-crimp"></div></div>
      ${cards.map((c) => cardHtml(c)).join("")}${cardHtml(chase, "pk-chase")}`;
    const pack = stage.querySelector(".pk-pack"), els = [...stage.querySelectorAll(".pk-card")];
    const n = els.length - 1, spread = Math.min(92, (stage.clientWidth - 170) / Math.max(n - 1, 1));
    els.forEach((el, i) => { el.style.setProperty("--x", `${(i - n / 2) * 2}px`); el.style.setProperty("--y", "70px"); el.style.zIndex = 10 + i; });
    requestAnimationFrame(() => pack.classList.add("in"));
    later(800, () => pack.classList.add("wiggle"));
    later(1500, () => pack.classList.add("torn"));
    later(2000, () => {                       // cards are pulled out on top; the pack slides away behind them
      pack.style.zIndex = 1;
      pack.classList.add("drop");
      els.forEach((el, i) => { el.classList.add("out"); el.style.setProperty("--y", `${-6 - i * 2}px`); });
    });
    later(2600, () => pack.remove());
    let t = 2900;
    els.slice(0, n).forEach((el, i) => {      // reveal each card, then fan it out
      later(t, () => el.classList.add("flip"));
      later(t + 520, () => {
        el.style.setProperty("--x", `${(i - (n - 1) / 2) * spread}px`);
        el.style.setProperty("--y", `${Math.abs(i - (n - 1) / 2) * 10 + 18}px`);
        el.style.setProperty("--r", `${(i - (n - 1) / 2) * 6}deg`);
        el.style.setProperty("--s", ".78");
      });
      t += 760;
    });
    const ch = els[n];
    later(t + 150, () => { ch.style.zIndex = 40; ch.style.setProperty("--s", "1.12"); ch.style.setProperty("--y", "-10px"); });
    later(t + 650, () => { ch.classList.add("flip", "shine"); stage.querySelector(".pk-burst").classList.add("go"); });
    later(t + 3300, () => els.forEach((el, i) => {   // off they go, next pack
      el.classList.add("gone");
      el.style.setProperty("--x", `${(i % 2 ? 1 : -1) * (420 + Math.random() * 200)}px`);
      el.style.setProperty("--y", `${-160 + Math.random() * 280}px`);
      el.style.setProperty("--r", `${(Math.random() - .5) * 140}deg`);
    }));
    later(t + 4100, () => playPack(stage));
  }
  function staticPack(stage) {               // reduced motion: the result of a pack, no movement
    const { cards, chase } = packContents(deckCards());
    if (!chase) { later(800, () => staticPack(stage)); return; }
    stage.innerHTML = cards.map((c) => cardHtml(c, "out flip")).join("") + cardHtml(chase, "pk-chase out flip shine");
    const els = [...stage.querySelectorAll(".pk-card")], n = els.length - 1;
    els.slice(0, n).forEach((el, i) => { el.style.setProperty("--x", `${(i - (n - 1) / 2) * 70}px`); el.style.setProperty("--y", "18px");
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
    const me = scan;  // wait briefly for the cached filler cards so the first pack is complete too
    Promise.race([loadFillers(), new Promise((r) => setTimeout(r, 1500))])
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
