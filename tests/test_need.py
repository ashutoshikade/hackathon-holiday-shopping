"""Need module tests. All Strava payloads are SYNTHETIC fixtures (tests/fixtures/strava/),
shaped like Strava's public swagger. No network, no real athlete, no real tokens."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from app.need import strava
from app.need.need import NeedProfile, get_need, projected_date

FX = Path(__file__).parent / "fixtures" / "strava"
ATHLETE = json.loads((FX / "athlete.json").read_text())
GEAR = json.loads((FX / "gear.json").read_text())
ACTIVITIES = json.loads((FX / "activities.json").read_text())["activities"]
NOW = 1_796_600_000.0  # fixed fake clock


class FakeStrava:
    """httpx.MockTransport handler that records calls."""

    def __init__(self, *, rate_limit: list[httpx.Response] | None = None, valid_token: str = "fake-access"):
        self.calls: list[str] = []
        self.refreshes = 0
        self.rate_limit = rate_limit or []
        self.valid_token = valid_token

    def __call__(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        self.calls.append(path)
        if path == "/oauth/token":
            self.refreshes += 1
            body = dict(p.split("=") for p in req.content.decode().split("&"))
            assert body["grant_type"] == "refresh_token"
            return httpx.Response(200, json={"access_token": "fake-access-2", "refresh_token": "fake-refresh-2",
                                             "expires_at": int(NOW) + 21600})
        if self.rate_limit:
            return self.rate_limit.pop(0)
        if req.headers.get("Authorization") not in (f"Bearer {self.valid_token}", "Bearer fake-access-2"):
            return httpx.Response(401, json={"message": "Authorization Error"})
        if path == "/api/v3/athlete":
            return httpx.Response(200, json=ATHLETE)
        if path.startswith("/api/v3/gear/"):
            return httpx.Response(200, json=GEAR if path.endswith("g900001") else
                                  {"id": "g900002", "name": "Trail Beaters", "distance": 160934.4,
                                   "brand_name": "", "model_name": ""})
        if path == "/api/v3/athlete/activities":
            assert req.url.params["per_page"] == "200" and int(req.url.params["after"]) < NOW
            return httpx.Response(200, json=ACTIVITIES)
        return httpx.Response(404)


def make_client(tmp_path, fake, *, tokens: dict | None = "default", sleeps: list | None = None, now=NOW):
    tp = tmp_path / "strava_tokens.json"
    if tokens == "default":
        tokens = {"access_token": "fake-access", "refresh_token": "fake-refresh", "expires_at": int(NOW) + 3600}
    if tokens is not None:
        tp.write_text(json.dumps(tokens))

    async def fake_sleep(s):
        (sleeps if sleeps is not None else []).append(s)

    return strava.StravaClient(tokens_path=tp, cache_path=tmp_path / "strava_cache.json",
                               transport=httpx.MockTransport(fake), client_id="cid", client_secret="csecret",
                               now=lambda: now, sleep=fake_sleep)


# ---- Strava path -----------------------------------------------------------

async def test_strava_gear_miles_and_weekly(tmp_path):
    prof = await get_need("strava", client=make_client(tmp_path, FakeStrava()))
    assert isinstance(prof, NeedProfile) and prof.ok and prof.error is None
    assert prof.source == "strava"
    assert prof.shoe_name == "Brooks Ghost 16" and prof.brand == "Brooks" and prof.model == "Ghost 16"
    assert prof.miles == pytest.approx(400.0)          # 643737.6 m / 1609.344
    assert prof.miles_per_week_4w == pytest.approx(10.0)  # 40 mi on this shoe (incl. untagged) / 4
    assert prof.as_of.endswith("Z")


async def test_strava_shoe_selection(tmp_path):
    prof = await get_need("strava", shoe="trail beat", client=make_client(tmp_path, FakeStrava()))
    assert prof.ok and prof.shoe_name == "Trail Beaters" and prof.brand is None
    assert prof.miles == pytest.approx(100.0)
    assert prof.miles_per_week_4w == pytest.approx(3.75, abs=0.06)  # 10 mi tagged + 5 mi untagged = 15 / 4, 1 dp

    missing = await get_need("strava", shoe="Vaporfly", client=make_client(tmp_path, FakeStrava()))
    assert not missing.ok and missing.error.startswith("strava_unavailable") and "no shoes" in missing.error


def test_pick_shoe_fallbacks():
    shoes = [{"id": "a", "name": "A", "distance": 5, "retired": False},
             {"id": "b", "name": "B", "distance": 9, "retired": False},
             {"id": "c", "name": "C", "distance": 99, "retired": True}]
    assert strava.pick_shoe(shoes, None)["id"] == "b"       # no primary: highest-mileage non-retired
    assert strava.pick_shoe(shoes + [{"id": "p", "name": "P", "primary": True}], None)["id"] == "p"
    assert strava.pick_shoe([], None) is None


async def test_token_refresh_when_expired(tmp_path):
    fake = FakeStrava()
    c = make_client(tmp_path, fake, tokens={"access_token": "stale", "refresh_token": "fake-refresh",
                                           "expires_at": int(NOW) - 10})
    prof = await get_need("strava", client=c)
    assert prof.ok and fake.refreshes == 1 and fake.calls[0] == "/oauth/token"
    saved = json.loads((tmp_path / "strava_tokens.json").read_text())
    assert saved["access_token"] == "fake-access-2" and saved["refresh_token"] == "fake-refresh-2"


async def test_refresh_on_401(tmp_path):
    fake = FakeStrava(valid_token="something-else")  # unexpired-looking token is rejected once
    prof = await get_need("strava", client=make_client(tmp_path, fake))
    assert prof.ok and fake.refreshes == 1


async def test_429_long_wait_fails_honestly(tmp_path):
    sleeps: list = []
    fake = FakeStrava(rate_limit=[httpx.Response(429, headers={"Retry-After": "900"})])
    prof = await get_need("strava", client=make_client(tmp_path, fake, sleeps=sleeps))
    assert not prof.ok and "rate limit" in prof.error.lower() and "900" in prof.error
    assert sleeps == [] and fake.calls == ["/api/v3/athlete"]  # no hot retry loop


async def test_429_without_header_fails(tmp_path):
    fake = FakeStrava(rate_limit=[httpx.Response(429)])
    c = make_client(tmp_path, fake)
    with pytest.raises(strava.StravaRateLimited) as ei:
        await c.fetch_need()
    assert ei.value.retry_after_s is None and len(fake.calls) == 1


async def test_429_short_wait_retries_once(tmp_path):
    sleeps: list = []
    fake = FakeStrava(rate_limit=[httpx.Response(429, headers={"Retry-After": "1"})])
    prof = await get_need("strava", client=make_client(tmp_path, fake, sleeps=sleeps))
    assert prof.ok and sleeps == [1.0]

    sleeps2: list = []
    fake2 = FakeStrava(rate_limit=[httpx.Response(429, headers={"Retry-After": "1"})] * 2)
    (tmp_path / "x").mkdir()
    prof2 = await get_need("strava", client=make_client(tmp_path / "x", fake2, sleeps=sleeps2))
    assert not prof2.ok and sleeps2 == [1.0]  # second 429 is not retried


async def test_missing_tokens(tmp_path):
    fake = FakeStrava()
    prof = await get_need("strava", client=make_client(tmp_path, fake, tokens=None))
    assert not prof.ok and prof.source == "strava"
    assert prof.error.startswith("strava_unavailable") and "strava_auth" in prof.error
    assert fake.calls == []  # never hit the network without tokens


async def test_network_error_never_raises(tmp_path):
    def boom(req):
        raise httpx.ConnectError("synthetic outage")
    prof = await get_need("strava", client=make_client(tmp_path, boom))
    assert not prof.ok and "could not reach Strava" in prof.error


async def test_cache_short_ttl(tmp_path):
    fake = FakeStrava()
    await make_client(tmp_path, fake).fetch_need()
    n = len(fake.calls)
    assert n == 3
    await make_client(tmp_path, fake).fetch_need()               # fresh client, disk cache hit
    assert len(fake.calls) == n
    await make_client(tmp_path, fake, now=NOW + 601).fetch_need()  # past TTL: refetch
    assert len(fake.calls) == 2 * n
    assert oct((tmp_path / "strava_cache.json").stat().st_mode & 0o777) == "0o600"


def test_error_text_has_no_token(tmp_path):
    e = strava.StravaRateLimited(30)
    assert "fake-access" not in str(e) and e.code == "rate_limited"


# ---- manual path -----------------------------------------------------------

async def test_manual_ok():
    prof = await get_need("manual", shoe="Brooks Ghost 16", miles=412)
    assert prof.ok and prof.source == "manual" and prof.shoe_name == "Brooks Ghost 16"
    assert prof.miles == 412.0 and prof.miles_per_week_4w is None and prof.brand is None
    assert (await get_need("manual", shoe="Ghost", miles="388.5")).miles == 388.5  # query-string miles


@pytest.mark.parametrize("shoe,miles", [(None, 100), ("", 100), ("Ghost", None), ("Ghost", ""),
                                         ("Ghost", "lots"), ("Ghost", -5), ("Ghost", float("nan"))])
async def test_manual_rejects_bad_input(shoe, miles):
    prof = await get_need("manual", shoe=shoe, miles=miles)
    assert not prof.ok and prof.error


async def test_unknown_source():
    assert not (await get_need("garmin", shoe="x", miles=1)).ok


# ---- projected_date --------------------------------------------------------

def test_projected_date():
    today = date(2026, 12, 6)
    assert projected_date(200, 25, 300, today) == date(2027, 1, 3)   # 100 mi / 25 = 4 weeks
    assert projected_date(290, 20, 300, today) == date(2026, 12, 10)  # 3.5 days -> ceil 4
    assert projected_date(300, 20, 300, today) == today               # at threshold
    assert projected_date(450, None, 300, today) == today             # past it, pace irrelevant
    assert projected_date(100, None, 300, today) is None
    assert projected_date(100, 0, 300, today) is None
    assert projected_date(100, -3, 300, today) is None
