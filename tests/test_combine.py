# SPDX-License-Identifier: AGPL-3.0-or-later
"""Several exports as one source: repeated --source."""
import csv
import datetime as dt
import json
import pathlib

import pytest

from songs_in_order.applier import EXIT_QUOTA
from songs_in_order.cli import main
from songs_in_order.combine import combine
from songs_in_order.loader import ExportError, load_export
from songs_in_order.lookup import Finder
from songs_in_order.model import LikedTrack, SourceTrack
from songs_in_order.planner import build_plan

FIX = pathlib.Path(__file__).parent / "fixtures"


def day(y, m=1, d=1):
    return dt.datetime(y, m, d, tzinfo=dt.timezone.utc)


def S(row, title, added=None, isrc="", artist="Mira Vale", dur=200, spotify_id=""):
    return SourceTrack(row, title, artist, "Low Tide", isrc, dur, added=added, spotify_id=spotify_id)


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    return str(path)


def test_exports_are_interleaved_by_date_and_renumbered():
    rows, same = combine([("a", [S(0, "D", day(2024)), S(1, "B", day(2020))]),
                          ("b", [S(0, "C", day(2022)), S(1, "A", day(2018))])])
    assert [(r.row, r.title) for r in rows] == [(0, "D"), (1, "C"), (2, "B"), (3, "A")] and same == 0


@pytest.mark.parametrize("flip", [False, True])
def test_a_song_in_two_exports_is_kept_once_at_its_first_like(flip):
    parts = [("yt", [S(0, "Mira Vale - Song (Official Video)", day(2024), artist="Mira Vale - Topic", dur=201)]),
             ("tidal", [S(0, "Song", day(2019), isrc="Z1")])]
    rows, same = combine(parts[::-1] if flip else parts)
    assert same == 1 and [(r.title, r.isrc, r.added) for r in rows] == [("Song", "Z1", day(2019))]
    parts[0][1][0].added, parts[1][1][0].added = day(2019), day(2024)
    rows, _ = combine(parts[::-1] if flip else parts)
    assert [(r.title, r.isrc, r.added) for r in rows] == [("Song", "Z1", day(2019))]


def test_other_versions_and_repeats_in_one_export_stay_separate():
    rows, same = combine([("a", [S(0, "Song", day(2024)), S(1, "Song", day(2023))]), ("b", [S(0, "Song (Live)", day(2020))])])
    assert len(rows) == 3 and same == 0


def test_titles_that_normalize_to_nothing_are_not_taken_for_the_same_song():
    a, b = S(0, "夜", day(2020), artist="誰か"), S(0, "桜", day(2021), artist="別人")
    assert len(combine([("a", [a]), ("b", [b])])[0]) == 2


def test_partly_dated_export_is_filled_and_undated_one_is_refused():
    rows, _ = combine([("a", [S(0, "C", day(2022)), S(1, "B"), S(2, "A", day(2020))]), ("b", [S(0, "X", day(2021))])])
    assert [r.title for r in rows] == ["C", "X", "B", "A"]
    with pytest.raises(ExportError) as e:
        combine([("a.json", [S(0, "A", day(2020))]), ("b.json", [S(0, "B")])])
    assert "b.json" in str(e.value) and "a.json" not in str(e.value) and "dates" in str(e.value)


def test_spotify_id_pairs_with_that_exact_like():
    liked = [LikedTrack("other", "2026-12-08T10:00:01Z", "Song", "Mira Vale", "Low Tide", "Z1", 200, True),
             LikedTrack("mine", "2026-12-08T10:00:00Z", "Song", "Mira Vale", "Elsewhere", "Z2", 260)]
    plan, _ = build_plan([S(0, "Song", day(2020), spotify_id="mine")], liked, since="2027-01-01")
    assert [s.spotify_id for s in plan.saves] == ["mine"]


def test_known_spotify_id_is_added_without_a_search(tmp_path):
    f = Finder(None, tmp_path)                    # any search would fail
    assert f(S(0, "Song", spotify_id="mine")).found.id == "mine"


def test_spotify_ids_and_an_earlier_plan_can_be_read(tmp_path):
    rows, _ = load_export(FIX / "export.json")
    assert [r.spotify_id for r in rows] == [r.track_id for r in rows]              # platform: spotify
    assert load_export(FIX / "export_ytmusic.json")[0][0].spotify_id == ""
    p = write(tmp_path / "plan.csv", [
        dict(step=1, kind="remove", spotify_id="x", title="Extra", artist="M", source_row="", real_date="2026-01-01T00:00:00Z"),
        dict(step=2, kind="save", spotify_id="a", title="Old", artist="M", source_row="", real_date="2019-01-01T00:00:00Z"),
        dict(step=3, kind="save", spotify_id="b", title="New", artist="M", source_row="", real_date="2020-01-01T00:00:00Z")])
    rows, info = load_export(p)
    assert [(r.row, r.spotify_id, r.added) for r in rows] == [(0, "b", day(2020)), (1, "a", day(2019))]
    assert any("oldest first" in w for w in info.warnings) and info.rows == 2


def test_tidal_dates_go_to_the_one_undated_export(tmp_path, capsys):
    a = write(tmp_path / "tidal.csv", [dict(title="New", artist="M", isrc="1"), dict(title="Old", artist="M", isrc="2")])
    b = write(tmp_path / "yt.csv", [dict(title="Mid", artist="M", isrc="3", addedDate="2020-01-01 10:00")])
    args = ["check", "--source", b, "--source", a, "--workdir", str(tmp_path)]
    with pytest.raises(ExportError):
        main(args)
    (tmp_path / "dates.csv").write_text("source_row,added_utc\n0,2022-01-01T00:00:00Z\n1,2018-01-01T00:00:00Z\n")
    assert main(args) == 0
    assert "Combined: 3 songs from 2 exports (oldest like 2018-01-01, newest 2022-01-01)" in capsys.readouterr().out


def test_combined_exports_end_to_end_in_the_demo(tmp_path):
    """Two exports with one song in common: the rebuilt library is in one like order."""
    A = [("A5", 2025), ("Both", 2023), ("A3", 2021), ("A1", 2018)]
    B = [("B4", 2024), ("Both", 2022), ("B2", 2019)]
    files = [write(tmp_path / f"{n}.csv", [dict(title=t, artist="Mira Vale", album="", isrc="", id=t, duration=200,
                                                addedDate=f"{y}-01-01 10:00") for t, y in rows])
             for n, rows in (("a", A), ("b", B))]
    args = ["--demo", "--workdir", str(tmp_path / "w"), "--source", files[0], "--source", files[1], "--yes"]
    assert main(["plan", "--add-missing", *args]) == 0
    while main(["apply", *args]) == EXIT_QUOTA:
        pass
    assert main(["verify", *args]) == 0
    liked = [t["title"] for t in json.loads((tmp_path / "w" / "fake_spotify.json").read_text())["liked"]]
    # the rebuilt songs are on top; below them the demo library keeps older likes and extra copies of its own
    plan = json.loads((tmp_path / "w" / "plan.json").read_text())
    ours = [t for t in liked[:len(plan["saves"])] if t in {"A5", "B4", "A3", "Both", "B2"}]
    assert ours == ["A5", "B4", "Both", "A3", "B2"]


def test_dates_takes_one_export(tmp_path):
    with pytest.raises(SystemExit) as e:
        main(["dates", "--source", "a", "--source", "b", "--workdir", str(tmp_path)])
    assert "one" in str(e.value)


def test_two_different_spotify_tracks_are_never_joined():
    rows, same = combine([("a", [S(0, "Song", day(2020), spotify_id="x")]), ("b", [S(0, "Song", day(2021), spotify_id="y")])])
    assert [r.spotify_id for r in rows] == ["y", "x"] and same == 0


def test_a_plan_is_not_its_own_source(tmp_path):
    """Its run log would make apply skip songs, and plan would overwrite the source."""
    args = ["--demo", "--workdir", str(tmp_path)]
    assert main(["plan", *args]) == 0
    with pytest.raises(SystemExit) as e:
        main(["plan", *args, "--source", str(tmp_path / "plan.csv")])
    assert "--workdir" in str(e.value)
    assert main(["plan", "--demo", "--workdir", str(tmp_path / "new"), "--source", str(tmp_path / "plan.csv")]) == 0


@pytest.mark.parametrize("flip", [False, True])
def test_latest_like_can_be_kept_instead(flip):
    parts = [("a", [S(0, "Song", day(2019), isrc="Z1")]), ("b", [S(0, "Song", day(2024))]), ("c", [S(0, "Song", day(2021))])]
    rows, same = combine(parts[::-1] if flip else parts, latest=True)
    assert same == 2 and [(r.isrc, r.added) for r in rows] == [("Z1", day(2024))]


def test_latest_like_from_the_command_line(tmp_path, capsys):
    files = [write(tmp_path / f"{n}.csv", [dict(title="Both", artist="M", isrc="1", addedDate=f"{y}-01-01 10:00")])
             for n, y in (("a", 2019), ("b", 2024))]
    args = ["check", "--source", files[0], "--source", files[1], "--workdir", str(tmp_path)]
    assert main(args) == 0
    assert "oldest like 2019-01-01" in (out := capsys.readouterr().out) and "kept once at the first like" in out
    assert main([*args, "--latest-like"]) == 0
    assert "oldest like 2024-01-01" in (out := capsys.readouterr().out) and "kept once at the latest like" in out
