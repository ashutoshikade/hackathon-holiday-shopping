"""Strava reader for the athlete's OWN shoes and recent runs. Owner: B.

Compliance rules baked into this module:
- Data is read only for the authorized athlete and only returned to the caller
  (their own screen). Nothing is sent anywhere except strava.com.
- Nothing is stored beyond a short local cache (TTL 10 min) under the
  git-ignored .secrets/ folder. No aggregation across users.
- Tokens and athlete data are never logged or printed.

Endpoints used (Strava API v3, shapes per the public swagger):
- GET /athlete                      -> DetailedAthlete.shoes[] (SummaryGear)
- GET /gear/{id}                    -> DetailedGear (brand_name, model_name, distance in meters)
- GET /athlete/activities?after=... -> SummaryActivity[] (last 28 days)
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SECRETS_DIR = REPO_ROOT / ".secrets"
TOKENS_PATH = SECRETS_DIR / "strava_tokens.json"
CACHE_PATH = SECRETS_DIR / "strava_cache.json"

API_BASE = "https://www.strava.com/api/v3"
TOKEN_URL = "https://www.strava.com/oauth/token"
METERS_PER_MILE = 1609.344
RUN_TYPES = {"Run", "TrailRun", "VirtualRun"}
CACHE_TTL_S = 600          # short local cache only
WINDOW_DAYS = 28
MAX_SHORT_RETRY_S = 2.0    # a 429 is retried at most once, and only if the wait is this short
EXPIRY_SKEW_S = 60


class StravaError(Exception):
    """Typed failure. `code` is safe to show; it never contains tokens or athlete data."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


class StravaNotAuthorized(StravaError):
    def __init__(self, message: str = "no Strava tokens; run scripts/strava_auth.py"):
        super().__init__("not_authorized", message)


class StravaRateLimited(StravaError):
    def __init__(self, retry_after_s: float | None):
        super().__init__("rate_limited", "Strava rate limit reached (HTTP 429)")
        self.retry_after_s = retry_after_s


def meters_to_miles(meters: float | int | None) -> float:
    return float(meters or 0) / METERS_PER_MILE


def _creds() -> tuple[str | None, str | None]:
    try:
        from app import settings
        cid, sec = settings.get("STRAVA_CLIENT_ID"), settings.get("STRAVA_CLIENT_SECRET")
    except Exception:
        cid = sec = None
    return cid or os.environ.get("STRAVA_CLIENT_ID"), sec or os.environ.get("STRAVA_CLIENT_SECRET")


def _write_private(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data))
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def _retry_after(resp: httpx.Response) -> float | None:
    raw = resp.headers.get("Retry-After")
    try:
        return max(0.0, float(raw)) if raw is not None else None
    except ValueError:
        return None


class StravaClient:
    """Small async client. base_url / token_url / transport are injectable for tests."""

    def __init__(
        self,
        *,
        tokens_path: Path | None = None,
        cache_path: Path | None = None,
        base_url: str = API_BASE,
        token_url: str = TOKEN_URL,
        transport: httpx.AsyncBaseTransport | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        cache_ttl_s: float = CACHE_TTL_S,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        timeout_s: float = 10.0,
    ):
        self.tokens_path = tokens_path or TOKENS_PATH
        self.cache_path = cache_path or CACHE_PATH
        self.base_url = base_url.rstrip("/")
        self.token_url = token_url
        self.transport = transport
        self.client_id, self.client_secret = client_id, client_secret
        self.cache_ttl_s = cache_ttl_s
        self.now, self.sleep = now, sleep
        self.timeout_s = timeout_s
        self._mem: dict[str, dict[str, Any]] = {}
        self._tokens: dict[str, Any] | None = None

    # ---- tokens ------------------------------------------------------------

    def _load_tokens(self) -> dict[str, Any]:
        if self._tokens is None:
            try:
                self._tokens = json.loads(self.tokens_path.read_text())
            except FileNotFoundError:
                raise StravaNotAuthorized() from None
            except (OSError, ValueError):
                raise StravaNotAuthorized("Strava token file unreadable; re-run scripts/strava_auth.py") from None
            if not self._tokens.get("refresh_token") and not self._tokens.get("access_token"):
                raise StravaNotAuthorized("Strava token file incomplete; re-run scripts/strava_auth.py")
        return self._tokens

    async def _refresh(self, http: httpx.AsyncClient) -> None:
        tok = self._load_tokens()
        cid, sec = self.client_id, self.client_secret
        if not (cid and sec):
            cid, sec = _creds()
        if not (cid and sec and tok.get("refresh_token")):
            raise StravaNotAuthorized("cannot refresh Strava token (missing client credentials or refresh token)")
        resp = await http.post(self.token_url, data={
            "client_id": cid, "client_secret": sec,
            "grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
        })
        if resp.status_code == 429:
            raise StravaRateLimited(_retry_after(resp))
        if resp.status_code != 200:
            raise StravaError("auth_failed", f"Strava token refresh failed (HTTP {resp.status_code})")
        new = resp.json()
        tok.update({k: new[k] for k in ("access_token", "refresh_token", "expires_at") if k in new})
        self._tokens = tok
        _write_private(self.tokens_path, tok)

    async def _access_token(self, http: httpx.AsyncClient) -> str:
        tok = self._load_tokens()
        if not tok.get("access_token") or float(tok.get("expires_at") or 0) <= self.now() + EXPIRY_SKEW_S:
            await self._refresh(http)
            tok = self._load_tokens()
        return tok["access_token"]

    # ---- cache -------------------------------------------------------------

    def _cache_get(self, key: str) -> Any | None:
        now = self.now()
        hit = self._mem.get(key)
        if hit is None:
            try:
                disk = json.loads(self.cache_path.read_text())
                hit = disk.get(key) if isinstance(disk, dict) else None
            except (OSError, ValueError):
                hit = None
        if hit and now - float(hit.get("at", 0)) < self.cache_ttl_s:
            self._mem[key] = hit
            return hit["data"]
        return None

    def _cache_put(self, key: str, data: Any) -> None:
        now = self.now()
        self._mem[key] = {"at": now, "data": data}
        try:
            try:
                disk = json.loads(self.cache_path.read_text())
            except (OSError, ValueError):
                disk = {}
            # expired entries are dropped on every write: nothing outlives the TTL
            disk = {k: v for k, v in disk.items()
                    if isinstance(v, dict) and now - float(v.get("at", 0)) < self.cache_ttl_s}
            disk[key] = self._mem[key]
            _write_private(self.cache_path, disk)
        except OSError:
            pass  # cache is best-effort

    # ---- HTTP --------------------------------------------------------------

    async def _get(self, http: httpx.AsyncClient, path: str, params: dict[str, Any] | None = None) -> Any:
        key = path + "?" + "&".join(f"{k}={v}" for k, v in sorted((params or {}).items()))
        cached = self._cache_get(key)
        if cached is not None:
            return cached
        retried_429 = refreshed = False
        while True:
            token = await self._access_token(http)
            resp = await http.get(self.base_url + path, params=params,
                                  headers={"Authorization": f"Bearer {token}"})
            if resp.status_code == 429:
                wait = _retry_after(resp)
                if not retried_429 and wait is not None and wait <= MAX_SHORT_RETRY_S:
                    retried_429 = True
                    await self.sleep(wait)
                    continue
                raise StravaRateLimited(wait)
            if resp.status_code == 401 and not refreshed:
                refreshed = True
                await self._refresh(http)
                continue
            if resp.status_code == 401:
                raise StravaNotAuthorized("Strava rejected the token; re-run scripts/strava_auth.py")
            if resp.status_code != 200:
                raise StravaError("http_error", f"Strava returned HTTP {resp.status_code} for {path.split('/')[1]}")
            data = resp.json()
            self._cache_put(key, data)
            return data

    # ---- public ------------------------------------------------------------

    async def fetch_need(self, shoe: str | None = None) -> dict[str, Any]:
        """Return {shoe_name, brand, model, miles, miles_per_week_4w} for one of the athlete's shoes.

        Shoe choice: name contains `shoe` (case-insensitive) if given; else the
        primary shoe; else the highest-mileage non-retired shoe.

        Weekly miles: runs (Run/TrailRun/VirtualRun) from the last 28 days, summed
        and divided by 4. A run tagged with a DIFFERENT gear_id is excluded; a run
        tagged with this shoe, or with no gear_id at all, is included. So the pace
        is "miles going onto this shoe", erring toward counting untagged runs.
        """
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=self.timeout_s) as http:
                athlete = await self._get(http, "/athlete")
                chosen = pick_shoe(athlete.get("shoes") or [], shoe)
                if chosen is None:
                    raise StravaError("no_shoes", "no shoes found on the Strava profile"
                                      + (f" matching '{shoe}'" if shoe else ""))
                gear = await self._get(http, f"/gear/{chosen['id']}")
                # midnight-UTC boundary keeps the cache key stable within a day
                today = datetime.fromtimestamp(self.now(), tz=timezone.utc).replace(
                    hour=0, minute=0, second=0, microsecond=0)
                after = int((today - timedelta(days=WINDOW_DAYS)).timestamp())
                acts = await self._get(http, "/athlete/activities", {"after": after, "per_page": 200})
        except httpx.HTTPError as e:
            raise StravaError("network_error", f"could not reach Strava ({type(e).__name__})") from None

        meters = gear.get("distance")
        if meters is None:
            meters = chosen.get("distance")
        name = gear.get("name") or chosen.get("name") or "Strava shoe"
        return {
            "shoe_name": name,
            "brand": gear.get("brand_name") or None,
            "model": gear.get("model_name") or None,
            "miles": round(meters_to_miles(meters), 1),
            "miles_per_week_4w": weekly_miles(acts if isinstance(acts, list) else [], chosen["id"]),
        }


def pick_shoe(shoes: list[dict[str, Any]], wanted: str | None) -> dict[str, Any] | None:
    shoes = [s for s in shoes if s.get("id")]
    if wanted and wanted.strip():
        w = wanted.strip().lower()
        hits = [s for s in shoes if w in str(s.get("name") or "").lower()]
        if not hits:
            return None  # asked for a specific shoe we cannot find: do not substitute another
        shoes = hits
    for s in shoes:
        if s.get("primary"):
            return s
    active = [s for s in shoes if not s.get("retired")]
    return max(active, key=lambda s: float(s.get("distance") or 0), default=None)


def weekly_miles(activities: list[dict[str, Any]], gear_id: str) -> float:
    meters = 0.0
    for a in activities:
        if not ({a.get("type"), a.get("sport_type")} & RUN_TYPES):
            continue
        gid = a.get("gear_id")
        if gid and gid != gear_id:
            continue
        meters += float(a.get("distance") or 0)
    return round(meters_to_miles(meters) / (WINDOW_DAYS / 7), 1)
