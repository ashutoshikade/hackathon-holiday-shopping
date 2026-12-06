"""Probe both Axioms MCP servers: initialize + tools/list -> docs/tool_schemas.json.
Optionally (--free) make two non-promo calls to see real response shapes. Owner: A."""
import asyncio, json, sys
from app.mcp_client import McpHub
from app.settings import REPO_ROOT

async def main(free: bool) -> None:
    hub = McpHub(mode="live")
    out = {}
    try:
        for server in ("truth", "deals"):
            try:
                res = await hub.list_tools(server)
                out[server] = {"url": hub.session(server).url, "tools": res.get("tools", [])}
                print(server, "OK:", [t["name"] for t in out[server]["tools"]])
            except Exception as e:
                out[server] = {"error": str(e)}
                print(server, "ERROR:", e)
        (REPO_ROOT / "docs" / "tool_schemas.json").write_text(json.dumps(out, indent=2))
        if free:
            for server, tool, args in [
                ("deals", "get_merchant_verification", {"merchant": "nike.com"}),
                ("truth", "axioms_consult", {"category": "running-shoes",
                    "question": "how many miles before running shoes should be replaced"}),
            ]:
                r = await hub.call(server, tool, args)
                print(f"\n== {tool} ok={r.ok} err={r.error_code} {r.latency_ms}ms")
                print(json.dumps(r.structured, indent=1)[:2500] if r.structured else (r.text or "")[:1500])
    finally:
        await hub.aclose()

asyncio.run(main("--free" in sys.argv))
