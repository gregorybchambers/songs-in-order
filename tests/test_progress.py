# SPDX-License-Identifier: AGPL-3.0-or-later
"""The progress line, and that a stopped plan keeps what it looked up."""
import io
import json
import sys

from songs_in_order import musicbrainz, spotify
from songs_in_order.cli import main
from songs_in_order.lookup import Finder
from songs_in_order.progress import Progress


def screen(text):
    """What a terminal shows after these characters."""
    lines, x = [""], 0
    for c in text:
        if c == "\n":
            lines, x = [*lines, ""], 0
        elif c == "\r":
            x = 0
        else:
            lines[-1] = lines[-1][:x].ljust(x) + c + lines[-1][x + 1:]
            x += 1
    return [line.rstrip() for line in lines]


def terminal(monkeypatch):
    """Send output to a fake terminal; returns what it shows. Called in the test, since pytest changes stdout before it."""
    out = io.StringIO()
    monkeypatch.setattr(out, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(sys, "stdout", out)
    return lambda: screen(out.getvalue())


def test_a_note_is_added_and_taken_away_again(monkeypatch):
    shows = terminal(monkeypatch)
    p = Progress()
    p.show("Song 1 of 2")
    with p.during("asking"):
        assert shows() == ["Song 1 of 2: asking"]
        with p.during("busy"):
            assert shows() == ["Song 1 of 2: busy"]
        assert shows() == ["Song 1 of 2: asking"]
    assert shows() == ["Song 1 of 2"]
    p.clear()
    assert shows() == [""]


def test_a_long_line_does_not_wrap(monkeypatch):
    shows = terminal(monkeypatch)
    monkeypatch.setenv("COLUMNS", "20")
    Progress().show("x" * 50)
    assert shows() == ["x" * 19]


def test_without_a_terminal_only_marked_lines_are_printed(capsys):
    p = Progress()
    p.show("one", log=True)
    p.show("two")
    with p.during("a wait", log=True):
        pass
    p.clear()
    assert capsys.readouterr().out == "one\ntwo: a wait\n"


def test_a_pause_that_spotify_asks_for_is_shown(tmp_path, monkeypatch):
    shows = terminal(monkeypatch)
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "test")
    monkeypatch.chdir(tmp_path)
    b, seen = spotify.SpotifyBackend(tmp_path), []
    monkeypatch.setattr(b.auth, "token", lambda: "t")
    monkeypatch.setattr(spotify.time, "sleep", lambda s: seen.append(shows()[-1]))
    answers = [type("R", (), {"status_code": 429, "headers": {"Retry-After": "40"}}), type("R", (), {"status_code": 200})]
    monkeypatch.setattr(spotify.requests, "request", lambda *a, **k: answers.pop(0))
    b.save("x")
    assert seen == ["Spotify asked for a pause of 41 seconds"] and shows() == [""]


def test_a_busy_musicbrainz_is_shown(monkeypatch):
    shows, seen, clock = terminal(monkeypatch), [], [100.0]

    def sleep(seconds):
        seen.append(shows()[-1])
        clock[0] += seconds
    monkeypatch.setattr(musicbrainz.time, "sleep", sleep)
    monkeypatch.setattr(musicbrainz.time, "monotonic", lambda: clock[0])
    monkeypatch.setenv("MUSICBRAINZ_CONTACT", "https://example.org")
    answers = [type("R", (), {"status_code": 503}), type("R", (), {"status_code": 404})]
    monkeypatch.setattr(musicbrainz.requests, "get", lambda *a, **k: answers.pop(0))
    assert musicbrainz.MusicBrainz()._get("artist") == {}
    assert "MusicBrainz is busy, trying again for up to 60 seconds" in seen and shows() == [""]


def test_ctrl_c_keeps_the_songs_looked_up_and_the_next_run_goes_on(tmp_path, monkeypatch):
    shows = terminal(monkeypatch)
    args = ["plan", "--demo", "--add-missing", "--workdir", str(tmp_path)]
    real, lookups = Finder.__call__, tmp_path / "lookups.jsonl"

    def saved():
        return [json.loads(line) for line in lookups.read_text().splitlines() if line]

    def stop_at_the_second(self, song):
        if lookups.exists():
            assert shows()[-1] == "Looking up song 2 of 2, 1 found so far"
            raise KeyboardInterrupt
        return real(self, song)
    with monkeypatch.context() as m:
        m.setattr(Finder, "__call__", stop_at_the_second)
        assert main(args) == 130
    assert any(line.startswith("Stopped.") for line in shows())
    before = saved()
    assert len(before) == 1

    assert main(args) == 0
    assert saved()[:1] == before and len(saved()) == 2          # the first song wasn't looked up again
    assert not any(line.startswith("Looking up song ") for line in shows())
