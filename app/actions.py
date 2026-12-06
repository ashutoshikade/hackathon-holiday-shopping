"""Phase 3 on-click actions (JSON, not SSE). Owner: A.

Each returns {"calls": [CallEvent...], ...} so the UI can append them to the Live Call Log.
Promo-cap tools (axioms_resolve_checkout, verify_promo_code) go through the budget guard.
Nothing here invents values: every field is copied from the tool response or is null.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

from app.budget import RunBudget
from app.mcp_client import McpHub
from app.models import CallEvent

CHECK_POLL_S = 20.0


class _Collector:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, ev: CallEvent) -> None:
        self.calls.append(ev.model_dump(mode="json"))


async def _with_hub(mode: str, fn) -> dict[str, Any]:
    col = _Collector()
    hub = McpHub(mode=mode, on_call=col)
    try:
        out = await fn(hub)
    finally:
        await hub.aclose()
    return {"mode": "LIVE" if mode == "live" else "REPLAY", "calls": col.calls, **out}


def _budget_refusal(b: RunBudget) -> dict[str, Any]:
    return {"ok": False, "error_code": b.denied_reason,
            "message": "Promo-call budget guard refused this call; nothing was looked up.",
            "budget": b.event().model_dump()}


async def checkout(merchant: str, mode: str) -> dict[str, Any]:
    b = RunBudget(live=mode == "live", per_run=1)
    if not b.can_spend():
        return {"calls": [], **_budget_refusal(b)}

    async def go(hub: McpHub) -> dict[str, Any]:
        res = await hub.call("deals", "axioms_resolve_checkout", {"merchant": merchant, "limit": 3})
        b.spend("axioms_resolve_checkout")
        if res.error_code == "rate_capped":
            b.mark_capped()
        s = res.structured or {}
        return {"ok": res.ok, "error_code": res.error_code, "message": res.error_message,
                "merchant": merchant, "status": s.get("status"),
                "checkout_link": s.get("checkout_link"), "checkout_link_kind": s.get("checkout_link_kind"),
                "price": s.get("price"), "price_status": s.get("price_status"),
                "attribution": "SimplyCodes", "budget": b.event().model_dump()}
    return await _with_hub(mode, go)


async def verify_code(merchant: str, promo_code: str, mode: str) -> dict[str, Any]:
    b = RunBudget(live=mode == "live", per_run=1)
    if not b.can_spend():
        return {"calls": [], **_budget_refusal(b)}

    async def go(hub: McpHub) -> dict[str, Any]:
        res = await hub.call("deals", "verify_promo_code", {"merchant": merchant, "promo_code": promo_code})
        b.spend("verify_promo_code")
        if res.error_code == "rate_capped":
            b.mark_capped()
        s = res.structured or {}
        meta = s.get("meta") or {}
        return {"ok": res.ok, "error_code": res.error_code, "message": res.error_message,
                "merchant": merchant, "verdict": s.get("verdict"),
                "verified_at": meta.get("verified_at"), "capsule": s.get("capsule"),
                "channels_observed": s.get("channels_observed"), "caveats": s.get("caveats"),
                "attribution": "SimplyCodes", "budget": b.event().model_dump()}
    return await _with_hub(mode, go)


async def report(merchant: str, code_ref: str, outcome: str, issue: str | None, mode: str) -> dict[str, Any]:
    async def go(hub: McpHub) -> dict[str, Any]:
        args: dict[str, Any] = {"merchant": merchant, "code_ref": code_ref, "outcome": outcome}
        if outcome == "failed" and issue:
            args["issue"] = issue
        res = await hub.call("deals", "report_code_outcome", args)
        s = res.structured or {}
        return {"ok": res.ok, "error_code": res.error_code, "message": res.error_message,
                "recorded": s.get("recorded"), "outcome": s.get("outcome"),
                "received_at": s.get("received_at"), "standing_note": s.get("standing_note")}
    return await _with_hub(mode, go)


async def hype_check(claim: str, mode: str) -> dict[str, Any]:
    """axioms_check; polls a pending check_id until graded or CHECK_POLL_S elapses."""
    async def go(hub: McpHub) -> dict[str, Any]:
        args: dict[str, Any] = {"claim": claim, "category": "running-shoes"}
        res = await hub.call("truth", "axioms_check", args)
        t0 = time.monotonic()
        hops = 0
        while res.ok and (res.structured or {}).get("status") == "pending" \
                and time.monotonic() - t0 < CHECK_POLL_S and hops < 12:
            s = res.structured or {}
            hops += 1
            if mode == "live":
                await asyncio.sleep(min(max((s.get("retry_after_ms") or 2000) / 1000, 1.0), 5.0))
            # replay: the check_id cassette holds the last (graded) poll, so one hop reaches it
            res = await hub.call("truth", "axioms_check", {"check_id": s["check_id"]})
        s = res.structured or {}
        status = s.get("status")
        claims = [{k: c.get(k) for k in ("text", "state", "plain_truth", "tier", "what_would_change",
                                         "qualifier", "condition", "reason")}
                  for c in (s.get("claims") or [])]
        return {"ok": res.ok, "error_code": res.error_code, "message": res.error_message,
                "status": status, "check_id": s.get("check_id"), "graded_at": s.get("graded_at"),
                "claims": claims,
                # pending is never a grade: the UI must show UNVERIFIED for it
                "display_status": "VERIFIED" if claims and all(c["state"] == "verified" for c in claims)
                else "UNVERIFIED",
                "reason": s.get("reason") or s.get("note")}
    return await _with_hub(mode, go)
