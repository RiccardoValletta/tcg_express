"""Runtime settings. Every value comes from the environment (.env is loaded by python-dotenv).

Owner: Riccardo. New settings: append here and to /.env.example (name only).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # dotenv is optional so pure-logic tests run without it
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
except ImportError:  # pragma: no cover
    pass

USER_AGENT = "CardScout-hackathon/0.1 (+buyer-side research agent)"


def _bool(name: str, default: bool = False) -> bool:
    v = os.getenv(name, "")
    return default if v == "" else v.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    v = os.getenv(name, "")
    return default if v == "" else int(v)


# Credit cost of each billable research action (1 credit is the accounting unit).
# These are hypotheses to validate against measured Keenable/LLM cost — see docs/decisions.md ADR-006.
ACTION_COSTS: dict[str, int] = {
    "resolve_card": 0,
    "discover_sources": 1,
    "search_listings": 1,
    "extract_listing": 1,
    "investigate_seller": 1,
    "find_comparables": 1,
    "optimize_basket": 0,
    "finish_report": 0,
}

# Approved CREEM products -> credits granted. Product IDs come from env (created in the sandbox store).
CREDIT_PACKS: dict[str, dict] = {
    "credits_small": {"env": "CREEM_PRODUCT_CREDITS_SMALL", "credits": 50, "price_minor": 499, "currency": "EUR"},
}


@dataclass(frozen=True)
class Settings:
    use_mocks: bool = field(default_factory=lambda: _bool("USE_MOCKS"))
    public_base_url: str = field(default_factory=lambda: os.getenv("PUBLIC_BASE_URL") or "http://localhost:8000")
    frontend_origins: list[str] = field(
        default_factory=lambda: [o.strip() for o in (os.getenv("FRONTEND_ORIGINS") or "*").split(",") if o.strip()]
    )
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL") or "sqlite:///./cardscout.db")
    supabase_jwt_secret: str = field(default_factory=lambda: os.getenv("SUPABASE_JWT_SECRET", ""))

    anthropic_model: str = field(default_factory=lambda: os.getenv("ANTHROPIC_MODEL") or "claude-opus-5-5")

    keenable_api_key: str = field(default_factory=lambda: os.getenv("KEENABLE_API_KEY", ""))
    # free key from dev.pokemontcg.io: higher rate limits for api.pokemontcg.io (R-12); empty = keyless
    pokemontcg_api_key: str = field(default_factory=lambda: os.getenv("POKEMONTCG_API_KEY", ""))
    keenable_base_url: str = "https://api.keenable.ai"
    keenable_app_title: str = "CardScout"

    creem_api_key: str = field(default_factory=lambda: os.getenv("CREEM_API_KEY", ""))
    creem_webhook_secret: str = field(default_factory=lambda: os.getenv("CREEM_WEBHOOK_SECRET", ""))
    creem_allow_live: bool = field(default_factory=lambda: _bool("CREEM_ALLOW_LIVE"))

    free_daily_searches: int = field(default_factory=lambda: _int("FREE_DAILY_SEARCHES", 30))
    signup_bonus_credits: int = field(default_factory=lambda: _int("SIGNUP_BONUS_CREDITS", 0))
    max_concurrent_jobs: int = 4
    job_timeout_s: int = 180
    http_timeout_s: float = 30.0
    cache_ttl_s: int = 6 * 3600

    @property
    def creem_base_url(self) -> str:
        # Test mode only unless explicitly authorized (spec §9). A live key is refused in creem.py too.
        return "https://api.creem.io" if self.creem_allow_live else "https://test-api.creem.io"

    def creem_product_id(self, pack: str) -> str:
        return os.getenv(CREDIT_PACKS[pack]["env"], "")

    def pack_for_product(self, product_id: str) -> str | None:
        for name in CREDIT_PACKS:
            if product_id and self.creem_product_id(name) == product_id:
                return name
        return None


settings = Settings()
