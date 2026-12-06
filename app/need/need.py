"""Need profile: how many miles are on the runner's shoe, and how fast they add up. Owner: B.

Contract v1 (docs/contract.md):
- async get_need(source, shoe=None, miles=None) -> NeedProfile
- projected_date(miles, miles_per_week, threshold_miles, today) -> date | None  (pure)

Never raises and never invents a number: on any failure ok=False with an honest error.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models import utc_now_iso


class NeedProfile(BaseModel):
    source: Literal["strava", "manual"]
    shoe_name: str = ""
    brand: str | None = None
    model: str | None = None
    miles: float = 0.0            # only meaningful when ok=True
    miles_per_week_4w: float | None = None
    as_of: str = Field(default_factory=utc_now_iso)
    ok: bool = False
    error: str | None = None


def _fail(source: str, error: str, shoe: Any = None) -> NeedProfile:
    return NeedProfile(source=source, shoe_name=str(shoe or ""), ok=False, error=error)  # type: ignore[arg-type]


def _manual(shoe: Any, miles: Any) -> NeedProfile:
    """SELF_REPORTED: exactly what the user typed, nothing derived."""
    name = str(shoe).strip() if shoe is not None else ""
    if not name:
        return _fail("manual", "manual entry needs a shoe name")
    if miles is None or isinstance(miles, bool) or (isinstance(miles, str) and not miles.strip()):
        return _fail("manual", "manual entry needs miles", name)
    try:
        m = float(miles)
    except (TypeError, ValueError):
        return _fail("manual", "miles must be a number", name)
    if not math.isfinite(m) or m < 0:
        return _fail("manual", "miles must be a non-negative number", name)
    return NeedProfile(source="manual", shoe_name=name, miles=m, miles_per_week_4w=None, ok=True)


async def get_need(source: str, shoe: str | None = None, miles: float | None = None,
                   *, client: Any = None) -> NeedProfile:
    """source="strava": the athlete's own gear + last 4 weeks of runs (ATHLETE_DATA).
    source="manual": shoe + miles as typed (SELF_REPORTED). `client` is for tests."""
    if source == "manual":
        return _manual(shoe, miles)
    if source != "strava":
        return _fail("manual", f"unknown need source '{source}'", shoe)
    try:
        from app.need import strava
        c = client or strava.StravaClient()
        d = await c.fetch_need(shoe)
        return NeedProfile(source="strava", shoe_name=d["shoe_name"], brand=d.get("brand"),
                           model=d.get("model"), miles=float(d["miles"]),
                           miles_per_week_4w=d.get("miles_per_week_4w"), ok=True)
    except Exception as e:  # never raise into the planner
        code = getattr(e, "code", None)
        detail = str(e) if code else type(e).__name__  # typed errors carry safe messages only
        if code == "rate_limited" and getattr(e, "retry_after_s", None) is not None:
            detail += f"; retry after {int(e.retry_after_s)}s"  # type: ignore[attr-defined]
        return _fail("strava", f"strava_unavailable: {detail}", shoe)


def projected_date(miles: float, miles_per_week: float | None, threshold_miles: float,
                   today: date) -> date | None:
    """Date the shoe reaches threshold_miles at the given weekly pace (linear).

    None when there is no usable pace (None or <= 0); `today` if already at or past it.
    """
    if miles is None or threshold_miles is None:
        return None
    if miles >= threshold_miles:
        return today
    if miles_per_week is None or miles_per_week <= 0:
        return None
    days = math.ceil((threshold_miles - miles) / miles_per_week * 7)
    try:
        return today + timedelta(days=days)
    except OverflowError:
        return None
