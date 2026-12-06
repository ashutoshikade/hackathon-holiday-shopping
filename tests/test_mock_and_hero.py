"""Contract checks for B's static assets: mock streams validate against A's models,
hero.yaml has exactly 3 retailers with URL-derived domains, web/hero.json is in sync."""
import json
from pathlib import Path
from urllib.parse import urlparse

import pytest
import yaml

from app import models as M

ROOT = Path(__file__).resolve().parent.parent
MODELS = {"run_started": M.RunStarted, "call": M.CallEvent, "budget": M.BudgetEvent, "need": M.NeedEvent,
          "merchant": M.MerchantEvent, "deal": M.DealEvent, "price": M.PriceEvent, "verdict": M.VerdictEvent,
          "unverified": M.UnverifiedEvent, "run_finished": M.RunFinished}


@pytest.mark.parametrize("name", ["mock_run.jsonl", "mock_edge.jsonl"])
def test_mock_stream_matches_contract(name):
    rows = [json.loads(l) for l in (ROOT / "mock" / name).read_text().splitlines() if l.strip()]
    assert rows[0]["event"] == "run_started" and rows[0]["data"]["mode"] == "MOCK"
    assert rows[-1]["event"] == "run_finished"
    for r in rows:
        if r["event"] == "banner":  # codes are open-ended (UI renders unknown ones generically)
            assert {"level", "code", "message"} <= set(r["data"])
            continue
        MODELS[r["event"]].model_validate(r["data"])
    assert "example" in json.dumps(rows) and "MOCK" in json.dumps(rows)  # visibly synthetic


def test_hero_yaml():
    hero = yaml.safe_load((ROOT / "config" / "hero.yaml").read_text())
    assert hero["shoe_model"] and len(hero["retailers"]) == 3
    for r in hero["retailers"]:
        host = urlparse(r["product_url"]).hostname
        assert r["name"] and host.removeprefix("www.") == r["domain"]
    assert json.loads((ROOT / "web" / "hero.json").read_text()) == hero
