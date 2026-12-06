"""FastAPI app: GET /api/run (SSE, contract v1) + static web/. Owner: A."""
from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from typing import Any, AsyncIterator

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import actions, planner, settings
from app.mcp_client import McpHub
from app.models import CallEvent, RunFinished, RunStarted

app = FastAPI(title="MileCheck")
DEFAULT_MODE = os.environ.get("MILECHECK_DEFAULT_MODE", "replay")
# Requests through the public tunnel carry Cf-Connecting-Ip: they get REPLAY unless explicitly allowed,
# so nobody with the link can spend the promo cap. The presenter's laptop (localhost) stays LIVE.
TUNNEL_LIVE = os.environ.get("MILECHECK_TUNNEL_LIVE") == "1"


def effective_mode(request: Request, asked: str | None) -> tuple[str, bool]:
    mode = asked if asked in ("live", "replay") else DEFAULT_MODE
    if mode == "live" and request.headers.get("cf-connecting-ip") and not TUNNEL_LIVE:
        return "replay", True
    return mode, False


class Emitter:
    """Queue of (event_name, payload) consumed by the SSE stream."""

    def __init__(self) -> None:
        self.q: asyncio.Queue[tuple[str, Any] | None] = asyncio.Queue()

    async def emit(self, name: str, payload: BaseModel | dict[str, Any]) -> None:
        data = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
        await self.q.put((name, data))

    async def on_call(self, ev: CallEvent) -> None:
        await self.emit("call", ev)

    async def close(self) -> None:
        await self.q.put(None)

    async def stream(self) -> AsyncIterator[str]:
        while (item := await self.q.get()) is not None:
            name, data = item
            yield f"event: {name}\ndata: {json.dumps(data)}\n\n"


async def run_pipeline(em: Emitter, params: dict[str, Any]) -> None:
    run_id = uuid.uuid4().hex[:10]
    mode = params["mode"]
    t0 = time.monotonic()
    await em.emit("run_started", RunStarted(run_id=run_id, mode="LIVE" if mode == "live" else "REPLAY"))
    if params.get("downgraded"):
        await em.emit("banner", {"level": "info", "code": "replay_public_link",
                                 "message": "Public link: showing a REPLAY of real recorded calls. Live calls run "
                                            "on the presenter's machine to protect the promo-call cap."})
    hub = McpHub(mode=mode, on_call=em.on_call)
    try:
        await planner.run(em, hub, params)
    except Exception as e:  # never die silently mid-stream
        await em.emit("banner", {"level": "error", "code": "internal_error",
                                 "message": f"Run failed: {type(e).__name__}. Nothing after this point is claimed."})
    finally:
        await hub.aclose()
        await em.emit("run_finished", RunFinished(run_id=run_id, duration_ms=int((time.monotonic() - t0) * 1000)))
        await em.close()


@app.get("/api/run")
async def api_run(
    request: Request,
    product_url: str | None = None,
    need: str = "manual",
    shoe: str | None = None,
    miles: float | None = None,
    mode: str | None = Query(default=None, pattern="^(live|replay)$"),
) -> StreamingResponse:
    eff, downgraded = effective_mode(request, mode)
    params = {"product_url": product_url, "need": need, "shoe": shoe, "miles": miles,
              "mode": eff, "downgraded": downgraded}
    em = Emitter()
    asyncio.create_task(run_pipeline(em, params))
    return StreamingResponse(em.stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class CheckoutReq(BaseModel):
    merchant: str
    mode: str | None = None


class VerifyReq(BaseModel):
    merchant: str
    promo_code: str
    mode: str | None = None


class ReportReq(BaseModel):
    merchant: str
    code_ref: str
    outcome: str  # worked | failed | expired | not_applicable
    issue: str | None = None
    mode: str | None = None


class HypeReq(BaseModel):
    claim: str
    mode: str | None = None


def _mode(request: Request, m: str | None) -> str:
    return effective_mode(request, m)[0]


@app.post("/api/checkout")
async def api_checkout(req: CheckoutReq, request: Request) -> JSONResponse:
    return JSONResponse(await actions.checkout(req.merchant, _mode(request, req.mode)))


@app.post("/api/verify_code")
async def api_verify_code(req: VerifyReq, request: Request) -> JSONResponse:
    return JSONResponse(await actions.verify_code(req.merchant, req.promo_code.strip()[:64], _mode(request, req.mode)))


@app.post("/api/report")
async def api_report(req: ReportReq, request: Request) -> JSONResponse:
    if req.outcome not in ("worked", "failed", "expired", "not_applicable"):
        return JSONResponse({"ok": False, "error_code": "bad_outcome"}, status_code=400)
    return JSONResponse(await actions.report(req.merchant, req.code_ref, req.outcome, req.issue, _mode(request, req.mode)))


@app.post("/api/hype")
async def api_hype(req: HypeReq, request: Request) -> JSONResponse:
    return JSONResponse(await actions.hype_check(req.claim.strip()[:600], _mode(request, req.mode)))


@app.get("/api/hero")
async def hero() -> JSONResponse:
    shoe_model, retailers = planner.load_retailers(None)
    return JSONResponse({"shoe_model": shoe_model, "retailers": retailers})


@app.get("/api/health")
async def health() -> JSONResponse:
    return JSONResponse({"ok": True, "key_configured": bool(settings.AXIOMS_API_KEY),
                         "truth_url": settings.TRUTH_URL, "deals_url": settings.DEALS_URL,
                         "default_mode": DEFAULT_MODE})


web_dir = settings.REPO_ROOT / "web"
if web_dir.is_dir():
    app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
