"""Deck purchase optimizer (owner: Jaime). OR-Tools CP-SAT, deterministic (spec §8).

minimize  sum_j (price_j + item_ship_j) * x_j  +  sum_s order_ship_s * y_s
s.t.      sum_{j in offers(i)} x_j == demand_i            (strict)   | <= demand_i with shortfall penalty (partial)
          0 <= x_j <= stock_j ;  x_j <= stock_j * y_seller(j)
          sum_s y_s <= max_sellers                         (optional)
          seller subtotal >= min_order_s * y_s             (optional, when known)
          total <= max_total_minor                         (optional budget)
Shipping: offer.shipping_scope "per_item" adds to unit cost; "per_order" is a once-per-seller fixed cost
(max over that seller's offers). Unknown shipping is NEVER zero: offers are excluded, or priced with an
explicit labeled estimate when constraints.shipping_unknown == "estimate".
Single currency per solve (ADR-007): offers in other currencies are reported as ineligible.
"""
from __future__ import annotations

from collections import defaultdict

UNKNOWN_STOCK_ASSUMED = 1


def prepare(demand: dict[str, int], offers: list[dict], constraints: dict) -> dict:
    """Filter offers into eligible / ineligible with reasons; resolve shipping."""
    currency = constraints.get("currency", "USD")
    est = constraints.get("shipping_estimate_minor")
    unknown_policy = constraints.get("shipping_unknown", "exclude")
    excluded = set(constraints.get("excluded_sellers", []))
    allowed_conditions = set(constraints.get("conditions") or [])
    eligible, ineligible = [], []
    for o in offers:
        why = None
        if o["card_id"] not in demand:
            why = "card_not_requested"
        elif o.get("price_minor") is None:
            why = "price_unknown"
        elif (o.get("currency") or "").upper() != currency:
            why = "currency_mismatch"
        elif o.get("seller_key") in excluded:
            why = "seller_excluded"
        elif allowed_conditions and o.get("condition") not in allowed_conditions:
            why = "condition_not_allowed"
        elif o.get("match_confidence", 0) < constraints.get("min_match_confidence", 0.6):
            why = "identity_unconfirmed"
        elif o.get("quantity") == 0:
            why = "out_of_stock"
        ship, ship_estimated = o.get("shipping_minor"), False
        if why is None and ship is None:
            if unknown_policy == "estimate" and est is not None:
                ship, ship_estimated = int(est), True
            else:
                why = "shipping_unknown"
        if why:
            ineligible.append({"offer_id": o["offer_id"], "reason": why})
            continue
        scope = o.get("shipping_scope") or "per_order"
        stock = o.get("quantity")
        eligible.append({
            **o,
            "_ship": int(ship),
            "_ship_estimated": ship_estimated,
            "_scope": "per_item" if scope == "per_item" else "per_order",
            "_stock": int(stock) if stock is not None else UNKNOWN_STOCK_ASSUMED,
            "_stock_assumed": stock is None,
            "_seller": o.get("seller_key") or f"{o['source']}:{o['external_id']}",
        })
    return {"eligible": eligible, "ineligible": ineligible}


def _seller_order_ship(eligible: list[dict]) -> dict[str, int]:
    ship: dict[str, int] = defaultdict(int)
    for o in eligible:
        if o["_scope"] == "per_order":
            ship[o["_seller"]] = max(ship[o["_seller"]], o["_ship"])
        else:
            ship.setdefault(o["_seller"], 0)
    return dict(ship)


def _unit_cost(o: dict) -> int:
    return o["price_minor"] + (o["_ship"] if o["_scope"] == "per_item" else 0)


def solve(demand: dict[str, int], offers: list[dict], constraints: dict | None = None,
          time_limit_s: float = 10.0) -> dict:
    from ortools.sat.python import cp_model

    constraints = constraints or {}
    prep = prepare(demand, offers, constraints)
    eligible = prep["eligible"]
    sellers = sorted({o["_seller"] for o in eligible})
    order_ship = _seller_order_ship(eligible)

    def build(partial: bool):
        m = cp_model.CpModel()
        x = {o["offer_id"]: m.NewIntVar(0, min(o["_stock"], demand[o["card_id"]]), f"x_{i}")
             for i, o in enumerate(eligible)}
        y = {s: m.NewBoolVar(f"y_{k}") for k, s in enumerate(sellers)}
        short = {}
        for card, need in demand.items():
            terms = [x[o["offer_id"]] for o in eligible if o["card_id"] == card]
            if partial:
                short[card] = m.NewIntVar(0, need, f"short_{card}")
                m.Add(sum(terms) + short[card] == need)
            else:
                m.Add(sum(terms) == need)
        for o in eligible:
            m.Add(x[o["offer_id"]] <= o["_stock"] * y[o["_seller"]])
        for s in sellers:  # no fixed cost for a seller we buy nothing from
            m.Add(sum(x[o["offer_id"]] for o in eligible if o["_seller"] == s) >= 1).OnlyEnforceIf(y[s])
        if constraints.get("max_sellers"):
            m.Add(sum(y.values()) <= int(constraints["max_sellers"]))
        for s, minimum in (constraints.get("min_order_minor") or {}).items():
            if s in y:
                m.Add(sum(o["price_minor"] * x[o["offer_id"]] for o in eligible if o["_seller"] == s)
                      >= int(minimum) * y[s])
        cost = (sum(_unit_cost(o) * x[o["offer_id"]] for o in eligible)
                + sum(order_ship[s] * y[s] for s in sellers))
        if constraints.get("max_total_minor") is not None:
            m.Add(cost <= int(constraints["max_total_minor"]))
        if partial:
            big = 10 * (sum(_unit_cost(o) * o["_stock"] for o in eligible) + sum(order_ship.values()) + 1)
            m.Minimize(cost + big * sum(short.values()))
        else:
            m.Minimize(cost)
        return m, x, y, short

    def run(partial: bool):
        m, x, y, short = build(partial)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = time_limit_s
        solver.parameters.num_workers = 1  # deterministic
        status = solver.Solve(m)
        return solver, status, x, y, short

    solver, status, x, y, short = run(partial=False)
    partial = False
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        solver, status, x, y, short = run(partial=True)
        partial = True
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"status": "infeasible", "partial": partial, "basket": [], "total_minor": None,
                "unfulfilled": [{"card_id": c, "missing": q} for c, q in demand.items()],
                "currency": constraints.get("currency", "USD"), "ineligible": prep["ineligible"],
                "solver": {"status": solver.StatusName(status), "gap": 0.0, "wall_time_s": round(solver.WallTime(), 3)}}

    lines = []
    for o in eligible:
        q = solver.Value(x[o["offer_id"]])
        if q:
            lines.append({"offer_id": o["offer_id"], "card_id": o["card_id"], "seller_key": o["_seller"],
                          "url": o.get("url"), "quantity": q, "unit_price_minor": o["price_minor"],
                          "item_shipping_minor": o["_ship"] if o["_scope"] == "per_item" else 0,
                          "shipping_estimated": o["_ship_estimated"], "stock_assumed": o["_stock_assumed"]})
    if not lines and any(demand.values()):  # nothing buyable: never report "optimal, total 0"
        return {"status": "infeasible", "partial": True, "basket": [], "total_minor": None,
                "currency": constraints.get("currency", "USD"),
                "unfulfilled": [{"card_id": c, "missing": q} for c, q in demand.items() if q],
                "ineligible": prep["ineligible"],
                "solver": {"status": solver.StatusName(status), "gap": 0.0, "wall_time_s": round(solver.WallTime(), 3)}}
    used = sorted({ln["seller_key"] for ln in lines})
    groups = []
    for s in used:
        sl = [ln for ln in lines if ln["seller_key"] == s]
        items = sum(ln["quantity"] * (ln["unit_price_minor"] + ln["item_shipping_minor"]) for ln in sl)
        groups.append({"seller_key": s, "lines": sl, "items_minor": items, "order_shipping_minor": order_ship[s],
                       "subtotal_minor": items + order_ship[s]})
    total = sum(g["subtotal_minor"] for g in groups)
    unfulfilled = [{"card_id": c, "missing": solver.Value(v)} for c, v in short.items() if solver.Value(v)]
    best_bound = solver.BestObjectiveBound()
    obj = solver.ObjectiveValue()
    return {
        "status": "optimal" if status == cp_model.OPTIMAL else "feasible",
        "partial": partial,
        "basket": groups,
        "total_minor": total,
        "currency": constraints.get("currency", "USD"),
        "unfulfilled": unfulfilled,
        "ineligible": prep["ineligible"],
        "solver": {"status": solver.StatusName(status),
                   "gap": 0.0 if status == cp_model.OPTIMAL or obj == 0 else round(abs(obj - best_bound) / abs(obj), 4),
                   "wall_time_s": round(solver.WallTime(), 3)},
    }


def baseline_cheapest_per_card(demand: dict[str, int], offers: list[dict], constraints: dict | None = None) -> dict:
    """Reproducible fair baseline on the SAME eligible offers: for each unit, buy the lowest-priced offer
    (ignoring shipping when choosing, like a naive buyer sorting by price), then pay the real shipping."""
    constraints = constraints or {}
    eligible = prepare(demand, offers, constraints)["eligible"]
    order_ship = _seller_order_ship(eligible)
    stock = {o["offer_id"]: o["_stock"] for o in eligible}
    lines, missing = [], []
    for card, need in demand.items():
        cands = sorted((o for o in eligible if o["card_id"] == card), key=lambda o: (o["price_minor"], o["offer_id"]))
        for o in cands:
            if need == 0:
                break
            take = min(need, stock[o["offer_id"]])
            if take:
                lines.append((o, take))
                stock[o["offer_id"]] -= take
                need -= take
        if need:
            missing.append({"card_id": card, "missing": need})
    used = {o["_seller"] for o, _ in lines}
    total = sum(_unit_cost(o) * q for o, q in lines) + sum(order_ship[s] for s in used)
    return {"name": "cheapest_listed_price_per_card", "total_minor": total if not missing else None,
            "sellers": len(used), "unfulfilled": missing}
