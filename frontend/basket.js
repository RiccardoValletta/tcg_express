// C1 CanonicalBasket v1 serializer (R-08, Riccardo): the deck page's cards -> the contract research receives.
// Same mapping as backend/app/api/canonical.py (contracts/README.md → C1): catalog_id → card_id (issuer
// pokemontcg.io), set_id = catalog set id (from the catalog id), collector_number → number; a printed set code
// ("MEW") becomes a manufacturer alias "MEW 006/165". The server validates it against the model.
(function (root) {
  const ISSUER = "pokemontcg.io";

  function setIdOf(c) {
    const id = c.catalog_id, num = c.collector_number;
    return num && id.endsWith("-" + num) ? id.slice(0, -(num.length + 1)) : (c.set_code || null);
  }

  function manufacturerCode(c, setId) {
    const code = c.set_code, num = c.collector_number, total = c.printed_total;
    if (!code || code === setId || !num || !total) return null; // demo cards carry the set id, not a printed code
    const n = /^\d+$/.test(num) ? num.padStart(3, "0") : num;
    return `${code} ${n}/${String(total).padStart(3, "0")}`;
  }

  function toBasketItem(c, quantity) {
    const setId = setIdOf(c), code = manufacturerCode(c, setId);
    return {
      card_id: c.catalog_id, card_id_issuer: ISSUER,
      identifiers: code ? [{ kind: "manufacturer", issuer: "pokemon", value: code, url: null }] : [],
      game: "pokemon", name: c.name, set_id: setId, set_name: c.set_name ?? null,
      number: c.collector_number ?? null, printed_total: c.printed_total ?? null, variant: null,
      language: c.language || "en", rarity: c.rarity ?? null, image_url: c.image_url ?? null, quantity,
    };
  }

  // items: [{card: CardCandidate, quantity}] (the deck page's list). Same card twice = quantities merged.
  function toCanonicalBasket(items, opts = {}) {
    const merged = new Map();
    for (const it of items) {
      const prev = merged.get(it.card.catalog_id);
      merged.set(it.card.catalog_id, { card: it.card, quantity: Math.min(60, (prev ? prev.quantity : 0) + it.quantity) });
    }
    const rand = (opts.randomId || (() => Math.random().toString(16).slice(2, 14)))();
    return {
      contract_version: "1",
      basket_id: opts.basketId || "basket_" + rand,
      created_at: (opts.now || new Date()).toISOString().replace(/\.\d+Z$/, "Z"),
      destination_country: "US", currency: "USD", min_condition: opts.minCondition || null,
      items: [...merged.values()].map((m) => toBasketItem(m.card, m.quantity)),
    };
  }

  root.toCanonicalBasket = toCanonicalBasket;
  if (typeof module !== "undefined") module.exports = { toCanonicalBasket };
})(typeof window !== "undefined" ? window : globalThis);
