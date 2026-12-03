"""Request/response schemas (OpenAPI is generated from these at GET /openapi.json). Owner: Riccardo."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ErrorBody(BaseModel):
    error: str
    message: str
    details: dict | None = None


class ResearchItem(BaseModel):
    catalog_id: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9.\-_]+$")
    quantity: int = Field(1, ge=1, le=60)


class Constraints(BaseModel):
    currency: Literal["USD", "EUR", "GBP"] = "USD"
    profile: Literal["player", "collector"] = "player"
    conditions: list[Literal["NM", "LP", "MP", "HP", "DMG", "graded"]] | None = None
    max_price_minor: int | None = Field(None, ge=0)
    max_total_minor: int | None = Field(None, ge=0)
    max_sellers: int | None = Field(None, ge=1, le=50)
    excluded_sellers: list[str] = []
    shipping_unknown: Literal["exclude", "estimate"] = "exclude"
    shipping_estimate_minor: int | None = Field(None, ge=0)
    destination_country: str | None = Field(None, min_length=2, max_length=2)
    allow_alternative_printings: bool = False  # recorded; substitution is not implemented (never silent)

    @model_validator(mode="after")
    def _estimate_needs_value(self):
        if self.shipping_unknown == "estimate" and self.shipping_estimate_minor is None:
            raise ValueError("shipping_estimate_minor is required when shipping_unknown='estimate'")
        return self


# minimum condition (C1 `min_condition`) -> the accepted conditions (Constraints.conditions)
MIN_CONDITION_TO_ACCEPTED = {"NM": ["NM"], "LP": ["NM", "LP"], "MP": ["NM", "LP", "MP"], "HP": ["NM", "LP", "MP", "HP"],
                             "DMG": ["NM", "LP", "MP", "HP", "DMG"], "graded": ["graded"]}


class ResearchRequest(BaseModel):
    """Either the old `items` list or a C1 `basket` (R-08; contracts/README.md → C1), not both."""
    mode: Literal["card", "deck"] = "deck"
    items: list[ResearchItem] | None = Field(None, min_length=1, max_length=60)
    basket: dict | None = None  # C1 CanonicalBasket v1, validated against app.contracts.CanonicalBasket
    constraints: Constraints = Constraints()
    max_credits: int | None = Field(None, ge=1, le=500)  # default with a basket: 6 per distinct card
    idempotency_key: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def _shape(self):
        from .. import contracts as C
        if (self.items is None) == (self.basket is None):
            raise ValueError("send either 'items' or 'basket'")
        if self.basket is not None:
            b = C.CanonicalBasket.model_validate(self.basket)
            self.basket = b.model_dump()
            self.items = [ResearchItem(catalog_id=i.card_id, quantity=i.quantity) for i in b.items]
            cons = self.constraints.model_dump()
            cons["currency"] = b.currency
            cons["destination_country"] = cons.get("destination_country") or b.destination_country
            if b.min_condition and not cons.get("conditions"):
                cons["conditions"] = MIN_CONDITION_TO_ACCEPTED[b.min_condition]
            self.constraints = Constraints.model_validate(cons)
        if self.max_credits is None:
            if self.basket is None:
                raise ValueError("max_credits is required")
            self.max_credits = min(500, 6 * len(self.items))
        if self.mode == "card" and len(self.items) != 1:
            raise ValueError("mode 'card' takes exactly one item")
        return self


class ResearchCreated(BaseModel):
    job_id: str
    status: str
    credits_reserved: int
    basket_id: str | None = None  # echoed when the request sent a C1 basket (R-08)
    locked: bool = False  # pay-per-optimization: deck report is a locked preview until the fee is paid (Jaime)


class DeckParseRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class CheckoutRequest(BaseModel):
    pack: str = "credits_small"
    job_id: str | None = Field(None, max_length=64)  # set -> pay-per-optimization checkout for that job (Jaime)
    ui: Literal["app", "flow"] | None = None  # which page CREEM's success redirect returns to
