"""FastAPI app: GET /api/run (SSE, contract v1) + static web/. Owner: A."""
from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from typing import Any, AsyncIterator

from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import planner, settings
from app.mcp_client import McpHub
from app.models import CallEvent, RunFinished, RunStarted

app = FastAPI(title="MileCheck")
DEFAULT_MODE = os.environ.get("MILECHECK_DEFAULT_MODE", "replay")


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
    product_url: str | None = None,
    need: str = "manual",
    shoe: str | None = None,
    miles: float | None = None,
    mode: str | None = Query(default=None, pattern="^(live|replay)$"),
) -> StreamingResponse:
    params = {"product_url": product_url, "need": need, "shoe": shoe, "miles": miles,
              "mode": mode or DEFAULT_MODE}
    em = Emitter()
    asyncio.create_task(run_pipeline(em, params))
    return StreamingResponse(em.stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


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
