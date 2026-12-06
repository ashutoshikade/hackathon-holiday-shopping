.PHONY: dev demo test probe mock

PORT ?= 8000

dev:      ## replay mode by default (no promo-cap burn)
	MILECHECK_DEFAULT_MODE=replay uv run uvicorn app.server:app --reload --port $(PORT)

demo:     ## live mode, LIVE badge
	MILECHECK_DEMO=1 MILECHECK_DEFAULT_MODE=live uv run uvicorn app.server:app --port $(PORT)

test:
	uv run pytest -q

probe:    ## initialize + tools/list on both servers -> docs/tool_schemas.json
	uv run python -m scripts.probe

mock:     ## B's mock SSE server
	uv run uvicorn mock.server:app --port 8001

tunnel:   ## public link (REPLAY for visitors; LIVE only from localhost)
	cloudflared tunnel --url http://localhost:$(PORT)
