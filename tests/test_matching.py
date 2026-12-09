# SPDX-License-Identifier: AGPL-3.0-or-later
from songs_in_order.matching import EXTRA, KEEP, ONLY, OTHER, match, title_parts
from songs_in_order.model import LikedTrack, SourceTrack


def L(i, title, isrc, dur=200, explicit=False, added="2026-11-20T10:00:00Z", artist="Mira Vale", album="Low Tide"):
    return LikedTrack(i, added, title, artist, album, isrc, dur, explicit)


def test_title_parts_drop_filler_keep_mix():
    assert title_parts("Song (Remastered 2011)") == ("song", frozenset())
    assert title_parts("Song (feat. X) - Club Remix") == ("song", frozenset({"club remix"}))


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
