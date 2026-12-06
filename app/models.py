"""Shared models for CONTRACT v1 (docs/contract.md). Owner: A.

Every number shown to the shopper is a Fact: value + status chip + source + as_of.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class Status(str, Enum):
    VERIFIED = "VERIFIED"          # confirmed by an Axioms/SimplyCodes tool
    GROUNDED = "GROUNDED"          # sourced from axioms_ground / axioms_consult
    ATHLETE_DATA = "ATHLETE_DATA"  # Strava, own account
    SELF_REPORTED = "SELF_REPORTED"  # typed by the user
    PAGE_DATA = "PAGE_DATA"        # store-page JSON-LD
    HEURISTIC = "HEURISTIC"        # our default constant
    UNVERIFIED = "UNVERIFIED"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class Fact(BaseModel):
    id: str
    label: str
    value: Any
    unit: str | None = None
    status: Status
    source: str  # e.g. "SimplyCodes via verify_promo_code"
    as_of: str = Field(default_factory=utc_now_iso)  # ISO-8601 UTC
    note: str | None = None


# ---- SSE event payloads (contract v1) --------------------------------------

RunMode = Literal["LIVE", "REPLAY", "MOCK"]
ServerName = Literal["truth", "deals", "strava", "page"]
CallState = Literal["started", "ok", "error"]
BudgetState = Literal["ok", "low", "capped"]
VerdictKind = Literal["BUY_NOW", "WAIT", "UNVERIFIED"]
BannerLevel = Literal["info", "warn", "error"]
BannerCode = Literal[
    "rate_capped", "rate_limited", "developer_access_required",
    "merchant_not_found", "strava_unavailable", "price_unavailable",
    # v1.1 additions (info-level, rendered generically by the UI)
    "fit_lab", "replay_public_link", "internal_error",
]


class RunStarted(BaseModel):
    run_id: str
    mode: RunMode
    started_at: str = Field(default_factory=utc_now_iso)


class CallEvent(BaseModel):
    call_id: str
    server: ServerName
    tool: str
    args_redacted: dict[str, Any] = {}
    state: CallState
    latency_ms: int | None = None
    error_code: str | None = None
    ts: str = Field(default_factory=utc_now_iso)
    counts_toward_promo_cap: bool = False


class BudgetEvent(BaseModel):
    promo_used_this_run: int
    promo_budget_this_run: int
    promo_reserved_for_demo: int
    state: BudgetState


class Threshold(BaseModel):
    low: float
    high: float
    status: Status
    consult_text: str | None = None


class NeedEvent(BaseModel):
    source: Literal["strava", "manual"]
    shoe_name: str
    miles: Fact
    miles_per_week: Fact | None = None
    threshold: Threshold
    projected_date: Fact | None = None


class MerchantEvent(BaseModel):
    domain: str
    name: str
    rank: int
    trust: Fact | None = None
    notes: list[str] = []
    dropped: bool = False
    dropped_reason: str | None = None


class DealEvent(BaseModel):
    merchant_domain: str
    rate: Fact | None = None
    proof_capsule: dict[str, Any] | None = None  # as returned, unmodified
    reveal_url: str | None = None
    verified_on: str | None = None
    attribution: Literal["SimplyCodes"] = "SimplyCodes"


class PriceEvent(BaseModel):
    merchant_domain: str
    product_url: str
    price: Fact | None = None
    currency: str | None = None
    availability: str | None = None


class VerdictEvent(BaseModel):
    verdict: VerdictKind
    reasons: list[str]
    would_change: list[str] = []
    net_effective_price: Fact | None = None
    merchant_domain: str | None = None


class UnverifiedItem(BaseModel):
    claim: str
    why: str


class UnverifiedEvent(BaseModel):
    items: list[UnverifiedItem]


class BannerEvent(BaseModel):
    level: BannerLevel
    code: BannerCode
    message: str


class RunFinished(BaseModel):
    run_id: str
    duration_ms: int
