"""Spotify Web API client: search, and start playback on this Mac's Spotify app.

Why the Web API: the desktop app's AppleScript can play a song only if it's given the
song's ID, and it ignores Liked Songs entirely. The Web API can look up IDs and start
any song, album, playlist, artist or Liked Songs. Since February 2026 it requires the
developer app's owner to have Spotify Premium.

Sign-in (once): `uv run tommy --spotify-login`. It uses the OAuth "authorization code
with PKCE" flow, made for apps on your own machine: no client secret. You approve in
the browser, Spotify redirects to a one-shot server on 127.0.0.1, and the long-lived
refresh token goes into the macOS Keychain. Access tokens (1 hour) live in memory only.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import logging
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from typing import Any

from tommy.secrets import get_secret, set_secret

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
REDIRECT_PORT = 8765
REDIRECT_URI = f"http://127.0.0.1:{REDIRECT_PORT}/callback"
SCOPES = "user-read-playback-state user-modify-playback-state user-library-read"

CLIENT_ID_KEY = "spotify_client_id"
REFRESH_TOKEN_KEY = "spotify_refresh_token"


class SpotifyError(Exception):
    def __init__(self, status: int, message: str, reason: str = "") -> None:
        super().__init__(f"{status} {message}")
        self.status = status
        self.message = message
        self.reason = reason


def _post_form(url: str, form: dict[str, str]) -> dict[str, Any]:
    data = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return dict(json.load(resp))
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise SpotifyError(e.code, body) from e


# ----------------------------------------------------------------------------- sign-in


def login(client_id: str, timeout_s: float = 300) -> None:
    """Open the browser, wait for approval, store the refresh token in the Keychain."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    state = secrets.token_urlsafe(16)
    result: dict[str, str] = {}
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result.update({k: v[0] for k, v in query.items()})
            ok = "code" in result and result.get("state") == state
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Tommy is connected to Spotify. You can close this tab." if ok else (
                "Spotify sign-in failed. Check the terminal.")  # fmt: skip
            self.wfile.write(f"<p style='font:20px sans-serif'>{msg}</p>".encode())
            done.set()

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", REDIRECT_PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    params = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "code_challenge_method": "S256",
        "code_challenge": challenge.decode().rstrip("="),
        "scope": SCOPES,
        "state": state,
    }
    url = f"{AUTH_URL}?{urllib.parse.urlencode(params)}"
    print("Opening Spotify in your browser to approve Tommy…")
    print(f"If it doesn't open, visit:\n{url}\n")
    webbrowser.open(url)
    try:
        if not done.wait(timeout_s):
            raise SystemExit("Timed out waiting for Spotify approval.")
    finally:
        server.shutdown()
    if result.get("state") != state:
        raise SystemExit("Spotify sign-in failed: state mismatch (try again).")
    if "code" not in result:
        raise SystemExit(f"Spotify sign-in failed: {result.get('error', 'no code returned')}")

    tokens = _post_form(TOKEN_URL, {
        "grant_type": "authorization_code",
        "code": result["code"],
        "redirect_uri": REDIRECT_URI,
        "client_id": client_id,
        "code_verifier": verifier,
    })  # fmt: skip
    set_secret(REFRESH_TOKEN_KEY, str(tokens["refresh_token"]))
    print("Connected. Tommy can now play anything on Spotify.")


# ----------------------------------------------------------------------------- API client


# Versions people rarely mean unless they say so.
_VARIANTS = ("remix", "slowed", "reverb", "sped up", "karaoke", "instrumental", "cover",
             "acoustic", "live", "8d", "lofi", "nightcore", "edit")  # fmt: skip


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def best_match(items: list[dict[str, Any]], query: str) -> dict[str, Any] | None:
    """The result whose name matches what was asked for; Spotify's own order breaks ties.

    "track:x artist:y" style queries are read as their words. A remix, cover or slowed
    version only wins if the query asks for one.
    """
    if not items:
        return None
    asked = _plain(re.sub(r"\b(?:track|artist|album):", " ", query))
    words = set(asked.split())

    def score(item: dict[str, Any]) -> int:
        name = _plain(str(item.get("name", "")))
        main = _plain(re.split(r" - |\(", str(item.get("name", "")))[0])
        artists = _plain(" ".join(str(a.get("name", "")) for a in item.get("artists") or []))
        points = 0
        if main and (main == asked or asked.startswith(main + " ") or asked.endswith(" " + main)):
            points += 4  # "blinding lights", or "blinding lights the weeknd"
        elif words and words <= set(f"{name} {artists}".split()):
            points += 2
        if any(v in name and v not in asked for v in _VARIANTS):
            points -= 3
        return points

    return max(enumerate(items), key=lambda pair: (score(pair[1]), -pair[0]))[1]


class SpotifyAPI:
    """Blocking client; call it from a worker thread (asyncio.to_thread)."""

    def __init__(self) -> None:
        self._token: str | None = None
        self._expires = 0.0
        self._user_id: str | None = None

    @staticmethod
    def configured() -> bool:
        return bool(get_secret(CLIENT_ID_KEY) and get_secret(REFRESH_TOKEN_KEY))

    def _access_token(self, force: bool = False) -> str:
        if self._token and not force and time.time() < self._expires - 60:
            return self._token
        client_id, refresh = get_secret(CLIENT_ID_KEY), get_secret(REFRESH_TOKEN_KEY)
        if not client_id or not refresh:
            raise SpotifyError(401, "not signed in")
        tokens = _post_form(TOKEN_URL, {
            "grant_type": "refresh_token", "refresh_token": refresh, "client_id": client_id,
        })  # fmt: skip
        if tokens.get("refresh_token") and tokens["refresh_token"] != refresh:
            set_secret(REFRESH_TOKEN_KEY, str(tokens["refresh_token"]))  # Spotify rotates it
        self._token = str(tokens["access_token"])
        self._expires = time.time() + float(tokens.get("expires_in", 3600))
        return self._token

    def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{API}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        for attempt in range(2):
            req = urllib.request.Request(url, method=method)
            req.add_header("Authorization", f"Bearer {self._access_token(force=attempt > 0)}")
            data = None
            if body is not None:
                data = json.dumps(body).encode()
                req.add_header("Content-Type", "application/json")
            elif method in ("PUT", "POST"):
                data = b""
            try:
                with urllib.request.urlopen(req, data=data, timeout=10) as resp:
                    raw = resp.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                if e.code == 401 and attempt == 0:
                    continue  # access token expired early; refresh and retry once
                raw_err = e.read().decode(errors="replace")
                try:
                    err = json.loads(raw_err).get("error", {})
                except ValueError:
                    err = {}
                raise SpotifyError(
                    e.code, str(err.get("message") or raw_err), str(err.get("reason") or "")
                ) from e
        raise SpotifyError(401, "unauthorized")

    # ------------------------------------------------------------------ helpers

    def search(self, query: str, kind: str) -> dict[str, Any] | None:
        # Ten results, not one: with limit=1 Spotify ranks differently, and "blinding
        # lights" came back as Starboy. The best match by name is chosen here instead.
        res = self.request("GET", "/search", {"q": query, "type": kind, "limit": 10})
        items = [i for i in (res or {}).get(f"{kind}s", {}).get("items") or [] if i]
        return best_match(items, query)

    def user_id(self) -> str:
        if self._user_id is None:
            self._user_id = str(self.request("GET", "/me")["id"])
        return self._user_id

    def computer_device(self) -> str | None:
        """This Mac's Spotify app, if it's running and signed in."""
        devices = (self.request("GET", "/me/player/devices") or {}).get("devices") or []
        computers = [d for d in devices if d.get("type") == "Computer"]
        pick = next((d for d in computers if d.get("is_active")), None) or (
            computers[0] if computers else None)  # fmt: skip
        return str(pick["id"]) if pick else None

    def play(
        self,
        device_id: str,
        *,
        uris: list[str] | None = None,
        context_uri: str | None = None,
        shuffle: bool | None = None,
    ) -> None:
        if shuffle is not None:
            self.request("PUT", "/me/player/shuffle",
                         {"state": str(shuffle).lower(), "device_id": device_id})  # fmt: skip
        body: dict[str, Any] = {}
        if uris:
            body["uris"] = uris
        if context_uri:
            body["context_uri"] = context_uri
        self.request("PUT", "/me/player/play", {"device_id": device_id}, body)

    def liked_track_uris(self, limit: int = 50) -> list[str]:
        res = self.request("GET", "/me/tracks", {"limit": limit})
        return [i["track"]["uri"] for i in (res or {}).get("items", []) if i.get("track")]
