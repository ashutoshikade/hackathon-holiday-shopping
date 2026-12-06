"""Mock server for UI development. Owner: B.  SYNTHETIC DATA ONLY, never used in the demo.

Serves web/ and replays mock/mock_run.jsonl at /api/run?mock=1 in the CONTRACT v1 shape
(run_started.mode == "MOCK", so the UI shows the MOCK badge). ?scenario=edge replays the
honest-failure stream; ?speed=4 plays faster.
Run: make mock   (or: uv run uvicorn mock.server:app --port 8001)
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator

import yaml
from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
SCENARIOS = {"run": "mock_run.jsonl", "edge": "mock_edge.jsonl"}
app = FastAPI(title="MileCheck MOCK")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


async def _replay(path: Path, speed: float) -> AsyncIterator[str]:
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line.replace("__NOW__", _now()))
        await asyncio.sleep(row.get("delay_ms", 100) / 1000 / speed)
        if row["event"] == "run_started":
            row["data"]["mode"] = "MOCK"  # this server can never claim LIVE or REPLAY
        yield f"event: {row['event']}\ndata: {json.dumps(row['data'])}\n\n"


@app.get("/api/run")
async def api_run(scenario: str = "run", speed: float = 1.0) -> StreamingResponse:
    path = Path(__file__).parent / SCENARIOS.get(scenario, SCENARIOS["run"])
    return StreamingResponse(_replay(path, max(0.1, min(speed, 50.0))), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/health")
async def health() -> JSONResponse:
    return JSONResponse({"ok": True, "mock": True, "default_mode": "mock", "key_configured": False})


@app.get("/api/hero")
async def hero() -> JSONResponse:
    return JSONResponse(yaml.safe_load((ROOT / "config" / "hero.yaml").read_text()))


# ---- on-click actions: SYNTHETIC answers in the same shape as app/actions.py ----

def _call(server: str, tool: str, args: dict, cap: bool = False) -> dict:
    return {"call_id": f"mock-{tool}", "server": server, "tool": tool, "args_redacted": args, "state": "ok",
            "latency_ms": 420, "error_code": None, "ts": _now(), "counts_toward_promo_cap": cap}


@app.post("/api/checkout")
async def checkout(body: dict) -> JSONResponse:
    m = body.get("merchant")
    return JSONResponse({"mode": "MOCK", "ok": True, "error_code": None, "message": None, "merchant": m,
                         "calls": [_call("deals", "axioms_resolve_checkout", {"merchant": m, "limit": 3}, True)],
                         "checkout_link": "https://example.com/mock-checkout", "checkout_link_kind": "reveal_code",
                         "price": None, "price_status": "no_live_price_source", "attribution": "SimplyCodes"})


@app.post("/api/verify_code")
async def verify_code(body: dict) -> JSONResponse:
    m, code = body.get("merchant"), str(body.get("promo_code") or "")
    verdict = {"W": "VERIFIED_OK", "N": "CONFIDENT_NO"}.get(code[:1].upper(), "UNTESTED")  # dev switch
    return JSONResponse({"mode": "MOCK", "ok": True, "error_code": None, "message": None, "merchant": m,
                         "calls": [_call("deals", "verify_promo_code", {"merchant": m, "promo_code": code[:2] + "***"}, True)],
                         "verdict": verdict, "verified_at": _now(),
                         "capsule": f"MOCK capsule: synthetic {verdict} answer for UI development.",
                         "channels_observed": ["mock"], "caveats": [], "attribution": "SimplyCodes"})


@app.post("/api/report")
async def report(body: dict) -> JSONResponse:
    return JSONResponse({"mode": "MOCK", "ok": True, "error_code": None, "message": None,
                         "calls": [_call("deals", "report_code_outcome", {k: body.get(k) for k in ("merchant", "code_ref", "outcome")})],
                         "recorded": True, "outcome": body.get("outcome"), "received_at": _now(),
                         "standing_note": "MOCK: nothing was sent to SimplyCodes."})


@app.post("/api/hype")
async def hype(body: dict) -> JSONResponse:
    claim = str(body.get("claim") or "")
    return JSONResponse({"mode": "MOCK", "ok": True, "error_code": None, "message": None,
                         "calls": [_call("truth", "axioms_check", {"claim": claim, "category": "running-shoes"})],
                         "status": "graded", "check_id": "chk_mock", "graded_at": _now(),
                         "claims": [{"text": claim, "state": "checked_not_settled", "tier": None,
                                     "plain_truth": "MOCK: synthetic answer. The evidence does not settle this claim.",
                                     "what_would_change": "MOCK: a controlled study in everyday runners.",
                                     "qualifier": None, "condition": None, "reason": None}],
                         "display_status": "UNVERIFIED", "reason": None})


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
