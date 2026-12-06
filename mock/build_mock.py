"""Builds the SYNTHETIC mock streams (mock/mock_run.jsonl, mock/mock_edge.jsonl). Owner: B.

Everything here is made up for UI development: fake stores on .example domains, fake
rates, fake prices. It is never used in the demo; the UI shows a MOCK badge for it.
Run: uv run python -m mock.build_mock
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent
NOW = "__NOW__"  # replaced with the current UTC time at replay
SRC = "MOCK (synthetic)"
_n = 0


def fact(id, label, value, status, unit=None, source=SRC, note=None):
    return {"id": id, "label": label, "value": value, "unit": unit, "status": status,
            "source": source, "as_of": NOW, "note": note}


def call(lines, server, tool, args, latency, cap=False, error=None):
    global _n
    _n += 1
    base = {"call_id": f"mock-{_n}", "server": server, "tool": tool, "args_redacted": args,
            "ts": NOW, "counts_toward_promo_cap": cap}
    lines.append((150, "call", {**base, "state": "started", "latency_ms": None, "error_code": None}))
    lines.append((latency, "call", {**base, "state": "error" if error else "ok", "latency_ms": latency,
                                    "error_code": error}))


def budget(used, state="ok"):
    return {"promo_used_this_run": used, "promo_budget_this_run": 3, "promo_reserved_for_demo": 6, "state": state}


STORES = [("Mock Run Shop", "mock-runshop.example"), ("Mock Shoe Barn", "mock-shoebarn.example"),
          ("Mock Brand Store", "mock-brand.example")]
URL = "https://{}/p/mock-shoe-9"
THRESHOLD = {"low": 300, "high": 500, "status": "GROUNDED",
             "consult_text": "MOCK consult text: running shoes are commonly replaced between 300 and 500 miles."}


def happy():
    L = [(100, "run_started", {"run_id": "mock0001", "mode": "MOCK", "started_at": NOW}),
         (100, "budget", budget(0))]
    call(L, "truth", "axioms_consult", {"question": "running shoe replacement mileage"}, 900)
    call(L, "strava", "GET /athlete", {}, 300)
    call(L, "strava", "GET /gear/{id}", {"id": "g_mock"}, 250)
    call(L, "strava", "GET /athlete/activities", {"after": "28 days ago"}, 400)
    L.append((200, "need", {
        "source": "strava", "shoe_name": "Mock Shoe 8",
        "miles": fact("shoe_miles", "Miles on shoe", 412.6, "ATHLETE_DATA", "mi", "MOCK Strava (synthetic)"),
        "miles_per_week": fact("miles_per_week", "Weekly miles (4-week avg)", 21.5, "ATHLETE_DATA", "mi/wk", "MOCK Strava (synthetic)"),
        "threshold": THRESHOLD,
        "projected_date": fact("projected_date", "Reaches 300 mi", "2026-12-06", "ATHLETE_DATA", None,
                               "MOCK Strava (synthetic) + Axioms consult threshold",
                               "Already inside the replacement range."),
    }))
    for name, dom in STORES:
        call(L, "deals", "get_merchant_verification", {"merchant": dom}, 700)
    L.append((150, "merchant", {"domain": STORES[0][1], "name": STORES[0][0], "rank": 1,
              "trust": fact("trust:a", "SimplyCodes verification", "VERIFIED_OK: 3 working codes / 19 tests", "VERIFIED",
                            None, "MOCK SimplyCodes via get_merchant_verification"),
              "notes": [], "dropped": False, "dropped_reason": None}))
    L.append((150, "merchant", {"domain": STORES[1][1], "name": STORES[1][0], "rank": 2,
              "trust": fact("trust:b", "SimplyCodes verification", "VERIFIED_OK: 1 working codes / 7 tests", "VERIFIED",
                            None, "MOCK SimplyCodes via get_merchant_verification"),
              "notes": ["SimplyCodes marks this record stale: treat as dated."], "dropped": False, "dropped_reason": None}))
    L.append((150, "merchant", {"domain": STORES[2][1], "name": STORES[2][0], "rank": 3,
              "trust": fact("trust:c", "SimplyCodes verification", "CONFIDENT_NO: 0 working codes / 12 tests", "VERIFIED",
                            None, "MOCK SimplyCodes via get_merchant_verification"),
              "notes": ["No working codes on record: skipped promo lookup (saves cap)."], "dropped": False, "dropped_reason": None}))
    call(L, "deals", "get_merchant_codes", {"merchant": STORES[0][1], "limit": 5}, 2100, cap=True)
    L.append((100, "budget", budget(1)))
    offer = {"code_ref": "mock-000", "title": "MOCK 10% Off Sitewide at Mock Run Shop", "offer_type": "CODE",
             "percent_off": 10, "status": "green", "verified": True, "success_rate": 0.84, "attempts": 19,
             "recent_success": 5, "days_since_last_success": 1.2, "last_verified_at": NOW,
             "reveal_url": "https://example.com/mock-reveal"}
    L.append((200, "deal", {"merchant_domain": STORES[0][1],
              "rate": fact("rate:a", offer["title"], "10% off", "VERIFIED", None, "MOCK SimplyCodes via get_merchant_codes",
                           "Applies to: storewide. Success rate 0.84 over 19 attempts."),
              "proof_capsule": {"capsule": "MOCK capsule: SimplyCodes lists 3 codes as working, 2 with a recorded checkout success.",
                                "meta": {"verified_at": NOW, "freshness": "measured", "source": "mock"},
                                "offer": offer},
              "reveal_url": offer["reveal_url"], "verified_on": NOW, "attribution": "SimplyCodes"}))
    for (name, dom), price in zip(STORES, (139.95, 149.99, None)):
        call(L, "page", "get_live_price", {"url": URL.format(dom)}, 800, error=None if price else "no_offer_price")
        L.append((100, "price", {"merchant_domain": dom, "product_url": URL.format(dom),
                  "price": fact(f"price:{dom}", f"Price at {name}", price, "PAGE_DATA", "USD",
                                f"MOCK {dom} product page (JSON-LD)") if price else None,
                  "currency": "USD" if price else None, "availability": "InStock" if price else None}))
    L.append((100, "banner", {"level": "warn", "code": "price_unavailable",
              "message": "Live store price unavailable for at least one retailer; no price is shown for it."}))
    L.append((400, "verdict", {"verdict": "BUY_NOW",
              "reasons": ["Your shoe is at 412.6 mi, inside the 300 to 500 mi replacement range.",
                          "Mock Run Shop has a storewide code with a recorded checkout success.",
                          "Store page price read just now: $139.95."],
              "would_change": ["If the code fails at checkout, the net price goes back to $139.95.",
                               "If your mileage were under 300 mi we would say WAIT."],
              "net_effective_price": fact("net_price", "Net effective price", 125.96, "HEURISTIC", "USD",
                                          "MOCK page price x verified rate",
                                          "Page price minus the verified 10% code. Tax and shipping not included."),
              "merchant_domain": STORES[0][1]}))
    L.append((150, "unverified", {"items": [
        {"claim": "Price at Mock Brand Store", "why": "Store-page price not read (no_offer_price)."},
        {"claim": "Tax and shipping", "why": "Not on the product page; not included in the net price."},
        {"claim": "\"MOCK 15% off one item\" at Mock Shoe Barn", "why": "SimplyCodes status yellow, no recorded checkout success."}]}))
    L.append((100, "budget", budget(1)))
    L.append((100, "run_finished", {"run_id": "mock0001", "duration_ms": 9200}))
    return L


def edge():
    """Honest-failure states: Strava down, promo cap hit, store unknown, no price."""
    L = [(100, "run_started", {"run_id": "mock0002", "mode": "MOCK", "started_at": NOW}),
         (100, "budget", budget(0, "low"))]
    call(L, "truth", "axioms_consult", {"question": "running shoe replacement mileage"}, 900, error="rate_limited")
    L.append((100, "banner", {"level": "warn", "code": "rate_limited", "message": "Axioms truth server asked us to slow down; using our labeled default range."}))
    call(L, "strava", "GET /athlete", {}, 300, error="strava_unavailable")
    L.append((100, "banner", {"level": "warn", "code": "strava_unavailable", "message": "Strava unavailable (no tokens); using manual entry."}))
    L.append((200, "need", {"source": "manual", "shoe_name": "Mock Shoe 8",
              "miles": fact("shoe_miles", "Miles on shoe", 180, "SELF_REPORTED", "mi", "typed by you"),
              "miles_per_week": None,
              "threshold": {"low": 300, "high": 500, "status": "HEURISTIC", "consult_text": None},
              "projected_date": None}))
    call(L, "deals", "get_merchant_verification", {"merchant": STORES[0][1]}, 700)
    call(L, "deals", "get_merchant_verification", {"merchant": "mock-unknown.example"}, 600, error="merchant_not_found")
    L.append((150, "merchant", {"domain": STORES[0][1], "name": STORES[0][0], "rank": 1,
              "trust": fact("trust:a", "SimplyCodes verification", "VERIFIED_OK: 3 working codes / 19 tests", "VERIFIED",
                            None, "MOCK SimplyCodes via get_merchant_verification"), "notes": [], "dropped": False, "dropped_reason": None}))
    L.append((150, "merchant", {"domain": "mock-unknown.example", "name": "Mock Unknown Store", "rank": 2, "trust": None,
              "notes": [], "dropped": True, "dropped_reason": "SimplyCodes has no record of this store."}))
    L.append((100, "banner", {"level": "info", "code": "merchant_not_found", "message": "SimplyCodes has no record for mock-unknown.example; it is dropped, not guessed."}))
    call(L, "deals", "get_merchant_codes", {"merchant": STORES[0][1], "limit": 5}, 500, cap=True, error="rate_capped")
    L.append((100, "budget", budget(3, "capped")))
    L.append((100, "banner", {"level": "error", "code": "rate_capped", "message": "SimplyCodes daily promo cap reached; no deals claimed."}))
    call(L, "page", "get_live_price", {"url": URL.format(STORES[0][1])}, 800, error="http_403")
    L.append((100, "price", {"merchant_domain": STORES[0][1], "product_url": URL.format(STORES[0][1]), "price": None, "currency": None, "availability": None}))
    L.append((100, "banner", {"level": "warn", "code": "price_unavailable", "message": "Live store price unavailable for at least one retailer; no price is shown for it."}))
    L.append((100, "banner", {"level": "error", "code": "some_new_code", "message": "Unknown banner codes render generically."}))
    L.append((400, "verdict", {"verdict": "WAIT",
              "reasons": ["You typed 180 mi; the replacement range starts at 300 mi.", "No deal could be verified in this run."],
              "would_change": ["Reaching about 300 mi.", "A verified working code once the promo cap resets."],
              "net_effective_price": None, "merchant_domain": None}))
    L.append((150, "unverified", {"items": [
        {"claim": "Shoe replacement mileage range", "why": "axioms_consult failed (rate_limited); using our labeled default 300-500 mi."},
        {"claim": "Deals at Mock Run Shop", "why": "Not looked up: promo budget (rate_capped)."},
        {"claim": "Price at Mock Run Shop", "why": "Store-page price not read (http_403: store blocked a non-browser client)."}]}))
    L.append((100, "run_finished", {"run_id": "mock0002", "duration_ms": 6100}))
    return L


def write(name, lines):
    with open(HERE / name, "w") as f:
        for delay, event, data in lines:
            f.write(json.dumps({"delay_ms": delay, "event": event, "data": data}) + "\n")


if __name__ == "__main__":
    write("mock_run.jsonl", happy())
    write("mock_edge.jsonl", edge())
    print("wrote mock_run.jsonl, mock_edge.jsonl (SYNTHETIC)")
