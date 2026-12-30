# SPDX-License-Identifier: AGPL-3.0-or-later
"""plan --add-missing --musicbrainz: what is sent, and what its answers may change."""
import pytest
import requests

from songs_in_order import musicbrainz
from songs_in_order.cli import main
from songs_in_order.lookup import Finder
from songs_in_order.model import LikedTrack, SourceTrack
from songs_in_order.musicbrainz import MusicBrainz

VALE = {"id": "m1", "name": "Mira Vale", "aliases": [{"name": "Miranda Vale"}, {"name": "ミラ"}]}


def S(title="Song", artist="Miranda Vale", link="", spotify_id=""):
    return SourceTrack(0, title, artist, duration=200, artist_link=link, spotify_id=spotify_id)


class Spotify:
    def __init__(self, *tracks):
        self.tracks = tracks

    def search(self, **query):
        return list(self.tracks)


SONG = LikedTrack("ok", "", "Song", "Mira Vale", duration=200)


@pytest.fixture
def web(monkeypatch, tmp_path):
    """Answers by path; records each request. An answer can be a status code."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MUSICBRAINZ_CONTACT", "me@example.com")
    clock = [100.0]                                         # time passes only when it sleeps
    monkeypatch.setattr(musicbrainz.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(musicbrainz.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    answers, asked = {}, []

    def get(url, params, headers, timeout):
        path = url.removeprefix(musicbrainz.API + "/")
        asked.append((path, params, headers))
        answer = answers.get(path, 404)
        r = requests.Response()
        r.status_code = answer if isinstance(answer, int) else 200
        r.json = lambda: answer
        return r
    monkeypatch.setattr(musicbrainz.requests, "get", get)
    return answers, asked


def test_a_song_is_found_under_the_artists_other_name(web, tmp_path):
    web[0]["artist"] = {"artists": [VALE]}
    assert Finder(Spotify(SONG), tmp_path)(S()).found is None
    assert Finder(Spotify(SONG), tmp_path, MusicBrainz())(S()).found.id == "ok"        # the earlier miss is searched again
    assert Finder(Spotify(SONG), tmp_path)(S()).found.id == "ok" and len(web[1]) == 1


def test_only_the_artist_and_the_contact_are_sent(web, tmp_path):
    f = Finder(Spotify(SONG), tmp_path, MusicBrainz())
    f(S("Secret Title", "Night Uploads", "https://music.youtube.com/channel/UCdemo"))
    sent = [(path, params.get("resource") or params.get("query")) for path, params, _ in web[1]]
    assert sent == [("url", "https://www.youtube.com/channel/UCdemo"), ("url", "https://music.youtube.com/channel/UCdemo"),
                    ("artist", 'artist:"Night Uploads" OR alias:"Night Uploads"')]
    assert "Secret" not in str(web[1]) and "Mira Vale" not in str(web[1])
    assert web[1][0][2]["User-Agent"].endswith("( me@example.com )")


def test_songs_found_without_it_or_known_to_spotify_send_nothing(web, tmp_path):
    f = Finder(Spotify(SONG), tmp_path, MusicBrainz())
    assert f(S(artist="Mira Vale")).found.id == "ok" and f(S("Other", spotify_id="x")).found.id == "x"
    assert web[1] == []


def test_a_channel_link_identifies_the_artist(web, tmp_path):
    web[0]["url"] = {"relations": [{"type": "youtube", "artist": {"id": "m1", "name": "Mira Vale"}}]}
    web[0]["artist/m1"] = VALE
    f = Finder(Spotify(SONG), tmp_path, MusicBrainz())
    assert f(S(artist="Night Uploads", link="https://www.youtube.com/channel/UCdemo")).found.id == "ok"
    assert "artist" not in [path for path, *_ in web[1]]


def test_a_shared_name_or_a_similar_one_is_not_guessed(web):
    web[0]["artist"] = {"artists": [VALE, {"id": "m2", "name": "Miranda Vale"}]}
    assert MusicBrainz()(S()) == []
    web[0]["artist"] = {"artists": [{"id": "m3", "name": "Miranda Vale Trio"}]}
    assert MusicBrainz()(S()) == []


def test_an_artist_in_another_script(web, tmp_path):
    web[0]["artist"] = {"artists": [VALE, {"id": "m4", "name": "別人"}]}
    assert Finder(Spotify(SONG), tmp_path, MusicBrainz())(S(artist="ミラ")).found.id == "ok"


def test_another_title_or_mix_is_still_not_accepted(web, tmp_path):
    web[0]["artist"] = {"artists": [VALE]}
    f = Finder(Spotify(LikedTrack("live", "", "Song (Live)", "Mira Vale", duration=200)), tmp_path, MusicBrainz())
    assert f(S()).found is None and f(S()).near.id == "live" and f(S("Tune")).found is None


def test_when_it_is_down_the_song_is_not_written_off(web, tmp_path):
    web[0]["artist"] = 503
    with pytest.raises(SystemExit, match="too busy"):
        Finder(Spotify(), tmp_path, MusicBrainz())(S())
    assert 50 < len(web[1]) <= musicbrainz.PATIENCE and not (tmp_path / "lookups.jsonl").exists()


def test_a_refusal_names_musicbrainz_and_is_not_retried(web):
    web[0]["artist"] = 403
    with pytest.raises(SystemExit, match="MusicBrainz refused the request .status 403"):
        MusicBrainz()(S())
    assert len(web[1]) == 1


def test_requests_are_a_second_apart(web, monkeypatch):
    waits = []
    monkeypatch.setattr(musicbrainz.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(musicbrainz.time, "sleep", waits.append)
    ask = MusicBrainz()
    ask(S(artist="A")), ask(S(artist="B"))
    assert waits[1] > 1


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_a_temporary_error_is_retried(web, status):
    answers = iter([status, status, {"artists": [VALE]}])
    real = musicbrainz.requests.get

    def get(*a, **k):
        web[0]["artist"] = next(answers)
        return real(*a, **k)
    musicbrainz.requests.get = get                          # the fixture's monkeypatch puts the original back
    assert MusicBrainz()(S())[0] == "Mira Vale" and len(web[1]) == 3


@pytest.fixture
def terminal(web, monkeypatch):
    """No contact yet, at a terminal that gives this answer; returns the prompts shown."""
    monkeypatch.delenv("MUSICBRAINZ_CONTACT")

    def _answer(text):
        prompts = []
        monkeypatch.setattr(musicbrainz.sys.stdin, "isatty", lambda: True, raising=False)
        monkeypatch.setattr("builtins.input", lambda prompt="": prompts.append(prompt) or text)
        return prompts
    return _answer


def test_the_contact_is_asked_for_once_and_saved(terminal, tmp_path, capsys):
    (tmp_path / ".env").write_text("SPOTIFY_CLIENT_ID=abc")         # no newline at the end
    prompts = terminal(" https://example.com/me ")
    assert "example.com/me" in MusicBrainz().headers["User-Agent"] and "sent to MusicBrainz" in capsys.readouterr().out
    assert "example.com/me" in MusicBrainz().headers["User-Agent"] and len(prompts) == 1
    assert (tmp_path / ".env").read_text() == "SPOTIFY_CLIENT_ID=abc\nMUSICBRAINZ_CONTACT=https://example.com/me\n"


@pytest.mark.parametrize("text", ["", "me", "me at example.com"])
def test_no_usable_contact_stops_and_saves_nothing(terminal, tmp_path, text):
    terminal(text)
    with pytest.raises(SystemExit):
        MusicBrainz()
    assert not (tmp_path / ".env").exists()


def test_without_a_terminal_it_says_what_to_set(web, monkeypatch):
    monkeypatch.delenv("MUSICBRAINZ_CONTACT")
    monkeypatch.setattr(musicbrainz.sys.stdin, "isatty", lambda: False, raising=False)
    with pytest.raises(SystemExit, match="MUSICBRAINZ_CONTACT"):
        MusicBrainz()


@pytest.mark.parametrize("args", [["plan", "--musicbrainz"], ["plan", "--demo", "--add-missing", "--musicbrainz"]])
def test_the_flag_needs_add_missing_and_not_the_demo(args, capsys):
    with pytest.raises(SystemExit):
        main(args)
    assert "--musicbrainz goes with" in capsys.readouterr().err
