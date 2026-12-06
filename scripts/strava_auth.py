"""One-time local Strava OAuth. Owner: B.  Run:  uv run python -m scripts.strava_auth

Run this yourself, on your own machine, for YOUR OWN Strava account only.
Reads STRAVA_CLIENT_ID / STRAVA_CLIENT_SECRET from config.env (via app.settings),
listens on http://localhost:8765/callback, and writes tokens to the git-ignored
.secrets/strava_tokens.json (chmod 600). Tokens are never printed.

In the Strava API settings, "Authorization Callback Domain" must be: localhost
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx

from app import settings
from app.need.strava import TOKEN_URL, TOKENS_PATH

PORT = 8765
REDIRECT_URI = f"http://localhost:{PORT}/callback"
SCOPE = "read,activity:read_all,profile:read_all"
AUTHORIZE_URL = "https://www.strava.com/oauth/authorize"


def main() -> int:
    cid = settings.get("STRAVA_CLIENT_ID") or os.environ.get("STRAVA_CLIENT_ID")
    sec = settings.get("STRAVA_CLIENT_SECRET") or os.environ.get("STRAVA_CLIENT_SECRET")
    if not (cid and sec):
        print("Missing STRAVA_CLIENT_ID / STRAVA_CLIENT_SECRET in config.env")
        return 1

    state = secrets.token_urlsafe(24)
    result: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            url = urllib.parse.urlparse(self.path)
            if url.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
            if q.get("state") != state:
                result["error"] = "state mismatch (possible CSRF); nothing was saved"
            elif q.get("error"):
                result["error"] = f"Strava returned: {q['error']}"
            elif not q.get("code"):
                result["error"] = "no authorization code in callback"
            else:
                result["code"] = q["code"]
                result["scope"] = q.get("scope", "")
            msg = "MileCheck: Strava connected. You can close this tab." if "code" in result \
                else f"MileCheck: Strava authorization failed: {result['error']}"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(msg.encode())

        def log_message(self, *args):  # keep the auth code out of the terminal
            pass

    url = AUTHORIZE_URL + "?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": REDIRECT_URI, "response_type": "code",
        "approval_prompt": "auto", "scope": SCOPE, "state": state,
    })
    server = HTTPServer(("localhost", PORT), Handler)
    print("Opening Strava in your browser. If it does not open, visit:\n" + url)
    webbrowser.open(url)
    while not result:
        server.handle_request()
    server.server_close()

    if "error" in result:
        print("Authorization failed: " + result["error"])
        return 1
    granted = set(result.get("scope", "").split(","))
    missing = [s for s in ("activity:read_all", "profile:read_all") if s not in granted]

    resp = httpx.post(TOKEN_URL, timeout=15, data={
        "client_id": cid, "client_secret": sec, "code": result["code"], "grant_type": "authorization_code",
    })
    if resp.status_code != 200:
        print(f"Token exchange failed (HTTP {resp.status_code})")
        return 1
    body = resp.json()
    tokens = {k: body.get(k) for k in ("access_token", "refresh_token", "expires_at")}
    tokens["athlete_id"] = (body.get("athlete") or {}).get("id")
    TOKENS_PATH.parent.mkdir(parents=True, exist_ok=True)
    TOKENS_PATH.write_text(json.dumps(tokens))
    os.chmod(TOKENS_PATH, 0o600)
    print(f"Authorized as athlete {tokens['athlete_id']}. Tokens saved under .secrets/ (git-ignored).")
    if missing:
        print("WARNING: scopes not granted: " + ", ".join(missing) + " (shoes or private runs may be missing).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
