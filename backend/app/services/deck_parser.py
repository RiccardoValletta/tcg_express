"""Deck list parsing (owner: Riccardo). Accepts:
  2 Card Name
  2 Card Name (SET) 123
  4 Pikachu ex SVI 57          (Pokémon TCG Live export)
  2x Card Name
Section headers ("Pokémon: 12", "Trainer: 30") and blank lines are ignored. Never substitutes cards.
"""
from __future__ import annotations

import re

LINE = re.compile(r"^\s*(?P<qty>\d{1,2})\s*x?\s+(?P<rest>.+?)\s*$", re.I)
PAREN_SET = re.compile(r"^(?P<name>.+?)\s*\((?P<set>[A-Za-z0-9.\-]{2,10})\)\s*(?P<num>[A-Za-z0-9]{1,6})?$")
PTCGL = re.compile(r"^(?P<name>.+?)\s+(?P<set>[A-Z][A-Z0-9]{1,5}(?:-[A-Z0-9]+)?)\s+(?P<num>[A-Za-z]{0,3}\d{1,4}[a-z]?)$")
HEADER = re.compile(r"^\s*(pok[eé]mon|trainer|energy|total cards)\s*[:\-]?\s*\d*\s*$", re.I)

# Pokémon TCG Live set codes -> pokemontcg.io set ids (Scarlet & Violet era). Some sets (e.g. 151) have no
# ptcgoCode in the catalog, so the deck code alone can't find the exact printing without this map.
SET_CODES = {
    "SVI": "sv1", "PAL": "sv2", "OBF": "sv3", "MEW": "sv3pt5", "PAR": "sv4", "PAF": "sv4pt5",
    "TEF": "sv5", "TWM": "sv6", "SFA": "sv6pt5", "SCR": "sv7", "SSP": "sv8", "PRE": "sv8pt5",
}

MAX_COPIES = 60  # a whole deck; per-card legality is not enforced (basic energy may exceed 4)


def parse_deck(text: str) -> dict:
    """-> {items: [{line_no, raw, quantity, name, set, number}], errors: [{line_no, raw, error}]}"""
    items, errors = [], []
    for i, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith(("#", "//")) or HEADER.match(line):
            continue
        m = LINE.match(line)
        if not m:
            errors.append({"line_no": i, "raw": raw, "error": "expected '<qty> <card name> [(SET) number]'"})
            continue
        qty = int(m.group("qty"))
        if not 1 <= qty <= MAX_COPIES:
            errors.append({"line_no": i, "raw": raw, "error": f"quantity must be 1..{MAX_COPIES}"})
            continue
        rest = m.group("rest")
        name, set_code, number = rest, None, None
        if pm := PAREN_SET.match(rest):
            name, set_code, number = pm.group("name"), pm.group("set"), pm.group("num")
        elif tm := PTCGL.match(rest):
            name, set_code, number = tm.group("name"), tm.group("set"), tm.group("num")
        items.append({"line_no": i, "raw": raw, "quantity": qty, "name": name.strip(),
                      "set": set_code, "number": number})
    # merge duplicate identical lines
    merged: dict[tuple, dict] = {}
    for it in items:
        k = (it["name"].lower(), (it["set"] or "").upper(), (it["number"] or "").lower())
        if k in merged:
            merged[k]["quantity"] += it["quantity"]
        else:
            merged[k] = dict(it)
    return {"items": list(merged.values()), "errors": errors}
