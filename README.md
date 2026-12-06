# MileCheck

**Should I buy these running shoes today?** MileCheck reads how many miles are on your current shoes (Strava), checks stores and promo codes through the Axioms and SimplyCodes MCP servers, reads the live price off the store's own page, and answers **BUY NOW**, **WAIT** or **UNVERIFIED** with the evidence behind every number. It is willing to say "don't buy yet".

Built at the Holiday Shopping MCP Hackathon (Axioms.ai x Product.ai x SimplyCodes), December 6, 2026.

## The rule: no proof, no number

Every figure on screen carries a status chip, its source and a timestamp.

| Chip | Meaning |
|---|---|
| VERIFIED | Returned by an Axioms/SimplyCodes tool in this run |
| GROUNDED | From the Axioms truth server (e.g. the replacement mileage range) |
| ATHLETE DATA | Your own Strava account |
| SELF-REPORTED | You typed it |
| PAGE DATA | Read from the store's product page (JSON-LD) |
| HEURISTIC | A constant we chose, labeled as ours |
| UNVERIFIED | We could not verify it, so it is not used in the verdict |

Anything missing renders as "not verified". Whatever a run could not prove is listed in the "What we couldn't verify" panel, which is always visible. The verdict is decided by fixed rules, not by a language model.

## How a run works

1. **Need**: `axioms_consult` gives the replacement mileage range; Strava (or manual entry) gives miles on the shoe and weekly mileage; we project when the shoe reaches the range.
2. **Stores**: `get_merchant_verification` for each retailer (free). Stores with no working codes are skipped before any capped call.
3. **Deal**: `get_merchant_codes` for at most two finalists (counts toward the promo cap; a budget guard allows 3 per run).
4. **Price**: the store page's JSON-LD offer, fetched at run time.
5. **Verdict**: BUY NOW / WAIT / UNVERIFIED, with reasons and what would change it.

The browser gets this as a server-sent event stream. The event shapes are in [docs/contract.md](docs/contract.md).

## Run it

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
cp config.env.example config.env   # add your own AXIOMS_API_KEY; this file is git-ignored
make dev                           # REPLAY mode: recorded responses, no promo cap spent
make demo                          # LIVE mode
make test
```

Open http://localhost:8000.

Strava (optional, your own account only): put `STRAVA_CLIENT_ID` and `STRAVA_CLIENT_SECRET` in `config.env`, set the Strava app's callback domain to `localhost`, then run `uv run python -m scripts.strava_auth` once. Tokens are stored in the git-ignored `.secrets/` folder. Without Strava, choose "I'll type them".

UI development without any key:

```bash
uv run uvicorn mock.server:app --port 8001    # synthetic data, shows a MOCK badge
```

`http://localhost:8001/?scenario=edge` replays the failure states (cap reached, Strava down, no price).

## Layout

| Path | What |
|---|---|
| `app/server.py`, `planner.py`, `verdict.py`, `budget.py`, `mcp_client.py` | Run pipeline, deterministic verdict, promo budget guard, MCP client with cassettes |
| `app/price/jsonld.py` | Store-page price from JSON-LD; returns `ok=False` instead of guessing |
| `app/need/` | Strava client and need profile; manual fallback |
| `web/` | One-page UI (vanilla JS, Tailwind vendored) |
| `mock/` | Mock server and synthetic streams for UI work only |
| `config/hero.yaml` | Demo shoe and its three retailers |
| `cassettes/` | Recorded real MCP responses for REPLAY |
| `DEMO.md`, `QA.md` | Demo script, break-glass plan, judge Q&A |

## Data handling

- Strava data is read for the signed-in athlete only, shown only on their screen, cached locally for 10 minutes, never sent to a language model and never combined across users. Powered by Strava.
- Reveal links from SimplyCodes are passed through unchanged.
- API keys live in `config.env`, which is git-ignored. Each developer uses their own.

## Known limits

- Prices come from JSON-LD only. Stores that block non-browser clients or publish no offer show "not verified".
- A page with several variants reports the lowest in-stock price and says so.
- Net price excludes tax and shipping.
