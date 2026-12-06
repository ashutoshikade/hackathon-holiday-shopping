"""Deterministic verdict over tool outputs. Owner: A. No LLM, no network.

BUY_NOW   need high AND >=1 SimplyCodes-verified offer that applies to this shoe
          (storewide, or offer title names the shoe) AND merchant record acceptable.
WAIT      need low, or no applicable verified offer. Say what would change it.
UNVERIFIED  need unknown or no merchant could be verified. Refuse to quantify savings.
net_effective_price only for BUY_NOW with a verified storewide percent/amount rate and a
page price; otherwise None and "no saving claimed".
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from app.models import Fact, Status, Threshold, VerdictEvent, utc_now_iso

HEURISTIC_THRESHOLD = (300.0, 500.0)
NEED_HORIZON_DAYS = 21

_RANGE_RE = re.compile(r"(\d{2,4})\s*(?:-|–|to)\s*(\d{2,4})[\s-]*mile", re.I)


# ---- threshold -------------------------------------------------------------

def threshold_from_consult(structured: dict[str, Any] | None) -> Threshold:
    """Parse a mileage range from consult laws, forged tier first. Else HEURISTIC."""
    laws = ((structured or {}).get("pack") or {}).get("laws") or []
    for tier in ("forged", "probable"):
        for law in laws:
            if law.get("tier") != tier:
                continue
            text = law.get("text", "")
            if "cushion" not in text.lower() and "replace" not in text.lower():
                continue
            r = _pick_range(text)
            if r:
                return Threshold(low=r[0], high=r[1], status=Status.GROUNDED, consult_text=text)
    note = None
    if laws:
        note = laws[0].get("text")
    return Threshold(low=HEURISTIC_THRESHOLD[0], high=HEURISTIC_THRESHOLD[1],
                     status=Status.HEURISTIC, consult_text=note)


def _pick_range(text: str) -> tuple[float, float] | None:
    """Prefer a range tagged plateau/replace/retire; else the widest plausible one."""
    cands = []
    for m in _RANGE_RE.finditer(text):
        lo, hi = float(m.group(1)), float(m.group(2))
        if 150 <= lo < hi <= 1000:
            tail = text[m.end():m.end() + 20].lower()
            tagged = any(w in tail for w in ("plateau", "replace", "retire"))
            cands.append((tagged, hi - lo, lo, hi))
    if not cands:
        return None
    _, _, lo, hi = max(cands)
    return lo, hi


def local_projected_date(miles: float, miles_per_week: float | None, threshold_miles: float,
                         today: date) -> date | None:
    """Fallback with B's signature; used only if app.need.need is unavailable."""
    if miles >= threshold_miles:
        return today
    if not miles_per_week or miles_per_week <= 0:
        return None
    return today + timedelta(days=math.ceil((threshold_miles - miles) / miles_per_week * 7))


@dataclass
class NeedAssessment:
    level: str  # high | low | unknown
    reason: str
    would_change: list[str] = field(default_factory=list)


def assess_need(miles: float | None, threshold: Threshold, projected: date | None,
                today: date, has_weekly: bool) -> NeedAssessment:
    if miles is None:
        return NeedAssessment("unknown", "Shoe mileage unknown (Strava unavailable and none entered).",
                              ["Enter your shoe's miles or connect Strava."])
    lo = threshold.low
    src = "Axioms consult" if threshold.status == Status.GROUNDED else "our default"
    if miles >= lo:
        return NeedAssessment("high", f"Shoe is at {miles:.0f} mi, inside the {lo:.0f}-{threshold.high:.0f} mi "
                                      f"replacement window ({src}).")
    if projected and (projected - today).days <= NEED_HORIZON_DAYS:
        return NeedAssessment("high", f"At your 4-week pace the shoe reaches {lo:.0f} mi on "
                                      f"{projected.isoformat()}, within {NEED_HORIZON_DAYS} days.")
    if projected:
        return NeedAssessment("low", f"Shoe is at {miles:.0f} mi; projected to reach {lo:.0f} mi on "
                                     f"{projected.isoformat()}, more than {NEED_HORIZON_DAYS} days out.",
                              [f"Projected date moving within {NEED_HORIZON_DAYS} days of {lo:.0f} mi."])
    wc = [f"Reaching {lo:.0f} mi on this shoe."]
    if not has_weekly:
        wc.append("Weekly mileage (connect Strava) to project a retirement date.")
    return NeedAssessment("low", f"Shoe is at {miles:.0f} mi, below the {lo:.0f} mi window ({src}).", wc)


# ---- offers ----------------------------------------------------------------

_GENDER = {"men", "mens", "women", "womens", "kids", "boys", "girls", "unisex"}
_GENERIC = _GENDER | {"running", "shoe", "shoes", "the", "and"}


def _tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", s.lower()) if len(t) > 1}


def offer_applicability(offer: dict[str, Any], shoe_model: str | None) -> str:
    """storewide | names_shoe | specific (applies to something else / unknown)."""
    if offer.get("storewide") is True:
        return "storewide"
    if shoe_model:
        shoe, title = _tokens(shoe_model), _tokens(offer.get("title") or "")
        want = shoe - _GENERIC
        # title must name every model token, and must not restrict to a gender the shoe doesn't name
        extra_gender = (title & _GENDER) - shoe
        if want and want <= title and not extra_gender:
            return "names_shoe"
    return "specific"


def offer_rate_text(offer: dict[str, Any]) -> str | None:
    if isinstance(offer.get("percent_off"), (int, float)) and offer["percent_off"] > 0:
        return f"{offer['percent_off']:g}% off"
    cents = offer.get("amount_off") or offer.get("amount_off_cents")
    if isinstance(cents, (int, float)) and cents > 0:
        return f"${cents / 100:.2f} off"
    return None


@dataclass
class DealPick:
    merchant_domain: str
    offer: dict[str, Any] | None
    applicability: str | None
    payload: dict[str, Any]  # full get_merchant_codes structured content


def pick_offer(offers: list[dict[str, Any]], shoe_model: str | None) -> tuple[dict | None, str | None]:
    """First SimplyCodes-verified offer, in serving order (never re-ranked), that applies.
    Falls back to the first verified offer of any applicability for display."""
    verified = [o for o in offers if o.get("verified") is True]
    for o in verified:
        a = offer_applicability(o, shoe_model)
        if a in ("storewide", "names_shoe"):
            return o, a
    if verified:
        return verified[0], offer_applicability(verified[0], shoe_model)
    return None, None


def net_price(price: float, offer: dict[str, Any]) -> float | None:
    if not offer_rate_text(offer):
        return None
    min_spend = offer.get("minimum_spend_cents")
    if isinstance(min_spend, (int, float)) and price * 100 < min_spend:
        return None
    if isinstance(offer.get("percent_off"), (int, float)) and offer["percent_off"] > 0:
        return round(price * (1 - offer["percent_off"] / 100), 2)
    cents = offer.get("amount_off") or offer.get("amount_off_cents")
    return round(max(price - cents / 100, 0), 2)


# ---- verdict ---------------------------------------------------------------

def decide(need: NeedAssessment, merchants_ok: list[str], deal: DealPick | None,
           price_fact: Fact | None, merchant_names: dict[str, str]) -> VerdictEvent:
    reasons: list[str] = []
    would: list[str] = list(need.would_change)

    if need.level == "unknown" or not merchants_ok:
        if not merchants_ok:
            reasons.append("No retailer could be verified by SimplyCodes, so no deal is claimed.")
        reasons.insert(0, need.reason)
        if not merchants_ok:
            would.append("A retailer with a SimplyCodes verification record.")
        return VerdictEvent(verdict="UNVERIFIED", reasons=reasons, would_change=would)

    reasons.append(need.reason)
    usable = deal is not None and deal.offer is not None and deal.applicability in ("storewide", "names_shoe")

    if deal and deal.offer:
        name = merchant_names.get(deal.merchant_domain, deal.merchant_domain)
        title = deal.offer.get("title") or "offer"
        when = deal.offer.get("last_verified_at") or (deal.payload.get("meta") or {}).get("verified_at")
        if usable:
            reasons.append(f"SimplyCodes verified \"{title}\" at {name} (last verified {_d(when)}).")
        else:
            reasons.append(f"SimplyCodes' verified offer at {name} is \"{title}\", which is not storewide "
                           f"and doesn't name your shoe, so no saving is claimed.")
    else:
        reasons.append("No SimplyCodes-verified offer at the shortlisted retailers.")

    if need.level == "high" and usable:
        net = None
        if price_fact is not None and isinstance(price_fact.value, (int, float)) and deal.applicability == "storewide":
            v = net_price(float(price_fact.value), deal.offer)
            if v is not None:
                net = Fact(id="net_effective_price", label="Net effective price", value=v, unit=price_fact.unit,
                           status=Status.PAGE_DATA,
                           source=f"page price ({price_fact.source}) x SimplyCodes-verified "
                                  f"{offer_rate_text(deal.offer)}",
                           as_of=utc_now_iso(),
                           note="Computed only from a SimplyCodes-verified storewide rate.")
        if net is None:
            reasons.append("No saving claimed: no verified storewide rate or no live page price to apply it to.")
        return VerdictEvent(verdict="BUY_NOW", reasons=reasons, would_change=[
            "SimplyCodes marking this code as failing (report_code_outcome).",
        ], net_effective_price=net, merchant_domain=deal.merchant_domain)

    if not usable:
        would.append("A SimplyCodes-verified storewide code (or one naming your shoe) at a shortlisted retailer.")
    return VerdictEvent(verdict="WAIT", reasons=reasons, would_change=would,
                        merchant_domain=deal.merchant_domain if deal else None)


def _d(ts: str | None) -> str:
    return ts[:10] if ts else "date unrecorded"
