import json
from datetime import date
from pathlib import Path

from app import verdict as V
from app.models import Fact, Status

ROOT = Path(__file__).resolve().parent.parent
from app.mcp_client import cassette_path
from app.planner import CONSULT_ARGS

CONSULT = cassette_path("truth", "axioms_consult", CONSULT_ARGS)
CODES = cassette_path("deals", "get_merchant_codes", {"merchant": "roadrunnersports.com", "limit": 5})
TODAY = date(2026, 12, 6)


def test_threshold_picks_plateau_not_first_range():
    th = V.threshold_from_consult(json.loads(CONSULT.read_text())["structured"])
    assert (th.low, th.high, th.status) == (250, 500, Status.GROUNDED)


def test_threshold_falls_back_to_labeled_heuristic():
    th = V.threshold_from_consult(None)
    assert th.status == Status.HEURISTIC and (th.low, th.high) == (300, 500)


def test_gendered_variant_offer_does_not_apply_to_generic_shoe():
    offer = {"title": "11% Off Womens Brooks Glycerin Stealthfit", "verified": True, "percent_off": 11}
    assert V.offer_applicability(offer, "Brooks Glycerin 22") == "specific"
    assert V.offer_applicability(offer, "Brooks Glycerin") == "specific"
    assert V.offer_applicability(offer, "Womens Brooks Glycerin Stealthfit") == "names_shoe"


def test_never_picks_unverified_offer_and_keeps_serving_order():
    offers = json.loads(CODES.read_text())["structured"]["offers"]
    o, a = V.pick_offer(offers, "Brooks Ghost 16")
    assert o["verified"] is True and a == "storewide"  # free-shipping storewide, not the yellow 20%
    assert V.offer_rate_text(o) is None  # free shipping: no rate -> no net price


def _need(miles, proj=None):
    th = V.Threshold(low=250, high=500, status=Status.GROUNDED)
    return V.assess_need(miles, th, proj, TODAY, proj is not None)


def test_need_levels():
    assert _need(None).level == "unknown"
    assert _need(120).level == "low"
    assert _need(260).level == "high"
    assert _need(240, date(2026, 12, 15)).level == "high"
    assert _need(100, date(2027, 3, 1)).level == "low"


def _pick(offer, applic="storewide"):
    return V.DealPick("x.com", offer, applic, {"meta": {}})


PRICE = Fact(id="p", label="p", value=140.0, unit="USD", status=Status.PAGE_DATA, source="x.com page")


def test_buy_now_with_storewide_verified_rate_computes_net():
    v = V.decide(_need(300), ["x.com"], _pick({"verified": True, "storewide": True, "percent_off": 10,
                                               "title": "10% off"}), PRICE, {})
    assert v.verdict == "BUY_NOW" and v.net_effective_price.value == 126.0


def test_buy_now_without_price_claims_no_saving():
    v = V.decide(_need(300), ["x.com"], _pick({"verified": True, "storewide": True, "percent_off": 10}), None, {})
    assert v.verdict == "BUY_NOW" and v.net_effective_price is None


def test_specific_offer_means_wait_and_no_net():
    v = V.decide(_need(300), ["x.com"], _pick({"verified": True, "percent_off": 11, "title": "11% off Womens X"},
                                              "specific"), PRICE, {})
    assert v.verdict == "WAIT" and v.net_effective_price is None and v.would_change


def test_low_need_waits_even_with_deal():
    v = V.decide(_need(50), ["x.com"], _pick({"verified": True, "storewide": True, "percent_off": 10}), PRICE, {})
    assert v.verdict == "WAIT" and v.net_effective_price is None


def test_unverified_when_no_merchant_or_no_miles():
    assert V.decide(_need(300), [], None, PRICE, {}).verdict == "UNVERIFIED"
    assert V.decide(_need(None), ["x.com"], None, PRICE, {}).verdict == "UNVERIFIED"


def test_min_spend_blocks_net():
    assert V.net_price(40.0, {"percent_off": 10, "minimum_spend_cents": 5000}) is None
    assert V.net_price(100.0, {"amount_off": 2000}) == 80.0
