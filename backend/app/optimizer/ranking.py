"""Single-card offer ranking (owner: Jaime). Hard constraints first, then weighted preferences (spec §8).

Seller reliability, listing risk and evidence completeness are reported SEPARATELY. Unknown != fraudulent.
"""
from __future__ import annotations

import statistics

from ..services.normalize import landed_unit_cost


def seller_reliability(rep: dict | None) -> dict:
    if not rep or rep.get("feedback_count") is None:
        return {"level": "unknown", "score": None, "why": "no reputation evidence found"}
    pct, n = rep.get("feedback_pct"), rep["feedback_count"]
    if pct is not None and pct >= 99 and n >= 500:
        lvl = "strong"
    elif pct is not None and pct >= 97 and n >= 50:
        lvl = "good"
    elif n < 10:
        lvl = "thin"
    else:
        lvl = "mixed"
    return {"level": lvl, "score": pct, "why": f"{pct}% positive over {n} ratings" if pct is not None else f"{n} ratings"}


def evidence_completeness(o: dict) -> float:
    fields = ["price_minor", "shipping_minor", "condition", "quantity", "seller_reputation", "observed_at"]
    return round(sum(o.get(f) is not None for f in fields) / len(fields), 2)


FAR_BELOW_MARKET = 0.5  # × catalog market price: below this, flag and rank after normal offers (D-16)
FAR_BELOW_COMPARABLES = 0.6  # × median of the offers found, when there is no market price


def rank_offers(offers: list[dict], constraints: dict, reference_minor: int | None = None) -> dict:
    """`reference_minor`: catalog market price per unit in the job currency (optional). An offer far below it, or
    far below the other offers when it's missing, is flagged and ranked after the normal offers: a price that
    good is more often a wrong item, a proxy or a scam than a bargain. It stays visible with its link."""
    currency = constraints.get("currency", "USD")
    profile = constraints.get("profile", "player")  # player: cost first; collector: evidence/condition weigh more
    max_price = constraints.get("max_price_minor")
    est = constraints.get("shipping_estimate_minor")
    cands, excluded = [], []
    for o in offers:
        landed = landed_unit_cost(o, est if constraints.get("shipping_unknown") == "estimate" else None)
        reason = None
        if (o.get("currency") or "").upper() != currency:
            reason = "currency_mismatch"
        elif o.get("match_confidence", 0) < constraints.get("min_match_confidence", 0.6):
            reason = "identity_unconfirmed"
        elif constraints.get("conditions") and o.get("condition") not in constraints["conditions"]:
            reason = "condition_not_allowed"
        elif o.get("quantity") == 0 or "out_of_stock" in (o.get("caveats") or []):
            reason = "out_of_stock"  # J-38: sold out, like the basket (Bassel's report); unknown stock stays rankable
        elif landed is None:
            reason = "landed_cost_unknown"
        elif max_price is not None and landed > max_price:
            reason = "over_max_price"
        if reason:
            excluded.append({"offer_id": o["offer_id"], "url": o.get("url"), "reason": reason})
        else:
            cands.append({**o, "landed_minor": landed})
    prices = [c["landed_minor"] for c in cands]
    median = statistics.median(prices) if prices else None
    ranked = []
    for c in cands:
        rel = seller_reliability(c.get("seller_reputation"))
        risk = []
        unit = c.get("price_minor") or c["landed_minor"]
        if reference_minor and unit < FAR_BELOW_MARKET * reference_minor:
            risk.append("price_far_below_market")
        if median and c["landed_minor"] < FAR_BELOW_COMPARABLES * median:
            risk.append("price_far_below_comparables")
        if c.get("shipping_minor") is None:
            risk.append("shipping_estimated")
        if rel["level"] in ("unknown", "thin"):
            risk.append("seller_unverified")
        risk.extend(c.get("caveats") or [])
        comp = evidence_completeness(c)
        w_cost = 1.0 if profile == "player" else 0.6
        cost_score = (median / c["landed_minor"]) if median else 1.0
        rel_score = {"strong": 1.0, "good": 0.85, "mixed": 0.5, "thin": 0.4, "unknown": 0.5}[rel["level"]]
        score = w_cost * cost_score + (1 - w_cost + 0.2) * rel_score + 0.2 * comp - 0.1 * len(risk)
        suspicious = "price_far_below_market" in risk or "price_far_below_comparables" in risk
        ranked.append({**c, "seller_reliability": rel, "listing_risk": risk, "evidence_completeness": comp,
                       "score": round(score, 4), "price_suspicious": suspicious})
    # Suspiciously cheap offers go after the normal ones (their low price would otherwise win the cost score).
    ranked.sort(key=lambda r: (r["price_suspicious"], -r["score"], r["landed_minor"]))
    return {"ranked": ranked, "excluded": excluded, "median_landed_minor": median, "comparables": len(cands)}
