# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Real Spotify backend: Authorization Code with PKCE on a loopback redirect, no client secret.

Each user creates their own Spotify developer app (Development mode / Personal tier) and puts
its client id in .env as SPOTIFY_CLIENT_ID. Redirect URI: http://127.0.0.1:8888/callback .
The token is cached in <workdir>/.spotify_token.json and never leaves the machine.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import pathlib
import secrets
import time
import urllib.parse
import webbrowser

import requests

from .backend import MAX_IDS, QuotaExceeded
from .model import LikedTrack

API = "https://api.spotify.com/v1"
ACCOUNTS = "https://accounts.spotify.com"
DEFAULT_REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES_READ = "user-library-read"
SCOPES_WRITE = "user-library-read user-library-modify"
SHORT_WAIT = 60       # a 429 asking for longer than this is the daily limit
GAP = 1.1
MAX_RESULTS = 10      # the most /search returns per page since February 2026


def _setting(name: str) -> str:
    """A setting from .env in the current folder, else from the environment ("" when unset)."""
    env = pathlib.Path(".env")
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            value = value.strip().strip('"')
            if sep and key.strip() == name and value:
                return value
    return os.environ.get(name, "")


def client_id() -> str:
    cid = _setting("SPOTIFY_CLIENT_ID")
    if not cid:
        raise SystemExit(f"Set SPOTIFY_CLIENT_ID in .env, in the folder you run commands from ({pathlib.Path.cwd()}). "
                         "docs/your-library.md shows how, under Connect Spotify.")
    return cid


def redirect_uri() -> str:
    return _setting("SPOTIFY_REDIRECT_URI") or DEFAULT_REDIRECT


class Auth:
    def __init__(self, workdir: pathlib.Path, scopes: str):
        self.file = workdir / ".spotify_token.json"
        self.scopes = scopes
        self.cid = client_id()
        self.redirect = redirect_uri()

    def _save(self, tok: dict) -> None:
        tok["expires_at"] = time.time() + tok["expires_in"] - 60
        tok["scope_requested"] = self.scopes
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps(tok))
        os.chmod(self.file, 0o600)

    def _login(self) -> dict:
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(16)
        url = f"{ACCOUNTS}/authorize?" + urllib.parse.urlencode({
            "client_id": self.cid, "response_type": "code", "redirect_uri": self.redirect, "scope": self.scopes,
            "code_challenge_method": "S256", "code_challenge": challenge, "state": state})
        got: dict = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                got.update({k: v[0] for k, v in q.items()})
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"Spotify login done. You can close this tab.")

            def log_message(self, *a):
                pass

        u = urllib.parse.urlparse(self.redirect)
        srv = http.server.HTTPServer((u.hostname, u.port), Handler)
        print("Opening your browser for Spotify login. If it does not open, visit:\n" + url)
        webbrowser.open(url)
        while "code" not in got and "error" not in got:
            srv.handle_request()
        if got.get("state") != state or "code" not in got:
            raise SystemExit(f"Spotify login failed: {got.get('error', 'state mismatch')}")
        r = requests.post(f"{ACCOUNTS}/api/token", data={
            "grant_type": "authorization_code", "code": got["code"], "redirect_uri": self.redirect,
            "client_id": self.cid, "code_verifier": verifier}, timeout=30)
        r.raise_for_status()
        return r.json()

    def token(self) -> str:
        if self.file.exists():
            tok = json.loads(self.file.read_text())
            have = set((tok.get("scope") or tok.get("scope_requested", "")).split())
            if set(self.scopes.split()) <= have:
                if time.time() < tok["expires_at"]:
                    return tok["access_token"]
                r = requests.post(f"{ACCOUNTS}/api/token", data={
                    "grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": self.cid}, timeout=30)
                if r.ok:
                    new = r.json()
                    new.setdefault("refresh_token", tok["refresh_token"])
                    self._save(new)
                    return new["access_token"]
                print("Saved Spotify login expired (refresh tokens last about 6 months); logging in again.")
        tok = self._login()
        self._save(tok)
        return tok["access_token"]


class SpotifyBackend:
    """Talks to the Web API. With dry_run, reads for real and only prints writes."""

    def __init__(self, workdir: pathlib.Path, dry_run: bool = False):
        self.dry_run = dry_run
        self.writes = not dry_run
        self.name = "spotify (dry run)" if dry_run else "spotify"
        self.auth = Auth(workdir, SCOPES_READ if dry_run else SCOPES_WRITE)
        self._last = 0.0

    def _call(self, method: str, path: str, **kw) -> requests.Response:
        while True:
            r = requests.request(method, API + path, headers={"Authorization": f"Bearer {self.auth.token()}"},
                                 timeout=30, **kw)
            if r.status_code != 429:
                return r
            wait = int(r.headers.get("Retry-After", "5"))
            if wait > SHORT_WAIT:
                raise QuotaExceeded(wait)
            time.sleep(wait + 1)

    def liked(self, stop_at: str | None = None) -> list[LikedTrack]:
        out, offset = [], 0
        while True:
            r = self._call("GET", "/me/tracks", params={"limit": 50, "offset": offset})
            r.raise_for_status()
            items = r.json().get("items", [])
            for it in items:
                if it.get("track") and it["track"].get("id"):
                    out.append(LikedTrack.from_api(it))
                    if stop_at and out[-1].id == stop_at:
                        return out
            if len(items) < 50:
                return out
            offset += 50

    def search(self, isrc: str = "", title: str = "", artist: str = "", words: str = "") -> list[LikedTrack]:
        plain = lambda s: " ".join(s.replace('"', " ").replace(":", " ").split())[:100]   # no query syntax
        q = (f"isrc:{isrc}" if isrc else plain(words) if words else
             f"track:{plain(title)} artist:{plain(artist)}" if title else f'artist:"{plain(artist)}"')
        r = self._call("GET", "/search", params={"q": q, "type": "track", "limit": MAX_RESULTS})
        r.raise_for_status()
        items = (r.json().get("tracks") or {}).get("items", [])
        return [LikedTrack.from_track(t) for t in items if t and t.get("id") and t.get("is_playable", True)]

    def save(self, spotify_id: str) -> int:
        if self.dry_run:
            print(f"  would save spotify:track:{spotify_id}")
            return 200
        return self._call("PUT", "/me/library", params={"uris": f"spotify:track:{spotify_id}"}).status_code

    def remove(self, spotify_ids: list[str]) -> int:
        assert len(spotify_ids) <= MAX_IDS
        if self.dry_run:
            for i in spotify_ids:
                print(f"  would remove spotify:track:{i}")
            return 200
        uris = ",".join(f"spotify:track:{i}" for i in spotify_ids)
        return self._call("DELETE", "/me/library", params={"uris": uris}).status_code

    def pace(self) -> None:
        if self.dry_run:
            return
        time.sleep(max(0.0, self._last + GAP - time.monotonic()))
        self._last = time.monotonic()
