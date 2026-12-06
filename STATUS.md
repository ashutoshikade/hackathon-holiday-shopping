# STATUS (append-only; 3 lines per phase per session: DONE / NEXT / BLOCKED-or-REQUEST)

## A (Ash) - Phase 0 scaffold - 13:xx
DONE: .gitignore (config.env ignored, verified), config.env.example, uv project, Makefile, docs/contract.md (v1), app/models.py (Status, Fact, all event models), app/settings.py (loads config.env as dotenv OR JSON; repo root then parent dir).
NEXT: probe both MCP servers -> docs/tool_schemas.json; app/mcp_client.py (cassettes, typed errors, retry_after); minimal /api/run SSE.
REQUEST (B): implement app/price/jsonld.py + app/need/need.py per contract; use `from app.models import Fact, Status, utc_now_iso`. Do not edit A-owned files.

## A (Ash) - Phase 0 done - 13:17
DONE: both MCP servers live-verified (sessions required: initialize -> mcp-session-id); docs/tool_schemas.json + docs/tools.json (output schemas); app/mcp_client.py (cassettes, typed errors, retry_after); /api/run streams run_started/call/run_finished in live+replay; `make dev|demo|probe`.
NEXT: Phase 1 planner/budget/verdict. NOTE B: offers on event keys have reveal_url only; `offer.verified` needs a literal so it is false for us -> deal VERIFIED = SimplyCodes status=="green" && success_rate>0. Consult threshold is GROUNDED 250-500 mi (forged law).
BLOCKED: push needs ashutoshikade as collaborator + PAT (Ash doing it). REQUEST B: config/hero.yaml ASAP (3 retailer product URLs) so I can call get_merchant_verification on real domains.

## A (Ash) - REPO MOVED - 13:2x
DONE: Fresh repo https://github.com/ashutoshikade/hackathon-holiday-shopping (old jayesh2810 repo is retired; Ash could not push there). All Phase 0 work carried over.
NEXT (B / Jay): accept the collaborator invite, then `git clone https://github.com/ashutoshikade/hackathon-holiday-shopping.git`, `git checkout -b teammate`, copy over any uncommitted work from the old clone, push `teammate`.
REQUEST (B): config/hero.yaml (3 retailer product URLs) is still the top unblocker for Phase 1.
