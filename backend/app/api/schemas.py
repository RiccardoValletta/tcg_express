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


class ResearchRequest(BaseModel):
    mode: Literal["card", "deck"]
    items: list[ResearchItem] = Field(min_length=1, max_length=60)
    constraints: Constraints = Constraints()
    max_credits: int = Field(ge=1, le=500)
    idempotency_key: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def _card_mode_single(self):
        if self.mode == "card" and len(self.items) != 1:
            raise ValueError("mode 'card' takes exactly one item")
        return self


class ResearchCreated(BaseModel):
    job_id: str
    status: str
    credits_reserved: int
    locked: bool = False  # pay-per-optimization: deck report is a locked preview until the fee is paid (Jaime)


class DeckParseRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class CheckoutRequest(BaseModel):
    pack: str = "credits_small"
    job_id: str | None = Field(None, max_length=64)  # set -> pay-per-optimization checkout for that job (Jaime)
    ui: Literal["app", "flow"] | None = None  # which page CREEM's success redirect returns to
    card_ids: list[str] | None = Field(None, max_length=60)  # PAY_PER_CARD: cards whose sources to unlock (None = all locked)
