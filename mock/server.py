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


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
