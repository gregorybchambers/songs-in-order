# SPDX-License-Identifier: AGPL-3.0-or-later
"""The real backend's limit handling, with the network replaced."""
import pytest

from songs_in_order import spotify
from songs_in_order.backend import QuotaExceeded


class Resp:
    def __init__(self, status, headers=None):
        self.status_code, self.headers = status, headers or {}


@pytest.fixture
def backend(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "test")
    monkeypatch.chdir(tmp_path)
    b = spotify.SpotifyBackend(tmp_path)
    monkeypatch.setattr(b.auth, "token", lambda: "t")
    monkeypatch.setattr(spotify.time, "sleep", lambda s: None)
    return b


def test_long_retry_after_is_the_daily_limit(backend, monkeypatch):
    monkeypatch.setattr(spotify.requests, "request", lambda *a, **k: Resp(429, {"Retry-After": "82800"}))
    with pytest.raises(QuotaExceeded) as e:
        backend.save("x")
    assert e.value.retry_after == 82800


def test_short_retry_after_waits_and_retries(backend, monkeypatch):
    calls = iter([Resp(429, {"Retry-After": "2"}), Resp(200)])
    monkeypatch.setattr(spotify.requests, "request", lambda *a, **k: next(calls))
    assert backend.save("x") == 200


def test_dry_run_never_writes(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "test")
    b = spotify.SpotifyBackend(tmp_path, dry_run=True)
    monkeypatch.setattr(spotify.requests, "request", lambda *a, **k: pytest.fail("network write attempted"))
    assert b.save("x") == 200 and b.remove(["x", "y"]) == 200


def test_redirect_uri_comes_from_env_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SPOTIFY_REDIRECT_URI", raising=False)
    env = tmp_path / ".env"
    env.write_text("SPOTIFY_CLIENT_ID=test\n# SPOTIFY_REDIRECT_URI=http://127.0.0.1:1111/callback\n")
    assert spotify.redirect_uri() == "http://127.0.0.1:8888/callback"
    env.write_text("SPOTIFY_CLIENT_ID=test\nSPOTIFY_REDIRECT_URI=http://127.0.0.1:9999/callback\n")
    assert spotify.Auth(tmp_path, spotify.SCOPES_READ).redirect == "http://127.0.0.1:9999/callback"


def test_search_asks_by_isrc_or_by_title_and_artist(backend, monkeypatch):
    asked = []

    class Found(Resp):
        def raise_for_status(self):
            pass

        def json(self):
            track = {"id": "a", "name": "Song", "artists": [{"name": "Mira Vale"}], "album": {"name": "Low Tide"},
                     "external_ids": {"isrc": "ZZ1"}, "duration_ms": 200900, "explicit": True}
            return {"tracks": {"items": [track, None, dict(track, id="gone", is_playable=False)]}}

    def request(method, url, headers, timeout, params):
        asked.append((method, url, params))
        return Found(200)

    monkeypatch.setattr(spotify.requests, "request", request)
    got = backend.search(isrc="ZZ1")
    assert [(t.id, t.isrc, t.duration, t.explicit, t.added_at) for t in got] == [("a", "ZZ1", 200, True, "")]
    backend.search(title='Song: "Part 2"', artist="Mira Vale")
    assert asked[0] == ("GET", spotify.API + "/search", {"q": "isrc:ZZ1", "type": "track", "limit": 10})
    assert asked[1][2]["q"] == "track:Song Part 2 artist:Mira Vale"
    backend.search(words="Song: Mira Vale & Ada Quill")
    assert asked[2][2]["q"] == "Song Mira Vale & Ada Quill"
    backend.search(artist="Mira Vale")
    assert asked[3][2]["q"] == 'artist:"Mira Vale"'
