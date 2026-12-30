# SPDX-License-Identifier: AGPL-3.0-or-later
import datetime as dt

import pytest

from songs_in_order.model import LikedTrack, SourceTrack
from songs_in_order.planner import build_plan, fill_dates

UTC = dt.timezone.utc


def S(row, title, isrc, added=None):
    return SourceTrack(row, title, "Mira Vale", "Low Tide", isrc, 200, added=added)


def L(i, title, isrc, added, artist="Mira Vale"):
    return LikedTrack(i, added, title, artist, "Low Tide", isrc, 200)


def burst(n, start="2026-11-20T10:00:"):
    return [f"{start}{k:02d}Z" for k in range(n)]


def test_dated_plan_interleaves_and_respects_cutoff():
    src = [S(0, "C", "Z3", dt.datetime(2024, 1, 1, tzinfo=UTC)),
           S(1, "B", "Z2", dt.datetime(2020, 1, 1, tzinfo=UTC)),
           S(2, "A", "Z1", dt.datetime(2018, 1, 1, tzinfo=UTC))]
    t = burst(3)
    liked = [L("c", "C", "Z3", t[2]), L("b", "B", "Z2", t[1]), L("a", "A", "Z1", t[0]),
             L("organic", "Mid", "Q1", "2022-05-05T00:00:00Z", artist="Other"),
             L("ancient", "Old", "Q2", "2015-05-05T00:00:00Z", artist="Other")]
    plan = build_plan(src, liked, since="2026-11-01")
    assert [s.spotify_id for s in plan.saves] == ["a", "b", "organic", "c"]
    assert plan.untouched == 1 and plan.mode == "dated"


def test_order_only_plan_and_removals_after_since():
    src = [S(0, "B", "Z2"), S(1, "A", "Z1")]
    liked = [L("a2", "A", "Z1", "2026-11-25T10:00:00Z"), L("b", "B", "Z2", "2026-11-20T10:00:01Z"),
             L("a", "A", "Z1", "2026-11-20T10:00:00Z"), L("a_old", "A", "Z1", "2016-01-01T00:00:00Z")]
    plan = build_plan(src, liked, since="2026-11-01")
    assert plan.mode == "order-only"
    assert [s.spotify_id for s in plan.saves] == ["a_old", "b"]     # keeper = older like, then file order
    assert sorted(s.spotify_id for s in plan.removals) == ["a", "a2"]


def test_no_removals_without_burst_or_since():
    src = [S(0, "A", "Z1")]
    liked = [L("a", "A", "Z1", "2026-11-20T10:00:00Z"), L("a2", "A", "Z1", "2026-11-21T10:00:00Z")]
    plan = build_plan(src, liked)
    assert plan.since == "" and plan.removals == []


def test_overrides_add_unliked_song(tmp_path):
    (tmp_path / "overrides.csv").write_text("source_row,spotify_id\n0,newid\n")
    plan = build_plan([S(0, "Missing", "Z9")], [], overrides=tmp_path / "overrides.csv")
    assert [s.spotify_id for s in plan.saves] == ["newid"] and plan.unmatched == []


def test_fill_dates_keeps_order():
    a = dt.datetime(2020, 1, 1, tzinfo=UTC)
    src = [S(0, "x", "1", None), S(1, "y", "2", a), S(2, "z", "3", None)]
    assert fill_dates(src) == 2
    assert src[0].added > src[1].added > src[2].added


def test_keep_before_protects_old_likes_in_order_only_mode():
    src = [S(0, "B", "Z2"), S(1, "A", "Z1")]
    liked = [L("b", "B", "Z2", "2026-11-20T10:00:01Z"), L("a_old", "A", "Z1", "2015-01-01T00:00:00Z"),
             L("a_dup", "A", "Z1", "2014-06-01T00:00:00Z")]
    plan = build_plan(src, liked, since="2010-01-01")
    assert [s.spotify_id for s in plan.saves] == ["a_dup", "b"]   # without the flag, a 2014 like is re-saved
    plan = build_plan(src, liked, since="2010-01-01", keep_before="2016-05-12")
    assert [s.spotify_id for s in plan.saves] == ["b"] and plan.removals == []
    assert plan.untouched == 2 and plan.cutoff.startswith("2016-05-12")


def test_fill_dates_below_the_oldest_date():
    src = [S(0, "x", "1", dt.datetime(2020, 1, 1, tzinfo=UTC)), S(1, "y", "2"), S(2, "z", "3")]
    assert fill_dates(src) == 2
    assert src[0].added > src[1].added > src[2].added


@pytest.mark.parametrize("added", [None, dt.datetime(2020, 1, 1, tzinfo=UTC)])
def test_overrides_replace_a_match_with_a_song_not_liked_yet(tmp_path, added):
    (tmp_path / "overrides.csv").write_text("source_row,spotify_id\n0,newid\n")
    liked = [L("a", "A", "Z1", "2026-11-20T10:00:00Z")]
    plan = build_plan([S(0, "A", "Z1", added)], liked, since="2026-11-01", overrides=tmp_path / "overrides.csv")
    assert [s.spotify_id for s in plan.saves] == ["newid"]
    assert [s.spotify_id for s in plan.removals] == ["a"]
