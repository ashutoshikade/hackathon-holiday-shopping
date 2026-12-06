"""MCP streamable-HTTP client for the Axioms truth + deals servers. Owner: A.

- One JSON-RPC request per HTTP call (batches are rejected upstream).
- Session: initialize -> mcp-session-id -> notifications/initialized -> calls.
- Typed errors from tool results (structuredContent.error) and HTTP status.
- rate_limited: honors retry_after / Retry-After, bounded retries.
- Cassettes: every live call is recorded to cassettes/<server>/<tool>-<hash>.json
  (args + response only; never headers or keys). mode=replay reads them back.
- Emits CallEvent via an optional async callback (feeds the SSE Live Call Log).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal

import httpx

from app import settings
from app.models import CallEvent, utc_now_iso

PROTOCOL_VERSION = "2025-06-18"
CASSETTE_DIR = settings.REPO_ROOT / "cassettes"
OBS_LOG = settings.REPO_ROOT / ".budget" / "cap_observations.jsonl"

PROMO_TOOLS = {"get_merchant_codes", "verify_promo_code", "axioms_resolve_checkout"}
SERVER_URLS = {"truth": lambda: settings.TRUTH_URL, "deals": lambda: settings.DEALS_URL}

Mode = Literal["live", "replay"]
OnCall = Callable[[CallEvent], Awaitable[None]]

_SECRET_RE = re.compile(r"(ax_live_[A-Za-z0-9_]+|Bearer\s+[A-Za-z0-9._\-]+)")
_REDACT_KEYS = {"promo_code"}  # user-typed codes are shown masked in the call log


class McpError(Exception):
    def __init__(self, code: str, message: str = "", retry_after: float | None = None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.retry_after = retry_after


@dataclass
class ToolResult:
    server: str
    tool: str
    args: dict[str, Any]
    ok: bool
    structured: dict[str, Any] | None
    text: str | None
    error_code: str | None = None
    error_message: str | None = None
    retry_after: float | None = None
    latency_ms: int | None = None
    replayed: bool = False
    recorded_at: str = field(default_factory=utc_now_iso)

    def to_cassette(self) -> dict[str, Any]:
        d = {k: getattr(self, k) for k in (
            "server", "tool", "args", "ok", "structured", "text", "error_code",
            "error_message", "retry_after", "latency_ms", "recorded_at")}
        return json.loads(scrub(json.dumps(d)))


def scrub(s: str) -> str:
    return _SECRET_RE.sub("[REDACTED]", s)


def redact_args(args: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for k, v in args.items():
        if k in _REDACT_KEYS and isinstance(v, str):
            out[k] = (v[:2] + "***") if len(v) > 2 else "***"
        else:
            out[k] = v
    return out


def classify(structured: dict[str, Any] | None, text: str | None, is_err: bool
             ) -> tuple[str | None, str | None, float | None]:
    """Typed error code from a tool result: error / refusal / status fields."""
    code = msg = None
    retry_after = None
    if isinstance(structured, dict):
        err = structured.get("error")
        if isinstance(err, dict):
            code, msg = err.get("code") or err.get("error"), err.get("message")
        elif isinstance(err, str):
            code, msg = err, structured.get("message") or structured.get("reason")
        if not code and isinstance(structured.get("refusal"), str):
            code = structured["refusal"]
        ra = structured.get("retry_after")
        retry_after = float(ra) if isinstance(ra, (int, float)) else None
    if code and not msg and text:
        msg = text[:300]
    if is_err and not code:
        code, msg = "tool_error", (text or "")[:300]
    return code, msg, retry_after


def cassette_path(server: str, tool: str, args: dict[str, Any]) -> Path:
    canon = json.dumps({"server": server, "tool": tool, "args": args}, sort_keys=True)
    h = hashlib.sha256(canon.encode()).hexdigest()[:16]
    return CASSETTE_DIR / server / f"{tool}-{h}.json"


def _parse_body(resp: httpx.Response, want_id: int | None) -> dict[str, Any] | None:
    ctype = resp.headers.get("content-type", "")
    text = resp.text
    if not text.strip():
        return None
    if "text/event-stream" in ctype:
        last = None
        for line in text.splitlines():
            if line.startswith("data:"):
                try:
                    msg = json.loads(line[5:].strip())
                except json.JSONDecodeError:
                    continue
                if want_id is None or msg.get("id") == want_id:
                    last = msg
        return last
    return resp.json()


def _observe(tool: str, structured: dict[str, Any] | None) -> None:
    """Log any cap / remaining / reset info the server returns, to tune the budget."""
    if not structured:
        return
    hits = {}
    def walk(obj: Any, path: str) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                p = f"{path}.{k}" if path else k
                if any(w in k.lower() for w in ("cap", "remaining", "quota", "limit", "resets", "used")) \
                        and not isinstance(v, (dict, list)) and k != "capsule":
                    hits[p] = v
                walk(v, p)
    walk(structured, "")
    if hits:
        OBS_LOG.parent.mkdir(exist_ok=True)
        with OBS_LOG.open("a") as f:
            f.write(json.dumps({"ts": utc_now_iso(), "tool": tool, "fields": hits}) + "\n")


class McpSession:
    def __init__(self, server: str, client: httpx.AsyncClient):
        self.server = server
        self.url = SERVER_URLS[server]()
        self.client = client
        self.session_id: str | None = None
        self._id = 0
        self._lock = asyncio.Lock()

    def _headers(self) -> dict[str, str]:
        if not settings.AXIOMS_API_KEY:
            raise McpError("missing_api_key", "AXIOMS_API_KEY not configured")
        h = {
            "Authorization": f"Bearer {settings.AXIOMS_API_KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.session_id:
            h["mcp-session-id"] = self.session_id
            h["MCP-Protocol-Version"] = PROTOCOL_VERSION
        return h

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        resp = await self.client.post(self.url, json=payload, headers=self._headers())
        if resp.status_code == 401:
            raise McpError("invalid_token", "API key refused (developer access?)")
        if resp.status_code == 429:
            ra = resp.headers.get("retry-after")
            raise McpError("rate_limited", "HTTP 429", float(ra) if ra else None)
        return resp

    async def ensure(self) -> None:
        async with self._lock:
            if self.session_id:
                return
            self._id += 1
            resp = await self._post({
                "jsonrpc": "2.0", "id": self._id, "method": "initialize",
                "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                           "clientInfo": {"name": "milecheck", "version": "0.1.0"}},
            })
            sid = resp.headers.get("mcp-session-id")
            if resp.status_code >= 400 or not sid:
                raise McpError("initialize_failed", f"HTTP {resp.status_code}")
            self.session_id = sid
            await self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    async def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        await self.ensure()
        self._id += 1
        rid = self._id
        payload = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}
        resp = await self._post(payload)
        if resp.status_code in (400, 404) and "session" in resp.text.lower():
            self.session_id = None  # session expired: re-initialize once
            await self.ensure()
            resp = await self._post(payload)
        if resp.status_code >= 400:
            raise McpError(f"http_{resp.status_code}", scrub(resp.text[:200]))
        msg = _parse_body(resp, rid)
        if msg is None:
            raise McpError("empty_response", f"no JSON-RPC reply for {method}")
        if "error" in msg:
            err = msg["error"]
            raise McpError(str(err.get("message") or err.get("code")), json.dumps(err)[:200])
        return msg.get("result") or {}


class McpHub:
    """One session per server, shared across a run. Records/replays cassettes."""

    def __init__(self, mode: Mode = "live", on_call: OnCall | None = None,
                 max_retries: int = 2, max_wait_s: float = 8.0):
        self.mode = mode
        self.on_call = on_call
        self.max_retries = max_retries
        self.max_wait_s = max_wait_s
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=10.0))
        self._sessions: dict[str, McpSession] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    def session(self, server: str) -> McpSession:
        if server not in self._sessions:
            self._sessions[server] = McpSession(server, self._client)
        return self._sessions[server]

    async def list_tools(self, server: str) -> dict[str, Any]:
        return await self.session(server).rpc("tools/list")

    async def _emit(self, ev: CallEvent) -> None:
        if self.on_call:
            await self.on_call(ev)

    async def traced(self, server: str, tool: str, args_redacted: dict[str, Any], coro: Awaitable[Any],
                     ok_fn: Callable[[Any], tuple[bool, str | None]]) -> Any:
        """Run a non-MCP read (store page, Strava) and log it in the Live Call Log too."""
        call_id = uuid.uuid4().hex[:8]
        await self._emit(CallEvent(call_id=call_id, server=server, tool=tool, args_redacted=args_redacted,
                                   state="started"))
        t0 = time.monotonic()
        try:
            result = await coro
            ok, err = ok_fn(result)
        except Exception as e:
            result, ok, err = None, False, type(e).__name__
        await self._emit(CallEvent(call_id=call_id, server=server, tool=tool, args_redacted=args_redacted,
                                   state="ok" if ok else "error", latency_ms=int((time.monotonic() - t0) * 1000),
                                   error_code=err))
        return result

    async def call(self, server: str, tool: str, args: dict[str, Any]) -> ToolResult:
        call_id = uuid.uuid4().hex[:8]
        promo = tool in PROMO_TOOLS
        red = redact_args(args)
        await self._emit(CallEvent(call_id=call_id, server=server, tool=tool, args_redacted=red,
                                   state="started", counts_toward_promo_cap=promo))
        if self.mode == "replay":
            res = self._replay(server, tool, args)
        else:
            res = await self._live(server, tool, args)
        await self._emit(CallEvent(
            call_id=call_id, server=server, tool=tool, args_redacted=red,
            state="ok" if res.ok else "error", latency_ms=res.latency_ms,
            error_code=res.error_code, counts_toward_promo_cap=promo))
        return res

    def _replay(self, server: str, tool: str, args: dict[str, Any]) -> ToolResult:
        p = cassette_path(server, tool, args)
        if not p.is_file():
            return ToolResult(server, tool, args, ok=False, structured=None, text=None,
                              error_code="no_cassette", error_message=f"no recording for {tool}",
                              replayed=True)
        d = json.loads(p.read_text())
        if d.get("error_code") == "tool_error":  # reclassify older recordings
            code, msg, ra = classify(d.get("structured"), d.get("text"), True)
            d.update(error_code=code, error_message=msg, retry_after=ra)
        return ToolResult(**{**d, "replayed": True})

    async def _live(self, server: str, tool: str, args: dict[str, Any]) -> ToolResult:
        attempt = 0
        t0 = time.monotonic()
        while True:
            try:
                result = await self.session(server).rpc("tools/call", {"name": tool, "arguments": args})
                res = self._to_result(server, tool, args, result)
            except McpError as e:
                res = ToolResult(server, tool, args, ok=False, structured=None, text=None,
                                 error_code=e.code, error_message=e.message, retry_after=e.retry_after)
            except httpx.HTTPError as e:
                res = ToolResult(server, tool, args, ok=False, structured=None, text=None,
                                 error_code="network_error", error_message=type(e).__name__)
            if res.error_code == "rate_limited" and attempt < self.max_retries:
                attempt += 1
                await asyncio.sleep(min(res.retry_after or 2.0 * attempt, self.max_wait_s))
                continue
            break
        res.latency_ms = int((time.monotonic() - t0) * 1000)
        _observe(tool, res.structured)
        if res.error_code not in ("network_error", "missing_api_key"):
            p = cassette_path(server, tool, args)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(res.to_cassette(), indent=2))
        return res

    @staticmethod
    def _to_result(server: str, tool: str, args: dict[str, Any], result: dict[str, Any]) -> ToolResult:
        structured = result.get("structuredContent")
        text = "\n".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text") or None
        if structured is None and text:
            try:
                parsed = json.loads(text)
                structured = parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                pass
        is_err = bool(result.get("isError"))
        code, msg, retry_after = classify(structured, text, is_err)
        return ToolResult(server, tool, args, ok=not is_err and code is None, structured=structured,
                          text=text, error_code=code, error_message=msg, retry_after=retry_after)
