# CONTRACT v1 (source of truth)

Frozen at 2:00 PM PT. After that, changes need both sides to acknowledge in STATUS.md.

Status enum: VERIFIED (confirmed by an Axioms/SimplyCodes tool) | GROUNDED (sourced from axioms_ground/axioms_consult) | ATHLETE_DATA (Strava, own account) | SELF_REPORTED (typed by the user) | PAGE_DATA (store-page JSON-LD) | HEURISTIC (our default constant) | UNVERIFIED.

Fact = {id, label, value, unit|null, status, source (e.g. "SimplyCodes via verify_promo_code"), as_of (ISO-8601 UTC), note|null}. Pydantic models live in app/models.py.

Endpoint: GET /api/run?product_url=...&need=strava|manual&shoe=...&miles=...&mode=live|replay returns text/event-stream; each message is `event: <name>` + `data: <json>`. B's mock server serves the same shape at /api/run?mock=1. The server also serves web/ statically.

Events (some optional):
- run_started {run_id, mode: LIVE|REPLAY|MOCK, started_at}
- call {call_id, server: truth|deals|strava|page, tool, args_redacted, state: started|ok|error, latency_ms|null, error_code|null, ts, counts_toward_promo_cap}
- budget {promo_used_this_run, promo_budget_this_run, promo_reserved_for_demo, state: ok|low|capped}
- need {source: strava|manual, shoe_name, miles: Fact, miles_per_week: Fact|null, threshold: {low, high, status, consult_text|null}, projected_date: Fact|null}
- merchant {domain, name, rank, trust: Fact|null, notes: [str], dropped: bool, dropped_reason|null}
- deal {merchant_domain, rate: Fact|null, proof_capsule: object|null (as returned, unmodified), reveal_url|null, verified_on|null, attribution: "SimplyCodes"}
- price {merchant_domain, product_url, price: Fact|null, currency|null, availability|null}
- verdict {verdict: BUY_NOW|WAIT|UNVERIFIED, reasons: [str], would_change: [str], net_effective_price: Fact|null, merchant_domain|null}
- unverified {items: [{claim, why}]}
- banner {level: info|warn|error, code, message}  (codes: rate_capped, rate_limited, developer_access_required, merchant_not_found, strava_unavailable, price_unavailable)
- run_finished {run_id, duration_ms}

Python interfaces owned by B (A imports them):
- app/price/jsonld.py: async get_live_price(product_url) -> PagePrice{merchant_domain, product_url, price: float|None, currency|None, availability|None, as_of, ok: bool, error|None}
- app/need/need.py: async get_need(source: "strava"|"manual", shoe=None, miles=None) -> NeedProfile{source, shoe_name, brand|None, model|None, miles: float, miles_per_week_4w: float|None, as_of, ok, error|None}; pure projected_date(miles, miles_per_week, threshold_miles, today) -> date|None
- config/hero.yaml: {shoe_model, retailers: [{name, domain, product_url}]} with exactly 3 retailers, domains derived from the product URLs.
