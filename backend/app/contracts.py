"""Cross-module data contracts v1 (PROPOSED, see contracts/README.md and TASKS.md gates G1–G3).

Source of truth for the three hand-offs between independently developed modules:

  Riccardo (catalog/search/basket)  --CanonicalBasket-->  Bassel (Keenable research)
  Bassel (research)                 --AugmentedBasket-->  frontend free summary + Jaime (checkout)
  Jaime  (checkout quote / order)   --CheckoutQuote / OrderConfirmation-->  frontend confirmation page

Rules (all models): money = integer minor units + ISO 4217 currency (decimal-safe, repo convention);
unknown = null, never 0 (especially shipping, tax, stock); every observed price keeps its URL + timestamp;
`card_id` and `quantity` are preserved end to end; extra keys are rejected (typos fail loudly).
JSON Schema copies for non-Python consumers: `python -m app.contracts` writes ../contracts/schemas/.
Changing a field = contract change: bump `contract_version`, update fixtures + contracts/README.md changelog.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONTRACT_VERSION = "1"
Currency = Literal["USD", "EUR", "GBP"]
Condition = Literal["NM", "LP", "MP", "HP", "DMG", "graded"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- Riccardo -> Bassel
IdKind = Literal["catalog", "manufacturer", "seller", "marketplace", "barcode"]


class CardIdentifier(_Model):
    """An external id for the same printing, from whoever issued it (catalog, manufacturer, seller, marketplace)."""
    kind: IdKind = Field(description="catalog = card database; manufacturer = code printed on the card (set code + "
                                     "number); seller/marketplace = a vendor's product id or SKU; barcode = GTIN/UPC")
    issuer: str = Field(min_length=2, max_length=64,
                        description="who issued it, e.g. 'pokemontcg.io', 'tcgdex', 'pokemon', 'tcgplayer', 'shopa.example'")
    value: str = Field(min_length=1, max_length=128)
    url: str | None = Field(None, pattern=r"^https?://", description="page where the issuer shows this id, if any")


class CanonicalCard(_Model):
    """One exact printing, identified by a name plus a unique id.

    `card_id` is CardScout's key: opaque, stable, unique across CardScout. Consumers never parse it. Who minted it is
    `card_id_issuer` (today 'pokemontcg.io', via the local demo catalog; later Riccardo's search engine). Every other
    known id for the same printing (manufacturer code, other catalogs, seller/marketplace product ids) goes in
    `identifiers`, so a listing that carries one of them can be matched exactly. A new catalog keeps the old ids as
    aliases so fixtures and replays still resolve.
    """
    card_id: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9.\-_:]+$")
    card_id_issuer: str = Field(min_length=2, max_length=64, description="who minted card_id, e.g. 'pokemontcg.io'")
    identifiers: list[CardIdentifier] = Field([], max_length=20, description="aliases of this printing at other issuers")
    game: Literal["pokemon"] = "pokemon"
    name: str = Field(min_length=1, max_length=120, description="display name as printed, e.g. 'Charizard ex'")
    set_id: str | None = Field(None, description="catalog set id, e.g. 'sv3pt5'")
    set_name: str | None = None
    number: str | None = Field(None, description="collector number only, e.g. '6' (not '6/165')")
    printed_total: int | None = Field(None, description="set size printed on the card, e.g. 165")
    variant: str | None = Field(None, description="printing, e.g. 'holofoil', 'reverseHolofoil'; null = standard/unspecified")
    language: str = Field("en", description="ISO 639-1")
    rarity: str | None = None
    image_url: str | None = Field(None, description="from the catalog (authorized source), never scraped")

    @model_validator(mode="after")
    def _aliases(self):
        seen = set()
        for i in self.identifiers:
            key = (i.kind, i.issuer, i.value)
            if key in seen:
                raise ValueError(f"duplicate identifier {key}")
            if (i.issuer, i.value) == (self.card_id_issuer, self.card_id):
                raise ValueError("identifiers holds aliases only, not card_id itself")
            seen.add(key)
        return self


class BasketItem(CanonicalCard):
    quantity: int = Field(ge=1, le=60)


class CanonicalBasket(_Model):
    contract_version: Literal["1"] = CONTRACT_VERSION
    basket_id: str = Field(min_length=4, max_length=64)
    created_at: str = Field(description="ISO 8601 UTC")
    destination_country: str = Field("US", min_length=2, max_length=2)
    currency: Currency = "USD"
    min_condition: Condition | None = Field(None, description="basket-wide minimum condition; null = any")
    items: list[BasketItem] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def _unique_cards(self):
        ids = [i.card_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate card_id in basket: merge quantities instead")
        owner: dict[tuple[str, str], str] = {}
        for it in self.items:
            for key in [(it.card_id_issuer, it.card_id)] + [(i.issuer, i.value) for i in it.identifiers]:
                if owner.setdefault(key, it.card_id) != it.card_id:
                    raise ValueError(f"identifier {key} points at two different cards")
        return self


# ---------------------------------------------------------------- Bassel -> frontend + Jaime
class Listing(_Model):
    """One observed vendor listing (asking price, not a sale)."""
    listing_id: str
    card_id: str
    vendor_id: str = Field(description="stable seller key, e.g. 'shopa.example:ShopA', 'ebay:seller_name' "
                                       "or 'ebay:item:<id>' when eBay shows no seller name")
    vendor_name: str | None = None
    source: str = Field(description="'ebay' or the shop host, e.g. 'shopa.example'")
    listing_url: str = Field(pattern=r"^https?://")
    vendor_product_id: str | None = Field(None, description="the seller's own id for this product (SKU, eBay item "
                                                            "number, Shopify variant); null if the page shows none")
    match_confidence: float = Field(ge=0, le=1, description="how sure we are this listing is card_id (1 = exact id match)")
    match_reasons: list[str] = Field([], description="e.g. 'identifier:tcgplayer:517045', 'collector_number', 'printed_total'")
    unit_price_minor: int = Field(ge=0)
    currency: Currency
    condition: Condition | None = None
    quantity_available: int | None = Field(None, ge=0, description="null = unknown stock")
    shipping_minor: int | None = Field(None, ge=0, description="null = unknown (never assume free)")
    shipping_scope: Literal["per_item", "per_order", "unknown"] = "unknown"
    availability: Literal["in_stock", "out_of_stock", "unverified"] = "unverified"
    observed_at: str = Field(description="when this price was observed (ISO 8601 UTC)")
    page_acquired_at: str | None = Field(None, description="age of the indexed copy Keenable returned, if known")
    mocked: bool = Field(False, description="true = fixture/replay data, never present as live")

    @model_validator(mode="after")
    def _scope(self):
        if self.shipping_minor is None and self.shipping_scope != "unknown":
            raise ValueError("shipping_scope must be 'unknown' when shipping_minor is null")
        return self


class Research(_Model):
    status: Literal["complete", "partial", "no_offers", "failed"]
    price_basis: Literal["asking"] = "asking"  # never 'sold' without real completed-sale data
    average_asking_price_minor: int | None = Field(None, ge=0, description="arithmetic mean over comparable listings")
    comparable_listing_count: int = Field(ge=0, description="sample size of the average")
    excluded_listing_count: int = Field(0, ge=0)
    conditions_included: list[Condition] = []
    currency: Currency
    researched_at: str
    notes: list[str] = Field([], description="human-readable caveats, e.g. 'eBay data from an indexed copy'")

    @model_validator(mode="after")
    def _avg(self):
        if (self.average_asking_price_minor is None) != (self.comparable_listing_count == 0):
            raise ValueError("average_asking_price_minor is null exactly when comparable_listing_count == 0")
        return self


class AugmentedItem(BasketItem):
    research: Research
    best_listing: Listing | None = Field(None, description="lowest qualifying unit price; null when none qualifies")
    best_listing_covers_quantity: bool | None = Field(None, description="false = best listing has less stock than requested")
    listings: list[Listing] | None = Field(None, description="all comparable listings (optional; detail pages / Pro)")
    research_page_url: str | None = Field(None, description="per-card research page for this job (C2b "
                                                            "CardResearchPage): /v1/research/{job_id}/cards/{card_id}")

    @model_validator(mode="after")
    def _consistent(self):
        b = self.best_listing
        if b is not None:
            if b.card_id != self.card_id:
                raise ValueError("best_listing.card_id must equal item.card_id")
            if b.currency != self.research.currency:
                raise ValueError("best_listing currency must equal research currency (no silent FX)")
        if self.research.status in ("no_offers", "failed") and b is not None:
            raise ValueError("no best_listing when research status is no_offers/failed")
        for li in self.listings or []:
            if li.card_id != self.card_id:
                raise ValueError("listings must all belong to this card")
        return self


class AugmentedBasket(_Model):
    contract_version: Literal["1"] = CONTRACT_VERSION
    basket_id: str
    research_job_id: str | None = None
    currency: Currency
    researched_at: str
    data_label: Literal["live", "mixed", "fixture"] = Field(description="fixture/mixed must be shown as such in the UI")
    items: list[AugmentedItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _currency(self):
        for it in self.items:
            if it.research.currency != self.currency:
                raise ValueError("single currency per basket (ADR-007)")
        return self


# ---------------------------------------------------------------- Bassel -> per-card research page (C2b)
ExclusionReason = Literal["no_price", "identity_unconfirmed", "unsupported_currency", "other_currency", "sold_out",
                          "condition_not_allowed", "price_outlier", "duplicate"]


class ListingEvidence(_Model):
    """Where one value of one listing came from (provenance for every number on the page)."""
    listing_id: str
    field: str = Field(description="e.g. 'price', 'shipping', 'condition', 'seller_name', 'collector_number'")
    value: str | None = None
    url: str = Field(pattern=r"^https?://", description="the page the value was read from")
    source_type: Literal["keenable_fetch", "fixture", "catalog"]
    retrieved_at: str = Field(description="ISO 8601 UTC")
    confidence: float = Field(ge=0, le=1)


class ExclusionCount(_Model):
    reason: ExclusionReason
    count: int = Field(ge=1)


class ResearchExplanation(_Model):
    average: str = Field(description="plain words: which listings the average used and why others were left out")
    best_listing: str = Field(description="plain words: why this listing is the best offer (or why there is none)")


class CardResearchPage(_Model):
    """C2b: everything behind one card's numbers in one research job. Free, like C2 (D-10/D-14).
    Served at `GET /v1/research/{research_job_id}/cards/{card_id}`; `AugmentedItem.research_page_url` points here."""
    contract_version: Literal["1"] = CONTRACT_VERSION
    research_job_id: str
    card: BasketItem
    currency: Currency
    researched_at: str
    data_label: Literal["live", "mixed", "fixture"]
    research: Research
    best_listing: Listing | None = None
    best_listing_covers_quantity: bool | None = None
    listings: list[Listing] = Field([], description="every listing found for this card, comparable or not")
    exclusions: list[ExclusionCount] = Field([], description="why offers were left out of the numbers, by reason")
    evidence: list[ListingEvidence] = Field([], description="provenance per listing field")
    explanation: ResearchExplanation

    @model_validator(mode="after")
    def _consistent(self):
        cid = self.card.card_id
        if any(li.card_id != cid for li in self.listings):
            raise ValueError("listings must all belong to this card")
        ids = {li.listing_id for li in self.listings}
        if self.best_listing is not None:
            if self.best_listing.listing_id not in ids:
                raise ValueError("best_listing must be one of listings")
            if self.best_listing.currency != self.research.currency:
                raise ValueError("best_listing currency must equal research currency")
        if self.research.status in ("no_offers", "failed") and self.best_listing is not None:
            raise ValueError("no best_listing when research status is no_offers/failed")
        if any(e.listing_id not in ids for e in self.evidence):
            raise ValueError("evidence must point at a listing on this page")
        if self.research.currency != self.currency:
            raise ValueError("single currency per page")
        if sum(e.count for e in self.exclusions if e.reason != "duplicate") != self.research.excluded_listing_count:
            raise ValueError("exclusions (except duplicates) must add up to research.excluded_listing_count")
        return self


# ---------------------------------------------------------------- Jaime: checkout quote + order confirmation
class QuoteRequestLine(_Model):
    card_id: str
    quantity: int = Field(ge=1, le=60)
    listing_id: str = Field(description="which researched listing to buy; prices are looked up server-side")


class QuoteRequest(_Model):
    """Frontend -> Jaime. Contains NO prices: the server re-reads them from the research job (untrusted client)."""
    contract_version: Literal["1"] = CONTRACT_VERSION
    basket_id: str
    research_job_id: str
    lines: list[QuoteRequestLine] = Field(min_length=1)


class OrderLine(_Model):
    card_id: str
    name: str | None = None
    quantity: int = Field(ge=1)
    listing_id: str
    listing_url: str = Field(pattern=r"^https?://")
    unit_price_minor: int = Field(ge=0)
    line_total_minor: int = Field(ge=0)
    price_status: Literal["as_researched", "revalidated", "changed", "unverified"] = "unverified"
    observed_at: str

    @model_validator(mode="after")
    def _total(self):
        if self.line_total_minor != self.unit_price_minor * self.quantity:
            raise ValueError("line_total_minor must equal unit_price_minor * quantity")
        return self


FulfillmentStatus = Literal["not_submitted", "vendor_order_pending", "vendor_order_confirmed", "partially_failed",
                            "failed", "refunded"]


class VendorGroup(_Model):
    vendor_id: str
    vendor_name: str | None = None
    items: list[OrderLine] = Field(min_length=1)
    items_subtotal_minor: int = Field(ge=0)
    shipping_minor: int | None = Field(None, ge=0, description="null = unknown; shown as unresolved, never as 0")
    shipping_status: Literal["known", "unknown"] = "unknown"
    checkout_url: str | None = Field(None, description="where the user can buy this vendor's items themselves")
    vendor_order_id: str | None = Field(None, description="REAL vendor reference only; never invented")
    vendor_order_url: str | None = None
    fulfillment_status: FulfillmentStatus = "not_submitted"

    @model_validator(mode="after")
    def _check(self):
        if self.items_subtotal_minor != sum(i.line_total_minor for i in self.items):
            raise ValueError("items_subtotal_minor must equal the sum of line totals")
        if (self.shipping_minor is None) != (self.shipping_status == "unknown"):
            raise ValueError("shipping_status 'unknown' exactly when shipping_minor is null")
        if self.fulfillment_status == "vendor_order_confirmed" and not self.vendor_order_id:
            raise ValueError("vendor_order_confirmed requires a real vendor_order_id")
        return self


class _Totals(_Model):
    contract_version: Literal["1"] = CONTRACT_VERSION
    currency: Currency
    vendor_groups: list[VendorGroup] = Field(min_length=1)
    subtotal_minor: int = Field(ge=0, description="sum of all items")
    shipping_total_minor: int | None = Field(None, description="null if ANY vendor's shipping is unknown")
    fees_minor: int = Field(0, ge=0, description="our service fee, if any")
    tax_minor: int | None = Field(None, description="null = unknown (US sales tax is computed by each vendor)")
    known_total_minor: int = Field(ge=0, description="subtotal + known shipping + fees: a lower bound, not the payable total")
    total_minor: int | None = Field(None, description="only when every charge is known; else null")
    unresolved_charges: list[str] = Field([], description="e.g. 'shipping:shopa.example:ShopA', 'sales_tax'")

    @model_validator(mode="after")
    def _totals(self):
        if self.subtotal_minor != sum(g.items_subtotal_minor for g in self.vendor_groups):
            raise ValueError("subtotal_minor must equal the sum of vendor subtotals")
        ships = [g.shipping_minor for g in self.vendor_groups]
        all_known = all(s is not None for s in ships)
        if all_known != (self.shipping_total_minor is not None):
            raise ValueError("shipping_total_minor is null exactly when some vendor shipping is unknown")
        if all_known and self.shipping_total_minor != sum(ships):
            raise ValueError("shipping_total_minor must equal the sum of vendor shipping")
        known = self.subtotal_minor + sum(s for s in ships if s is not None) + self.fees_minor
        if self.known_total_minor != known:
            raise ValueError("known_total_minor must equal subtotal + known shipping + fees")
        final = all_known and self.tax_minor is not None
        if final and self.total_minor != known + self.tax_minor:
            raise ValueError("total_minor must equal known_total_minor + tax_minor")
        if not final and self.total_minor is not None:
            raise ValueError("no final total while shipping or tax is unknown: use known_total_minor + unresolved_charges")
        if not final and not self.unresolved_charges:
            raise ValueError("list the unresolved charges when the total is not final")
        return self


class CheckoutQuote(_Totals):
    """Jaime -> frontend checkout page. Server-computed from the research job, never from client prices."""
    quote_id: str
    basket_id: str
    research_job_id: str
    created_at: str
    expires_at: str | None = None
    changes: list[str] = Field([], description="price/stock changes since research; the UI must ask for acknowledgement")


class OrderConfirmation(_Totals):
    """Jaime -> confirmation page. Payment state and fulfillment state are separate: payment never implies purchase."""
    order_id: str
    quote_id: str | None = None
    basket_id: str
    mode: Literal["simulation", "creem_test"] = Field(description="'simulation' = no money moved, no vendor orders")
    payment_status: Literal["not_charged", "payment_pending", "paid", "failed", "refunded"]
    fulfillment_status: FulfillmentStatus
    payment_ref: str | None = Field(None, description="CREEM order/checkout id when mode == creem_test")
    created_at: str

    @model_validator(mode="after")
    def _honest(self):
        if self.mode == "simulation" and self.payment_status not in ("not_charged",):
            raise ValueError("simulation mode never charges: payment_status must be 'not_charged'")
        if self.payment_status == "paid" and not self.payment_ref:
            raise ValueError("paid requires a verified payment_ref (webhook)")
        if self.fulfillment_status == "vendor_order_confirmed" and not all(
                g.fulfillment_status == "vendor_order_confirmed" for g in self.vendor_groups):
            raise ValueError("order-level vendor_order_confirmed requires every vendor group confirmed")
        return self


SCHEMAS: dict[str, type[BaseModel]] = {
    "canonical_basket.v1": CanonicalBasket,
    "augmented_basket.v1": AugmentedBasket,
    "card_research_page.v1": CardResearchPage,
    "quote_request.v1": QuoteRequest,
    "checkout_quote.v1": CheckoutQuote,
    "order_confirmation.v1": OrderConfirmation,
}
SCHEMA_DIR = Path(__file__).resolve().parents[2] / "contracts" / "schemas"


def schema_json(name: str) -> str:
    return json.dumps(SCHEMAS[name].model_json_schema(), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":  # python -m app.contracts  (from backend/)
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    for n in SCHEMAS:
        (SCHEMA_DIR / f"{n}.schema.json").write_text(schema_json(n))
        print("wrote", SCHEMA_DIR / f"{n}.schema.json")
