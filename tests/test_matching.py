# SPDX-License-Identifier: AGPL-3.0-or-later
import pytest

from songs_in_order.matching import EXTRA, KEEP, ONLY, OTHER, artist_set, match, title_parts
from songs_in_order.model import LikedTrack, SourceTrack
from songs_in_order.words import in_words, spellings


def L(i, title, isrc, dur=200, explicit=False, added="2026-11-20T10:00:00Z", artist="Mira Vale", album="Low Tide"):
    return LikedTrack(i, added, title, artist, album, isrc, dur, explicit)


def test_title_parts_drop_filler_keep_mix():
    assert title_parts("Song (Remastered 2011)") == ("song", frozenset())
    assert title_parts("Song (feat. X) - Club Remix") == ("song", frozenset({"club remix"}))


def test_featured_artists_are_not_part_of_the_title_or_mix():
    assert title_parts("Song ft. Ada Quill") == ("song", frozenset())
    assert title_parts("Song (Club Remix ft. Ada Quill) (Visualizer)") == ("song", frozenset({"club remix"}))


def test_numbers_in_words_equal_numbers_in_symbols():
    assert title_parts("ONE PERCENT") == title_parts("1%") == title_parts("One Per Cent")
    assert title_parts("1%") != title_parts("One") and title_parts("Someone")[0] == "someone"


def test_letters_that_do_not_decompose():
    assert title_parts("Søster Æble") == title_parts("Soster Aeble") == ("soster aeble", frozenset())


def test_joined_artists_pair_but_other_artists_do_not():
    src = [SourceTrack(0, "Song", "Mira Vale & Ada Quill", duration=200)]
    assert match(src, [L("a", "Song", "", artist="Ada Quill")]).keeper == {0: 0}
    assert match(src, [L("a", "Song", "", artist="Mira")]).keeper == {}


def test_explicit_preferred_extra_copy_and_remix():
    src = [SourceTrack(0, "Paper Lanterns", "Mira Vale", "Low Tide", "ZZ1", 200),
           SourceTrack(1, "Glasshouse", "Mira Vale", "Low Tide", "ZZ2", 202)]
    liked = [L("clean", "Paper Lanterns", "ZZ1x", album="Low Tide (Clean)"),
             L("expl", "Paper Lanterns", "ZZ1", explicit=True),
             L("remix", "Glasshouse (Club Remix)", "ZZ9", dur=297),
             L("other", "Unrelated", "ZZ7", artist="Someone")]
    m = match(src, liked)
    assert liked[m.keeper[0]].id == "expl"
    assert m.role[0] == EXTRA and m.role[1] == KEEP and m.role[2] == OTHER and m.role[3] == ONLY
    assert m.status(1) == "ONLY_OTHER_VERSION_LIKED"


def test_older_like_wins_a_tie():
    src = [SourceTrack(0, "Song", "Mira Vale", "Low Tide", "ZZ1", 200)]
    liked = [L("new", "Song", "ZZ1", added="2026-11-20T10:00:00Z"), L("old", "Song", "ZZ1", added="2015-01-01T00:00:00Z")]
    m = match(src, liked)
    assert liked[m.keeper[0]].id == "old"


def test_youtube_channel_names_and_video_titles_match_without_isrc():
    from songs_in_order.matching import KEEP, match
    from songs_in_order.model import LikedTrack, SourceTrack
    src = [SourceTrack(0, "Northbound", "Oskar Lind - Topic", duration=245),
           SourceTrack(1, "Mira Vale - Paper Lanterns (Official Video)", "Mira Vale", duration=214),
           SourceTrack(2, "Paper Lanterns - Radio Edit", "Mira Vale", duration=180)]
    liked = [LikedTrack("n", "2026-12-12T10:00:00Z", "Northbound", "Oskar Lind", duration=246),
             LikedTrack("p", "2026-12-12T10:00:01Z", "Paper Lanterns", "Mira Vale", duration=214)]
    m = match(src, liked)
    assert m.keeper == {0: 0, 1: 1} and m.role == {0: KEEP, 1: KEEP}
    assert m.status(2) == "ONLY_OTHER_VERSION_LIKED"      # a radio edit is still not the album mix


def test_the_title_as_written_is_searched_first():
    assert spellings("One Percent") == ["One Percent", "1%", "1"]
    assert spellings("Hello") == ["Hello"]


@pytest.mark.parametrize("short, words", [
    ("Song, Pt. II", "Song (Part Two)"), ("Vol. 3", "Volume Three"), ("Part I", "Part 1"), ("Henry VIII", "Henry 8"),
    ("No. 5", "Number Five"), ("21st Street", "Twenty-First St."), ("'80s Girl", "Eighties Girl"), ("80's Girl", "Eighties Girl"),
    ("Rock 'n' Roll", "Rock & Roll"), ("Salt + Rain", "Salt and Rain"), ("Tide vs. Moon", "Tide versus Moon"),
    ("St. Ada", "Saint Ada"), ("Harbour St.", "Harbour Street"), ("Dr. Vale", "Doctor Vale"), ("Quill Dr.", "Quill Drive"),
    ("R U There", "Are You There"), ("$100 Bill", "One Hundred Dollars Bill"), ("90°", "Ninety Degrees"), ("N.O.V.A.", "NOVA"),
    ("w/ You", "With You"), ("Merry Xmas", "Merry Christmas"), ("100%", "One Hundred Per Cent")])
def test_short_forms_equal_their_words(short, words):
    assert title_parts(short) == title_parts(words)


@pytest.mark.parametrize("a, b", [
    ("Song, Pt. 1", "Song, Pt. 2"), ("Song (Pt. 1)", "Song (Pt. 2)"), ("Song (Pt. 2)", "Song"), ("2 Late", "Too Late"),
    ("4 You", "For You"), ("I", "One"), ("Ave Maria", "Avenue Maria"), ("No One", "Number One"), ("1999", "99")])
def test_different_titles_stay_different(a, b):
    assert title_parts(a) != title_parts(b)


def test_short_forms_in_a_mix_name():
    assert title_parts("Song (Club Rmx)") == title_parts("Song (Club Remix)") == ("song", frozenset({"club remix"}))
    assert title_parts("Song (Inst.)") == title_parts("Song - Instrumental")


def test_every_number_and_ordinal_is_spelled():
    assert [in_words(x) for x in ("0", "12", "40", "99", "100", "101", "1999")] == [
        "zero", "twelve", "forty", "ninety nine", "one hundred", "101", "1999"]
    assert [in_words(x) for x in ("1st", "2nd", "3rd", "5th", "8th", "9th", "11th", "12th", "20th", "42nd")] == [
        "first", "second", "third", "fifth", "eighth", "ninth", "eleventh", "twelfth", "twentieth", "forty second"]


@pytest.mark.parametrize("ours, theirs", [
    ("MiraValeVEVO", "Mira Vale"), ("Mira Vale Official", "Mira Vale"), ("Mira Vale TV", "Mira Vale"), ("Mira Vale TV", "Mira Vale TV"),
    ("Gentle Machines", "The Gentle Machines"), ("Mira Vale x Ada Quill", "Mira Vale, Ada Quill"),
    ("Mira Vale vs. Ada Quill", "Ada Quill"), ("Mira Vale (feat. Ada Quill)", "Mira Vale"), ("Salt + The Rain", "Salt & the Rain"),
    ("Salt, Rain & Tide", "Salt Rain and Tide"), ("Mira The Maker", "Mira, The Maker"), ("Mi$ty Vale", "Misty Vale"),
    ("M!ra Vale", "Mira Vale"), ("Quill-Z", "Quill Z"), ("Dr. Quill", "Doctor Quill"), ("2 Tides", "Two Tides"), ("M.V.Q.", "MVQ")])
def test_one_artist_written_two_ways(ours, theirs):
    assert artist_set(ours) & artist_set(theirs)


@pytest.mark.parametrize("a, b", [
    ("Mira Vale & Friends", "Ada Quill & Friends"), ("Mira and the Band", "Ada and the Band"), ("Mira Vale", "Mira Quill"),
    ("Mira", "Mira Vale"), ("DJ Vale", "Vale"), ("Mira Vale (2)", "Mira Vale"), ("The The", "")])
def test_other_artists_stay_apart(a, b):
    assert not artist_set(a) & artist_set(b)
