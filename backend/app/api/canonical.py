"""C1 producer (Riccardo): today's catalog `CardCandidate` -> contract `BasketItem` / `CanonicalBasket`.

Mapping (contracts/README.md → C1): catalog_id→card_id (issuer pokemontcg.io), collector_number→number, rest 1:1.
`set_id` is always the **catalog** set id. pokemontcg.io puts the printed set code (e.g. "MEW") in `set_code` when it
has one, and the catalog set id ("sv3pt5") otherwise, so we take the set id from the catalog id (pokemontcg.io ids
are `<set.id>-<number>`; we minted them, so reading them here is the issuer's own business, not a consumer parsing
card_id). The printed code becomes a `manufacturer` alias ("MEW 006/165"), the way it appears on the card.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app import contracts as C
from app.services.deck_parser import SET_CODES

ISSUER = "pokemontcg.io"
PRINTED_CODE = {v: k for k, v in SET_CODES.items()}  # sv3pt5 -> MEW


def _set_id(cand: dict) -> str | None:
    cid, num = cand["catalog_id"], cand.get("collector_number")
    if num and cid.endswith(f"-{num}"):
        return cid[: -len(num) - 1]
    return cand.get("set_code")


def _manufacturer_code(cand: dict, set_id: str | None) -> str | None:
    code = cand.get("set_code")
    printed = code if code and code != set_id else PRINTED_CODE.get(set_id or "")
    num, total = cand.get("collector_number"), cand.get("printed_total")
    if not (printed and num and total):
        return None
    return f"{printed} {num.zfill(3) if num.isdigit() else num}/{total:03d}"


def basket_item_from_candidate(cand: dict, quantity: int) -> dict:
    """One CardCandidate (catalog/demo catalog) + quantity -> a validated C1 BasketItem dict."""
    set_id = _set_id(cand)
    code = _manufacturer_code(cand, set_id)
    item = {
        "card_id": cand["catalog_id"], "card_id_issuer": ISSUER,
        "identifiers": [{"kind": "manufacturer", "issuer": "pokemon", "value": code, "url": None}] if code else [],
        "game": "pokemon", "name": cand["name"], "set_id": set_id, "set_name": cand.get("set_name"),
        "number": cand.get("collector_number"), "printed_total": cand.get("printed_total"), "variant": None,
        "language": cand.get("language") or "en", "rarity": cand.get("rarity"), "image_url": cand.get("image_url"),
        "quantity": quantity,
    }
    return C.BasketItem.model_validate(item).model_dump()


def canonical_basket(lines: list[tuple[dict, int]], basket_id: str | None = None,
                     min_condition: str | None = None) -> dict:
    """[(CardCandidate, quantity)] -> a validated C1 CanonicalBasket dict. Same card twice = quantities merged."""
    merged: dict[str, tuple[dict, int]] = {}
    for cand, qty in lines:
        prev = merged.get(cand["catalog_id"])
        merged[cand["catalog_id"]] = (cand, qty + (prev[1] if prev else 0))
    basket = {
        "contract_version": C.CONTRACT_VERSION,
        "basket_id": basket_id or f"basket_{uuid.uuid4().hex[:12]}",
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "destination_country": "US", "currency": "USD", "min_condition": min_condition,
        "items": [basket_item_from_candidate(c, q) for c, q in merged.values()],
    }
    return C.CanonicalBasket.model_validate(basket).model_dump()
