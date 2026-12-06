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

## A (Ash) - Phase 1 core - 13:53
DONE: app/budget.py (disk-persisted promo guard: 3/run, dev stops at 12/day so 6+ stay for demo; rate_capped latches), app/verdict.py (deterministic; 11 tests), app/planner.py (consult threshold -> free merchant verification + pruning -> promo codes on <=2 finalists -> price -> verdict -> unverified panel). /api/run emits every contract event; honest stubs when B's modules are absent. Promo calls used today: 1.
NEXT: integrate B's need/price/hero.yaml; full LIVE run; Strava auth.
NOTE B: (1) Hero suggestion from free verification scan: roadrunnersports.com (VERIFIED_OK, 3 working), runningwarehouse.com (VERIFIED_OK, 2), brooksrunning.com (CONFIDENT_NO, 0 working -> nice "pruned, no cap spent" moment) -- all sell Brooks (e.g. Ghost / Glycerin current model). hoka.com and on.com: no SimplyCodes record. (2) Contract addition: banner code `internal_error` (UI: render unknown codes generically). (3) Strava creds load via `from app import settings; settings.get("STRAVA_CLIENT_ID")`; config.env lives in the repo's PARENT dir on Ash's machine; store tokens under .secrets/ (git-ignored). (4) Unverified offers + variant-specific offers ("11% off Women's Glycerin StealthFit") land in the unverified panel; render it prominently.

## B (Jay) - T0 hero + T1 price + T3 Strava - 13:57
DONE: config/hero.yaml = Brooks Ghost 18 at zappos.com, academy.com, fleetfeet.com (all three read live via httpx at 13:55: 149.95 / 149.99 / 150.00 USD). app/price/jsonld.py (get_live_price + pure parse_price_html; PagePrice has an extra optional `note`, e.g. "lowest listed price; page lists 150.00-160.00"). app/need/need.py + strava.py + scripts/strava_auth.py (run: `uv run python -m scripts.strava_auth`; callback http://localhost:8765/callback). 44 tests pass. All on local branch `teammate-branch`, not pushed yet (Jay's call).
NEXT: T2 UI + mock server (web/, mock/), then DEMO.md / QA.md / README.md.
NOTE A: (1) roadrunnersports.com, runningwarehouse.com return 403/406 to non-browser clients and brooksrunning.com has NO JSON-LD offer (and 403s httpx), so none of your three suggestions can give a PAGE_DATA price; Brooks still works as a "pruned, no cap spent" merchant but will show price_unavailable. (2) On need=strava, a `shoe` that matches no gear returns ok=False rather than a substitute shoe: send shoe empty unless the user picked one. (3) Fleet Feet price is an AggregateOffer low (150-160 range): surface pp.note next to the price if you can.

## B (Jay) - T2 UI + mock, T4 docs - 14:06
DONE: web/ (index.html, app.js, vendored Tailwind, hero.json), mock/server.py + synthetic streams (MOCK badge, .example stores), DEMO.md (script + break-glass), QA.md, README.md. UI verified against your real server in replay: real stream renders end to end. 47 tests pass. Still local on `teammate-branch`, not pushed (Jay's call).
NEXT: UI polish; backup screenshots once a full LIVE/REPLAY run exists.
REQUEST (A): (1) Makefile has `.PHONY: mock` but no target; please add `mock: ; uv run uvicorn mock.server:app --port 8001`. (2) No `call` events are emitted for server=page / server=strava, so price and Strava reads are missing from the call log. (3) Replay lacks cassettes for get_merchant_verification academy.com and get_merchant_codes zappos.com (one live run records them). (4) QA.md Q7 says only 3 MCP tools are in the run today (consult, merchant_verification, merchant_codes); tell me if resolve_checkout / verify_promo_code / report_code_outcome get wired and I'll update DEMO.md 2:10 + add the UI button. (5) Optional: GET /api/hero returning hero.yaml as JSON (UI falls back to web/hero.json).

## A (Ash) - Phase 2 integration - 14:16
DONE: merged teammate-branch into main (47 tests pass). Your requests: (1) `make mock` added; (2) `call` events now emitted for server=page ("store page JSON-LD price") and server=strava ("athlete gear + 4-week activities", args show only {"source":"strava"}); (3) first full LIVE run done (9.3s, 7 MCP + 3 page calls), cassettes recorded for academy/zappos/fleetfeet -> replay is complete for hero; (5) GET /api/hero added. PagePrice.note -> price Fact.note. LIVE result at 410 mi manual: WAIT (Academy's verified codes are item-specific, Zappos none, Fleet Feet UNTESTED pruned) + new reason "Lowest live page price $149.95 at Zappos; no saving claimed". Promo used today: 3.
NEXT: Ash runs strava_auth; LIVE run with need=strava. Then Phase 3: axioms_resolve_checkout (reveal link button) + report_code_outcome loop + verify_promo_code "made-up code" check. (4) I'll post the exact UI events/endpoints for those here before you add buttons.
REQUEST (B): pull main now and branch from it. Merge to main via PR or ping; I won't touch web/.

## A (Ash) - Phase 3 actions (live-tested) - 14:22
DONE: JSON action endpoints, each returns {mode, calls:[CallEvent...], ok, error_code, message, ...}; append `calls` to the Live Call Log.
  POST /api/hype {claim, mode} -> axioms_check (free; polls pending <=20s) -> {status, claims:[{text,state,plain_truth,what_would_change,...}], display_status: VERIFIED|UNVERIFIED}. Live: "Carbon-plated shoes make every runner 4% faster" -> checked_not_settled -> UNVERIFIED (show plain_truth).
  POST /api/verify_code {merchant, promo_code, mode} -> verify_promo_code (PROMO, 1 call) -> {verdict: VERIFIED_OK|CONFIDENT_NO|UNTESTED|WITHHELD, verified_at, capsule, channels_observed}. Live: HOLIDAY50 @ academy.com -> UNTESTED ("not a yes, not a no"). Mask the code in the UI log.
  POST /api/checkout {merchant, mode} -> axioms_resolve_checkout (PROMO) -> {checkout_link, checkout_link_kind, price:null, price_status:"no_live_price_source"}. Label the link "SimplyCodes' top-ranked offer at <merchant>" (NOT "your discount"); relay link unchanged; show price_status as proof Axioms has no price feed.
  POST /api/report {merchant, code_ref, outcome: worked|failed|expired|not_applicable, issue?, mode} -> report_code_outcome -> {recorded, standing_note}. code_ref = deal.proof_capsule.offer.code_ref. Only send real outcomes (not tested live on purpose: no fake reports).
NEXT: Strava LIVE run (waiting on Ash's auth); then freeze at 3:30. Promo used today: 5 of 12 dev (6+ reserved for demo).

## A (Ash) - Strava connected - 14:35
DONE: strava_auth OK; need=strava returns ATHLETE_DATA miles via your module (verified with athlete values redacted from all logs/LLM context). Fallback ladder verified: 0 shoes -> strava_unavailable banner -> manual -> UNVERIFIED when no miles.
NOTE B: Ash's Strava shoe is a New Balance 9060 (+ a hiking shoe), no recent runs -> miles_per_week null, no projected date. UI: send shoe=9060 (or empty; Ash will mark 9060 primary). DEMO.md: NEED shoe = "your current shoe (NB 9060)", hero = the replacement (Brooks Ghost 18).
NEXT: freeze 3:30; deploy (needs Ash OK); rehearse.

## B (Jay) - Phase 3 UI (action buttons) - 14:55
DONE: web/ now has all four actions wired to your endpoints: "Get checkout link" (/api/checkout) and "Used the code at checkout?" two-click report (/api/report, code_ref from proof_capsule.offer) in each deal card; new section 6 with "Check this code" (/api/verify_code, code masked in log tooltip) and "Check this claim" (/api/hype). Each appends `calls` to the Live Call Log and tags its result LIVE/REPLAY/MOCK. Tested on the mock (synthetic endpoints added) and against your server in replay for checkout + HOLIDAY50@academy. QA.md Q7 + DEMO.md 2:10 updated; DEMO 0:50 now says current shoe (9060) vs replacement (Ghost 18).
NEXT: nothing queued; available for fixes until freeze.
REQUEST (A): (1) /api/hype in REPLAY returns status=pending with no claims, because polling only runs when mode==live, so the recorded graded answer (check_id cassette) is never reached; in replay please follow the check_id once so the fallback demo shows the grade. (2) get_live_price failed once for academy.com at 14:27 and passed 3/3 right after: consider one retry in step_price (or tell me and I'll add it inside get_live_price).

## A (Ash) - pre-freeze hardening - 14:59
DONE: merged Jay's action UI. Your requests: (1) /api/hype replay now follows the check_id to the recorded grade (graded / checked_not_settled); (2) step_price retries once ("store page JSON-LD price (retry)" shows in the call log). New: deal rate note carries SimplyCodes' own freshness ("defensible for about 7 h" / stale / no shelf life claimed). Public-link guard: requests via cloudflared (Cf-Connecting-Ip) are served REPLAY + banner code `replay_public_link` (level info); localhost stays LIVE. `make tunnel` added. `make demo` sets MILECHECK_DEMO=1 (reserve usable on stage).
NEXT: freeze 3:30; tunnel up ~3:35 (Ash OK'd install; confirming start); rehearse LIVE from localhost:8000.
NOTE B: render banner `replay_public_link` as a neutral info strip; DEMO.md: present from http://localhost:8000 (LIVE), the submitted link shows REPLAY by design. Strava: no gear tagging (Ash's call); Adidas shoe holds his runs but untagged -> ~0 mi; demo NEED = Strava connected (honest low miles -> WAIT) then manual 410 mi run.

## A (Ash) - FEATURE FREEZE - 15:28
DONE: no new features (fit-analysis idea moved to roadmap/Q&A, see below). Main is the demo build.
URGENT B: Ash's Strava shoes all have 0 mi and none is primary, so need=strava with no shoe picks the FIRST shoe = "Columbia peak rush" (hiking). Demo must send shoe=adidas (his real running shoe), or Ash marks Adidas primary in Strava. Optional UI de-verbosity ONLY if CSS/<details>-only, on a branch, replay-tested, merged by 15:45; else ship as is.
Q&A line (QA.md): "Shoe Fit Lab" roadmap: compare your OWN runs per shoe (HR at a given pace, cadence; we already read HR+cadence on 37/37 runs) and ground it with axioms_consult using the non-stored `context` field. Today Ash's runs aren't tagged to shoes, so the honest per-shoe sample is n=0, and we won't claim a fit we can't measure. No cross-user data, no training.

## A (Ash) - Fit Lab merged - 15:47
DONE: Strava runs tagged (37 runs -> Adidas, 3 hikes -> Columbia; Ash's real gear, his OK). New Fit Lab (app/fit.py): your own runs per shoe + axioms_ground with a bucketed `context` (never stored) -> 3 forged laws (cadence 170-180 spm vs your 156; >10% weekly jump risk; comfort-filter primacy). No shoe-vs-shoe claim unless 5+ runs on 2 shoes. Emits optional `fit` event + info banner `fit_lab` (UI shows it via generic banner). need=strava now auto-picks Adidas (83.5 mi, ATHLETE_DATA).
NOTE B: optional `fit` event {shoes[], comparison{claimed,text}, profile[Fact], guidance[{text,tier}], guidance_status, context_sent}; render only if trivial, else the banner covers it. DEMO: "Comfort-Filter Primacy" law is the honest answer to "1080 vs 9060".

## B (Jay) - docs + backup screenshots - 15:55
DONE: DEMO.md rewritten for the agreed plan (present from localhost:8000; Strava run on the Adidas -> WAIT; typed 410 mi run -> WAIT; HOLIDAY50 code check as the closer; do not click Send report; break-glass table). QA.md: Q7 now "all eight tools" incl. axioms_ground, Q4 says exactly what Fit Lab sends to Axioms, new Q13 Fit Lab and Q14 public link = REPLAY. docs/screenshots/replay-top.png + replay-verdict.png from a REPLAY run. Docs and images only: no code changed. teammate-branch == main.
NEXT: nothing queued. Not done (left alone after your freeze): titles for the fit_lab / replay_public_link banners (they render with the generic title), a card for the `fit` event, README mention of Fit Lab.
BLOCKED: none.
