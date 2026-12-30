# SPDX-License-Identifier: AGPL-3.0-or-later
"""plan --add-missing: songs in the export that aren't liked yet are found on Spotify."""
import csv
import datetime as dt
import json
import re

import pytest

from songs_in_order.applier import EXIT_QUOTA
from songs_in_order.backend import QuotaExceeded
from songs_in_order.cli import main
from songs_in_order.lookup import LENGTH, MIX, Answer, Finder
from songs_in_order.model import LikedTrack, SourceTrack
from songs_in_order.planner import build_plan, reviewed_saves, summary, write_plan_files

UTC = dt.timezone.utc


def T(i, title, isrc="", artist="Mira Vale", dur=200, explicit=False, added=""):
    return LikedTrack(i, added, title, artist, "Low Tide", isrc, dur, explicit)


def S(row, title, isrc="", artist="Mira Vale", dur=200, added=None):
    return SourceTrack(row, title, artist, "Low Tide", isrc, dur, added=added)


class Search:
    """Scripted search results; records what was asked."""
    def __init__(self, by_isrc=None, by_title=None, limit=99):
        self.by_isrc, self.by_title, self.limit, self.asked = by_isrc or {}, by_title or {}, limit, []

    def search(self, isrc="", title="", artist="", words=""):
        if len(self.asked) >= self.limit:
            raise QuotaExceeded(82800)
        self.asked.append(isrc or words or (title, artist))
        return list(self.by_isrc.get(isrc, []) if isrc else self.by_title.get(words or title, []))


def finds(found, near=lambda t: None, why=""):
    """A lookup that answers from these functions of the row."""
    def find(t):
        hit = found(t)
        return Answer(hit) if hit else Answer(None, near(t), why)
    return find


def test_isrc_hit_needs_one_search(tmp_path):
    b = Search(by_isrc={"Z1": [T("a", "Song", "Z1")]})
    assert Finder(b, tmp_path)(S(0, "Song", "Z1")).found.id == "a"
    assert b.asked == ["Z1"]


def test_falls_back_to_title_and_artist(tmp_path):
    b = Search(by_title={"Song": [T("live", "Song (Live)", "Z8"), T("long", "Song", "Z7", dur=260), T("ok", "Song", "Z9")]})
    assert Finder(b, tmp_path)(S(0, "Song (Remastered 2011)", "Z1", artist="Mira Vale, Ada Quill")).found.id == "ok"
    assert b.asked == ["Z1", ("Song", "Mira Vale")]


def test_search_title_keeps_the_mix_and_drops_the_video_artist(tmp_path):
    b = Search()
    Finder(b, tmp_path)(S(0, "Mira Vale - Don't Go (Club Remix) (Official Video)", artist="Mira Vale - Topic"))
    assert b.asked == [("Don't Go Club Remix", "Mira Vale"), "Don't Go Club Remix Mira Vale", "Don't Go Club Remix",
                       ("", "Mira Vale")]


def test_two_artists_in_one_field(tmp_path):
    b = Search(by_title={"N.O.V.A. Mira Vale & Ada Quill": [T("ok", "N.O.V.A. (Brightest One)", artist="Mira Vale, Ada Quill")]})
    assert Finder(b, tmp_path)(S(0, "N.O.V.A.", artist="Mira Vale & Ada Quill")).found.id == "ok"


def test_title_and_artist_the_wrong_way_round(tmp_path):
    b = Search(by_title={"MIRA VALE PAPER LANTERNS": [T("no", "Paper Lanterns", artist="Someone Else"), T("ok", "Paper Lanterns")]})
    assert Finder(b, tmp_path)(S(0, "MIRA VALE", artist="PAPER LANTERNS")).found.id == "ok"


@pytest.mark.parametrize("title, artist", [
    ("Mira Vale - Song", "Some Label"),
    ("Mira Vale — Song (Official Video)", "Some Label"),
    ("Song | Official Video", "Mira Vale"),
    ("Mira Vale - Song Official Music Video", "Mira Vale"),
    ("Mira Vale - Song // A Film", "Some Label"),
])
def test_video_style_titles(tmp_path, title, artist):
    class Catalog(Search):                                 # finds the song only when asked for just the song
        def search(self, isrc="", title="", artist="", words=""):
            return [T("ok", "Song")] if set(words.lower().split()) == {"song", "mira", "vale"} else []
    assert Finder(Catalog(), tmp_path)(S(0, title, artist=artist)).found.id == "ok"


@pytest.mark.parametrize("title, artist", [
    ("Mira Vale - Song (Cover)", "Someone Else"),
    ("Mira Vale - Song | Live at the Pier", "Mira Vale"),
    ("Song Karaoke | Mira Vale", "Sing Along"),
    ("Mira Vale - Song (Club Remix)", "Some Label"),
])
def test_a_cover_or_another_mix_is_never_read_as_the_song(tmp_path, title, artist):
    class Everything(Search):
        def search(self, **k):
            return [T("wrong", "Song")]
    assert Finder(Everything(), tmp_path)(S(0, title, artist=artist)).found is None


def test_a_number_in_words_finds_the_one_in_symbols(tmp_path):
    b = Search(by_title={"2% THE GENTLE MACHINES": [T("ok", "2%", artist="The Gentle Machines")]})
    assert Finder(b, tmp_path)(S(0, "THE GENTLE MACHINES", artist="TWO PERCENT")).found.id == "ok"


def test_swapped_number_song_in_a_realistic_result(tmp_path):
    band = "The Gentle Machines"                           # their other songs first, and the video runs longer
    hits = [T("o1", "Static Bloom", artist=band), T("o2", "100%", artist="Someone Else"),
            T("live", "2% - Live", artist=band), T("ok", "2%", artist=band, dur=184, explicit=True)]
    f = Finder(Search(by_title={"2% THE GENTLE MACHINES": hits}), tmp_path)
    assert f(S(0, "THE GENTLE MACHINES", artist="TWO PERCENT")).found.id == "ok"


@pytest.mark.parametrize("title, artist", [
    ("Mira Vale Paper Lanterns", "Some Label"), ("Paper Lanterns Mira Vale (Official Video)", "Some Label"),
    ("Mira Vale Paper Lanterns", "Mira Vale"), ("MIRA VALE PAPER LANTERNS | Official Video", "Some Label")])
def test_no_separator_between_artist_and_title(tmp_path, title, artist):
    class Catalog(Search):                                 # one unknown word and the search finds nothing
        def search(self, isrc="", title="", artist="", words=""):
            return [T("no", "Lanterns"), T("ok", "Paper Lanterns")] if set(words.lower().split()) == {
                "mira", "vale", "paper", "lanterns"} else []
    assert Finder(Catalog(), tmp_path)(S(0, title, artist=artist)).found.id == "ok"


def test_no_separator_needs_the_whole_title_and_the_same_mix(tmp_path):
    class Catalog(Search):
        def search(self, **k):
            return [T("short", "Paper"), T("mix", "Paper Lanterns (Club Remix)"), T("cover", "Paper Lanterns", artist="Vale")]
    f = Finder(Catalog(), tmp_path)
    assert f(S(0, "Mira Vale Paper Lanterns", artist="Some Label")).found is None
    assert f(S(1, "Mira Vale Paper Lanterns (Karaoke)", artist="Some Label")).found is None


def test_a_close_length_is_added_and_shown(tmp_path):
    hits = {"Song": [T("mix", "Song (Live)"), T("far", "Song", dur=240), T("ok", "Song", dur=220)],
            "Two (Club Remix)": [], "Two Club Remix": [T("vague", "Two (Remix)", dur=215)]}
    f = Finder(Search(by_title=hits), tmp_path)
    plan, _ = build_plan([S(0, "Song"), S(1, "Two (Club Remix)")], [], find=f)
    assert [s.spotify_id for s in plan.saves] == ["ok"]    # a vaguer mix name isn't enough when the length is off
    assert "1 of them are longer or shorter" in summary(plan, tmp_path)
    write_plan_files(plan, tmp_path)
    r = next(csv.DictReader(open(tmp_path / "additions.csv")))
    assert (r["length"], r["spotify_length"], r["seconds_off"]) == ("3:20", "3:40", "+20")
    assert [s.spotify_id for s in reviewed_saves(plan, tmp_path)] == ["ok"]


def test_long_sets_are_marked_with_their_length(tmp_path):
    src = [S(0, "Live at the Pier", dur=4210), S(1, "Song", dur=900), S(2, "Mystery", dur=0)]
    plan, _ = build_plan(src, [], find=finds(lambda t: None))
    assert "1 of them run over 15 minutes" in summary(plan, tmp_path)
    write_plan_files(plan, tmp_path)
    rows = list(csv.DictReader(open(tmp_path / "unmatched.csv")))
    assert [(r["length"], r["note"]) for r in rows] == [
        ("1:10:10", "long: maybe a full set or mix"), ("15:00", ""), ("", "")]


@pytest.mark.parametrize("title, artist", [
    ("Song (Ada Quill Remix)", ""), ("Song (Ada Quill Remix)", "Night Uploads"),
    ("Song - Ada Quill Remix | Official Audio", "Night Uploads")])
def test_a_named_remix_without_its_artist_is_suggested_not_added(tmp_path, title, artist):
    class Catalog(Search):                                 # one unknown word and the search finds nothing
        def search(self, isrc="", title="", artist="", words=""):
            return [T("no", "Song"), T("other", "Song (Pell Remix)"), T("ok", "Song - Ada Quill Remix")] if set(
                words.lower().split()) == {"song", "ada", "quill", "remix"} else []
    f = Finder(Catalog(), tmp_path)
    plan, _ = build_plan([S(0, title, artist=artist)], [], find=f)
    assert plan.saves == []
    assert [(u["status"], u["spotify_id"]) for u in plan.unmatched] == [("SAME_REMIX_CHECK_ARTIST", "ok")]
    assert "1 of them have the same title and named remix" in summary(plan, tmp_path)


@pytest.mark.parametrize("answers", [
    lambda k: "2%" in k.get("words", ""),                               # only when asked for the symbol
    lambda k: k.get("words", "").lower().split() == ["2", "the", "gentle", "machines"],     # % breaks the search
    lambda k: k.get("artist") == "THE GENTLE MACHINES" and not k.get("title"),              # only by the band alone
])
def test_the_search_that_finds_a_swapped_number_song_is_really_sent(tmp_path, answers):
    class Strict(Search):
        def search(self, **k):
            return [T("ok", "2%", artist="The Gentle Machines")] if answers(k) else [T("no", "Other", artist="Someone")]
    assert Finder(Strict(), tmp_path)(S(0, "THE GENTLE MACHINES", artist="TWO PERCENT")).found.id == "ok"


@pytest.mark.parametrize("ours, theirs", [("2%", "two percent"), ("Number One", "#1"), ("You & I", "you and i"),
                                          ("No. 1", "number one")])
def test_other_spellings_are_searched_and_equal(tmp_path, ours, theirs):
    class Literal(Search):
        def search(self, words="", **k):
            return [T("ok", theirs)] if theirs in words.lower() else []
    assert Finder(Literal(), tmp_path)(S(0, ours)).found.id == "ok"


def test_every_export_row_is_listed_somewhere(tmp_path):
    band = "The Gentle Machines"
    src = [S(0, "New", added=D(2024)), S(1, "THE GENTLE MACHINES", artist="TWO PERCENT", added=D(2023)),
           S(2, "Gone", added=D(2022)), S(3, "Liked", added=D(2021)), S(4, "By hand", added=D(2020)), S(5, "By hand too", added=D(2019))]
    liked = [T("l", "Liked", added="2026-11-20T10:00:00Z"), T("old", "2%", artist=band, added="2014-03-01T10:00:00Z")]
    hits = {0: T("n", "New"), 1: T("old", "2%", artist=band)}
    (tmp_path / "overrides.csv").write_text("source_row,spotify_id\n4,h\n5,h\n")
    plan, _ = build_plan(src, liked, overrides=tmp_path / "overrides.csv", keep_before="2016-05-12",
                         find=finds(lambda t: hits.get(t.row)))
    assert "old" not in [s.spotify_id for s in plan.saves]                    # a like from before the cutoff is left alone
    write_plan_files(plan, tmp_path)
    kept = list(csv.DictReader(open(tmp_path / "kept.csv")))
    assert [(r["source_row"], r["spotify_id"], r["liked_on_spotify"]) for r in kept] == [
        ("1", "old", "2014-03-01T10:00:00Z"), ("4", "h", "")]
    text = summary(plan, tmp_path)
    assert "Export songs accounted for: 6 of 6" in text and f"{tmp_path}/kept.csv" in text
    plan.unmatched.clear()
    assert "Export songs accounted for: 5 of 6. Missing source_row: 2" in summary(plan, tmp_path)


def test_songs_chosen_by_hand_are_counted(tmp_path):
    (tmp_path / "overrides.csv").write_text("source_row,spotify_id\n0,a\n")
    plan, _ = build_plan([S(0, "Song")], [], overrides=tmp_path / "overrides.csv")
    text = summary(plan, tmp_path)
    assert "Re-saves: 0 " in text and f"New likes you chose: 1 (from {tmp_path}/overrides.csv)" in text


def test_a_row_with_only_the_remix_and_the_song(tmp_path):
    hits = [T("no", "Paper Lanterns"), T("other", "Paper Lanterns - Pell Remix"), T("ok", "Paper Lanterns - Bronsted Remix")]
    b = Search(by_title={"Brønsted Remix Paper Lanterns": hits, "Club Remix Paper Lanterns": [T("x", "Paper Lanterns - Club Remix")]})
    f = Finder(b, tmp_path)
    src = [S(0, "Brønsted Remix", artist="Paper Lanterns"), S(1, "Club Remix", artist="Paper Lanterns")]
    plan, _ = build_plan(src, [], find=f)
    assert plan.saves == []
    assert [(u["status"], u.get("spotify_id")) for u in plan.unmatched] == [
        ("SAME_REMIX_CHECK_ARTIST", "ok"), ("NOT_FOUND_ON_SPOTIFY", None)]


def test_a_generic_mix_or_a_bare_title_needs_the_artist(tmp_path):
    class Everything(Search):
        def search(self, **k):
            return [T("a", "Song"), T("b", "Song (Club Remix)"), T("c", "Song (Live)")]
    f = Finder(Everything(), tmp_path)
    for k, title in enumerate(["Song", "Song (Club Remix)", "Song (Live)"]):
        for artist in ("", "Night Uploads"):
            assert f(S(k, title, artist=artist)) == Answer(None)


@pytest.mark.parametrize("title, theirs", [("Paper Lantrens", "Paper Lanterns"), ("Colour of Rain", "Color of Rain"), ("Good Bye", "Goodbye"),
                                           ("Paper Lantern, Pt. 2", "Paper Lanterns, Part Two")])
def test_a_similar_title_is_suggested_with_a_score_not_added(tmp_path, title, theirs):
    class Everything(Search):
        def search(self, **k):
            return [T("no", "Static Bloom"), T("ok", theirs), T("other", title, artist="Someone Else")]
    for backend in (Everything(), Search()):               # the second run has only the saved answers
        plan, _ = build_plan([S(0, title)], [], find=Finder(backend, tmp_path))
        [u] = plan.unmatched
        assert plan.saves == [] and (u["status"], u["spotify_id"]) == ("SIMILAR_TITLE_CHECK_IT", "ok")
        assert 80 <= int(u["similarity"].rstrip("%")) <= 100
    assert "1 of them have a similar title" in summary(plan, tmp_path)


@pytest.mark.parametrize("title, theirs, artist", [
    ("Lanterns, Part 1", "Lanterns, Part 2", "Mira Vale"), ("Summer of 1998", "Summer of 1999", "Mira Vale"),
    ("The First Lantern", "The Third Lantern", "Mira Vale"), ("Paper Lantrens", "Paper Lanterns", "Someone Else"),
    ("Paper Lantrens", "Paper Lanterns (Live)", "Mira Vale"), ("Paper Lantrens (Cover)", "Paper Lanterns", "Mira Vale"),
    ("Paper Lanterns", "Paper Planes", "Mira Vale"), ("Hold Me", "Hold Me Now", "Mira Vale")])
def test_a_different_song_is_not_called_similar(tmp_path, title, theirs, artist):
    class Everything(Search):
        def search(self, **k):
            return [T("no", theirs, artist=artist)]
    assert Finder(Everything(), tmp_path)(S(0, title)) == Answer(None)


def test_an_empty_artist_can_be_in_the_title(tmp_path):
    b = Search(by_title={"Song Mira Vale": [T("ok", "Song")]})
    assert Finder(b, tmp_path)(S(0, "Mira Vale - Song (Official Video)", artist="")).found.id == "ok"


def test_unmatched_has_the_like_date_and_still_works_as_overrides(tmp_path):
    src = [S(0, "A", added=D(2024)), S(1, "B"), S(2, "C", added=D(2020))]
    write_plan_files(build_plan(src, [], find=finds(lambda t: None, lambda t: T(f"id{t.row}", t.title, dur=300), LENGTH))[0], tmp_path)
    rows = list(csv.DictReader(open(tmp_path / "unmatched.csv")))
    assert [r["liked_at"] for r in rows] == ["2024-01-01T00:00:00Z", "", "2020-01-01T00:00:00Z"]
    plan, _ = build_plan(src, [], overrides=tmp_path / "unmatched.csv")
    assert [s.spotify_id for s in plan.saves] == ["id2", "id1", "id0"] and plan.unmatched == []


def test_overrides_for_rows_that_moved_are_refused(tmp_path):
    p = tmp_path / "overrides.csv"
    p.write_text("source_row,title,spotify_id\n0,Song,a\n")
    assert [s.spotify_id for s in build_plan([S(0, "Song")], [], overrides=p)[0].saves] == ["a"]
    with pytest.raises(SystemExit, match="no longer"):
        build_plan([S(0, "Another"), S(1, "Song")], [], overrides=p)


def test_another_length_or_mix_is_suggested_not_added(tmp_path):
    b = Search(by_title={"Song": [T("live", "Song (Live)"), T("far", "Song", dur=300), T("near", "Song", dur=170)]})
    f = Finder(b, tmp_path / "w")
    src = [S(0, "Song"), S(1, "Nowhere To Be Found")]
    plan, _ = build_plan(src, [], find=f)
    assert plan.saves == []
    assert "1 of them are on Spotify in another length" in summary(plan, tmp_path)
    write_plan_files(plan, tmp_path / "w")
    rows = list(csv.DictReader(open(tmp_path / "w/unmatched.csv")))
    assert [(r["status"], r["spotify_id"], r["length"], r["spotify_length"]) for r in rows] == [
        ("ONLY_OTHER_VERSION_ON_SPOTIFY", "near", "3:20", "2:50"), ("NOT_FOUND_ON_SPOTIFY", "", "3:20", "")]
    again = Finder(Search(), tmp_path / "w")               # the suggestion survives a second run
    assert again(src[0]).found is None and again(src[0]).near.id == "near" and again.backend.asked == []
    # unmatched.csv works as overrides.csv, rows without a suggestion included
    plan, _ = build_plan(src, [], overrides=tmp_path / "w/unmatched.csv", find=f)
    assert [s.spotify_id for s in plan.saves] == ["near"] and [u["source_row"] for u in plan.unmatched] == [1]


def test_a_suggestion_that_is_saved_anyway_is_not_offered():
    src = [S(0, "Song", dur=240), S(1, "Song")]
    plan, _ = build_plan(src, [], find=finds(lambda t: T("a", "Song") if t.row else None, lambda t: T("a", "Song"), LENGTH))
    assert [s.spotify_id for s in plan.saves] == ["a"]
    assert [(u["source_row"], u["status"]) for u in plan.unmatched] == [(0, "COPY_USED_BY_REPEAT_ROW")]


def test_misses_of_the_narrower_search_are_searched_again(tmp_path):
    keys = [["", "Song", "Mira Vale", "Low Tide", 200], ["", "Old", "Mira Vale", "Low Tide", 200]]
    (tmp_path / "lookups.jsonl").write_text("\n".join(json.dumps(d) for d in (
        {"key": keys[0], "found": None, "near": None}, {"key": keys[1], "found": T("old", "Old").to_dict()})))
    b = Search(by_title={"Song": [T("a", "Song")]})
    f = Finder(b, tmp_path)
    assert f(S(0, "Song")).found.id == "a" and f(S(1, "Old")).found.id == "old"
    assert b.asked == [("Song", "Mira Vale")]


def test_other_versions_and_other_artists_are_not_accepted(tmp_path):
    b = Search(by_title={"Song": [T("x", "Song (Live)"), T("y", "Song", artist="Someone Else")]})
    assert Finder(b, tmp_path)(S(0, "Song")).found is None


def test_titles_that_normalize_to_nothing_need_the_same_isrc(tmp_path):
    wrong = T("wrong", "桜", "Z5", artist="別人")
    b = Search(by_isrc={"Z1": [T("right", "夜", "Z1", artist="誰か")]}, by_title={"夜": [wrong]})
    f = Finder(b, tmp_path)
    assert f(S(0, "夜", artist="誰か")).found is None
    assert f(S(1, "夜", "Z1", artist="誰か")).found.id == "right"


def test_answers_are_kept_so_a_stopped_plan_resumes(tmp_path):
    songs = {f"Z{k}": [T(f"id{k}", f"Song {k}", f"Z{k}")] for k in range(2)}
    f = Finder(Search(by_isrc=songs, limit=1), tmp_path)
    assert f(S(0, "Song 0", "Z0")).found.id == "id0"
    with pytest.raises(QuotaExceeded):
        f(S(1, "Song 1", "Z1"))
    with open(tmp_path / "lookups.jsonl", "a") as fh:
        fh.write('{"key": ["cut o')                    # Ctrl-C in the middle of a write
    b = Search(by_isrc=songs)
    f = Finder(b, tmp_path)
    assert f(S(5, "Song 0", "Z0")).found.id == "id0" and f(S(6, "Song 1", "Z1")).found.id == "id1"
    assert b.asked == ["Z1"]
    b = Search(by_isrc=songs)
    assert Finder(b, tmp_path)(S(6, "Song 1", "Z1")).found.id == "id1" and b.asked == []


def test_plan_from_an_empty_library_saves_everything_in_order():
    src = [S(k, f"Song {k}", f"Z{k}", added=dt.datetime(2024 - k, 1, 1, tzinfo=UTC)) for k in range(3)]
    plan, _ = build_plan(src, [], find=finds(lambda t: T(f"id{t.row}", t.title, t.isrc) if t.row != 1 else None))
    assert [s.spotify_id for s in plan.saves] == ["id2", "id0"]
    assert [(u["source_row"], u["status"]) for u in plan.unmatched] == [(1, "NOT_FOUND_ON_SPOTIFY")]
    assert plan.removals == []


def test_repeated_rows_add_a_song_once():
    src = [S(0, "Song", "Z1"), S(1, "Song", "Z1")]
    plan, _ = build_plan(src, [], find=finds(lambda t: T("a", "Song", "Z1")))
    assert [s.source_row for s in plan.saves] == ["0"]
    assert plan.unmatched[0]["status"] == "COPY_USED_BY_REPEAT_ROW"


def D(y):
    return dt.datetime(y, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize("latest, order", [(False, ["a", "b"]), (True, ["b", "a"])])
def test_a_repeated_song_gets_its_first_or_latest_like(latest, order):
    src = [S(0, "Song", added=D(2024)), S(1, "B", added=D(2022)), S(2, "Song as a video", added=D(2020))]
    ids = {0: T("a", "Song"), 1: T("b", "B"), 2: T("a", "Song")}
    plan, _ = build_plan(src, [], find=finds(lambda t: ids[t.row]), latest=latest)                       # found twice
    assert [s.spotify_id for s in plan.saves] == order
    src[2] = S(2, "Song", dur=260, added=D(2020))                                                 # another length
    plan, _ = build_plan(src, [], find=finds(lambda t: ids[t.row] if t.row < 2 else None, lambda t: ids[t.row], LENGTH),
                         latest=latest)
    assert [s.spotify_id for s in plan.saves] == order
    src[2] = S(2, "Song", added=D(2020))                                                          # already liked
    liked = [T("a", "Song", added="2026-11-20T10:00:00Z"), T("b", "B", added="2026-11-20T10:00:01Z")]
    plan, _ = build_plan(src, liked, latest=latest)
    assert [s.spotify_id for s in plan.saves] == order


def test_a_longer_video_on_another_channel_counts_for_the_date(tmp_path):
    """Only the lookup can read "Artist - Title" on a channel, so the plan goes by the lookup's reason."""
    f = Finder(Search(by_title={"Song": [T("a", "Song", artist="Artist")], "B": [T("b", "B")], "Song Artist": [T("a", "Song", artist="Artist")]}),
               tmp_path)
    src = [S(0, "Song", artist="Artist", added=D(2024)), S(1, "B", added=D(2022)),
           S(2, "Artist - Song", artist="Some Channel", dur=300, added=D(2020))]
    plan, _ = build_plan(src, [], find=f)
    assert [s.spotify_id for s in plan.saves] == ["a", "b"]
    assert [u["status"] for u in plan.unmatched] == ["COPY_USED_BY_REPEAT_ROW"]


def test_another_mix_or_release_does_not_move_a_song():
    src = [S(0, "Song", added=D(2024)), S(1, "B", added=D(2022)), S(2, "Song (Live)", added=D(2020))]
    ids = {0: T("a", "Song"), 1: T("b", "B")}
    plan, _ = build_plan(src, [], find=finds(lambda t: ids.get(t.row), lambda t: ids[0], MIX))
    assert [s.spotify_id for s in plan.saves] == ["b", "a"]
    src[2] = S(2, "Song", added=D(2020))
    src[2].spotify_id = "other-release"
    liked = [T("a", "Song", added="2026-11-20T10:00:00Z"), T("b", "B", added="2026-11-20T10:00:01Z")]
    assert [s.spotify_id for s in build_plan(src, liked)[0].saves] == ["b", "a"]


def test_liked_songs_are_not_looked_up():
    src = [S(0, "Song", "Z1"), S(1, "Song", "Z1")]
    plan, _ = build_plan(src, [T("a", "Song", "Z1", added="2026-11-20T10:00:00Z")],
                         find=lambda t: pytest.fail("looked up a liked song"))
    assert [s.spotify_id for s in plan.saves] == ["a"]


def test_found_song_that_is_already_liked_is_paired_not_added_or_removed():
    # Liked under another title and length, so matching calls it another version; search finds the same id.
    src = [S(0, "Song", "Z1")]
    liked = [T("a", "Song", "Z2", dur=300, added="2026-11-20T10:00:00Z")]
    plan, _ = build_plan(src, liked, since="2026-11-01", find=finds(lambda t: T("a", "Song", "Z1")))
    assert [(s.spotify_id, s.reason) for s in plan.saves] == [("a", "")] and plan.removals == []


def test_deleting_an_addition_row_skips_that_song(tmp_path):
    src = [S(0, "B", "Z2"), S(1, "A", "Z1")]
    plan, _ = build_plan(src, [T("b", "B", "Z2", added="2026-11-20T10:00:00Z")], find=finds(lambda t: T("a", "A", "Z1")))
    write_plan_files(plan, tmp_path)
    rows = list(csv.DictReader(open(tmp_path / "additions.csv")))
    assert [(r["spotify_id"], r["in_export"]) for r in rows] == [("a", "A - Mira Vale")]
    assert [s.spotify_id for s in reviewed_saves(plan, tmp_path)] == ["a", "b"]
    (tmp_path / "additions.csv").write_text("spotify_id\n")
    assert [s.spotify_id for s in reviewed_saves(plan, tmp_path)] == ["b"]


def test_summary_points_to_add_missing_until_it_is_used(tmp_path):
    src = [S(0, "Song", "Z1")]
    assert "--add-missing" in summary(build_plan(src, [])[0], tmp_path)
    text = summary(build_plan(src, [], find=finds(lambda t: None))[0], tmp_path)
    assert "--add-missing" not in text and "New likes: 0" in text


def test_demo_without_a_transfer(tmp_path, capsys):
    """An empty Spotify library: plan (through the fake daily limit), apply, verify."""
    args = ["--demo", "--workdir", str(tmp_path), "--yes"]
    assert main(["check", *args]) == 0
    state = json.loads((tmp_path / "fake_spotify.json").read_text())
    state["liked"], state["late_likes_pending"] = [], []
    (tmp_path / "fake_spotify.json").write_text(json.dumps(state))
    stops = 0
    while main(["plan", "--add-missing", *args]) == EXIT_QUOTA:
        stops += 1
        assert stops < 9
    assert stops                                          # it did stop, and carried on
    while main(["apply", *args]) == EXIT_QUOTA:
        pass
    assert main(["verify", *args]) == 0
    export = json.loads((tmp_path / "demo_export.json").read_text())
    liked = json.loads((tmp_path / "fake_spotify.json").read_text())["liked"]
    assert [t["title"] for t in liked] == [r["title"] for r in export]
    assert "24 new to your Liked Songs" in capsys.readouterr().out


def test_plan_output_gives_the_folder_with_every_file(tmp_path, capsys):
    main(["plan", "--demo", "--add-missing", "--workdir", str(tmp_path)])
    out = capsys.readouterr().out
    names = re.findall(r"(\S*?)(?:additions|removals|unmatched|overrides|plan)\.csv", out)
    assert len(names) >= 5 and set(names) == {f"{tmp_path}/"}
