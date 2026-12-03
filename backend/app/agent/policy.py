"""Deterministic research policy (owner: Bassel). Decides the next allowed action from state + budget.

The LLM never authorizes actions (spec §6). v0 uses transparent heuristics with reason codes:
  initial_discovery, independent_source, insufficient_comparables, missing_shipping,
  anomalous_price, unverified_seller, insufficient_reference.
Stop reasons: budget_exhausted, action_limit, deadline, cancelled, diminishing_returns.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

from ..config import ACTION_COSTS

MAX_EXTRACT_PER_CARD = 8
TARGET_OFFERS_SINGLE = 5
TARGET_OFFERS_DECK = 3


@dataclass
class CardState:
    card: dict
    quantity: int = 1
    searches_done: set[str] = field(default_factory=set)
    candidates: list[dict] = field(default_factory=list)  # from search, not yet extracted
    extracted_urls: set[str] = field(default_factory=set)
    offers: list[dict] = field(default_factory=list)
    investigated: set[str] = field(default_factory=set)
    comparables: list[dict] = field(default_factory=list)
    comparables_done: bool = False
    # job constraints the ranking applies; offers failing them don't count toward the target
    currency: str = "USD"
    estimate_shipping: bool = False


@dataclass
class Action:
    name: str
    card_id: str | None
    args: dict
    reason_code: str

    @property
    def cost(self) -> int:
        return ACTION_COSTS[self.name]


@dataclass
class Stop:
    reason: str


_PRICE = re.compile(r"(?:US\s*)?[$€£]\s?(\d[\d,]*\.?\d{0,2})")


def snippet_price(c: dict) -> float | None:
    m = _PRICE.search(c.get("snippet") or "")
    try:
        return float(m.group(1).replace(",", "")) if m else None
    except ValueError:
        return None


def _usable(o: dict) -> bool:
    return o.get("price_minor") is not None and o.get("match_confidence", 0) >= 0.6


def rankable(o: dict, st: CardState) -> bool:
    """Would the ranking/basket accept this offer? Mirrors optimizer.ranking hard constraints."""
    return (_usable(o) and (o.get("currency") or "").upper() == st.currency.upper() and o.get("quantity") != 0
            and (o.get("shipping_minor") is not None or st.estimate_shipping))


# Title/snippet words that usually mean "not the plain English single the user asked for".
_OFF_TARGET = ("proxy", "custom", "replica", "fan art", "orica", "metal card", "lot of", "bundle", "japanese",
               "korean", "chinese", "jpn", "sv2a", "psa ", "cgc ", "bgs ", "graded", "slab")
MAX_EXTRACT_PER_HOST = 2


def _reference_minor(st: CardState) -> int | None:
    for r in st.card.get("reference_prices") or []:
        if (r.get("currency") or "").upper() == st.currency.upper() and r.get("market_minor"):
            return r["market_minor"]
    return None


def _candidate_key(c: dict, st: CardState, per_variant: dict[str, int], per_host: dict[str, int],
                   ref: int | None) -> tuple:
    """Lower sorts first. Balance source families, spread hosts, then prefer plausible same-currency prices."""
    text = f"{c.get('title') or ''} {c.get('snippet') or ''}".lower()
    p = snippet_price(c)
    off_target = any(w in text for w in _OFF_TARGET)
    implausible = p is not None and ref is not None and not (0.3 * ref <= p * 100 <= 3 * ref)
    foreign_price = st.currency.upper() == "USD" and bool(re.search(r"[€£]", c.get("snippet") or ""))
    return (per_variant.get(c.get("query_variant"), 0), per_host.get(c.get("source"), 0),
            off_target or implausible, foreign_price, p is None, p or 0)


def _next_candidate(st: CardState) -> dict | None:
    by_url = {c["url"]: c for c in st.candidates}
    per_variant: dict[str, int] = {}
    per_host: dict[str, int] = {}
    for u in st.extracted_urls:
        c = by_url.get(u, {})
        per_variant[c.get("query_variant")] = per_variant.get(c.get("query_variant"), 0) + 1
        per_host[c.get("source")] = per_host.get(c.get("source"), 0) + 1
    pending = [c for c in st.candidates if c["url"] not in st.extracted_urls
               and (c.get("source") == "ebay" or per_host.get(c.get("source"), 0) < MAX_EXTRACT_PER_HOST)]
    if not pending:
        return None
    ref = _reference_minor(st)
    return min(pending, key=lambda c: _candidate_key(c, st, per_variant, per_host, ref))


def next_action(cards: dict[str, CardState], mode: str) -> Action | Stop:
    target = TARGET_OFFERS_SINGLE if mode == "card" else TARGET_OFFERS_DECK
    # 1. discovery on two independent source families, per card
    for cid, st in cards.items():
        if "ebay" not in st.searches_done:
            return Action("search_listings", cid, {"variant": "ebay"}, "initial_discovery")
    for cid, st in cards.items():
        if "shops" not in st.searches_done:
            return Action("search_listings", cid, {"variant": "shops"}, "independent_source")
    # 2. extraction until each card has enough offers the ranking will actually accept
    for cid, st in cards.items():
        usable = [o for o in st.offers if rankable(o, st)]
        if len(usable) >= target or len(st.extracted_urls) >= MAX_EXTRACT_PER_CARD:
            continue
        cand = _next_candidate(st)
        if cand:
            reason = "insufficient_comparables" if usable else "initial_discovery"
            return Action("extract_listing", cid, {"candidate": cand}, reason)
    # 3. reference prices when the catalog had none
    for cid, st in cards.items():
        if not st.card.get("reference_prices") and not st.comparables_done:
            return Action("find_comparables", cid, {}, "insufficient_reference")
    # 4. investigate anomalies: suspiciously cheap is a reason to look closer, not a fraud verdict
    for cid, st in cards.items():
        usable = [o for o in st.offers if rankable(o, st)]
        if len(usable) >= 3:
            med = statistics.median(o["price_minor"] for o in usable)
            for o in sorted(usable, key=lambda o: o["price_minor"]):
                if o["price_minor"] < 0.6 * med and o["offer_id"] not in st.investigated:
                    return Action("investigate_seller", cid, {"offer_id": o["offer_id"]}, "anomalous_price")
    # 5. single-card: verify the seller of the current cheapest offer if reputation is unknown
    if mode == "card":
        for cid, st in cards.items():
            usable = sorted((o for o in st.offers if rankable(o, st)), key=lambda o: o["price_minor"])
            for o in usable[:2]:
                if not o.get("seller_reputation") and o["offer_id"] not in st.investigated:
                    return Action("investigate_seller", cid, {"offer_id": o["offer_id"]}, "unverified_seller")
    return Stop("diminishing_returns")
