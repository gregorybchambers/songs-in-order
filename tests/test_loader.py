# SPDX-License-Identifier: AGPL-3.0-or-later
import datetime as dt
import json
import pathlib

import pytest

from songs_in_order.loader import ExportError, load_export

FIX = pathlib.Path(__file__).parent / "fixtures"


def test_csv_with_bom_aliases_and_unknown_columns():
    rows, info = load_export(FIX / "export.csv")
    assert info.format == "csv" and info.rows == 3 and info.dated_rows == 0
    assert "somethingNew" in info.columns                       # unknown column ignored, but logged
    assert rows[0].title == "Paper Lanterns" and rows[0].track_id == "1001" and rows[0].row == 0
    assert rows[2].artist == "Oskar Lind, Ada Quill" and rows[2].duration == 245


def test_json_unix_dates_and_position():
    rows, info = load_export(FIX / "export.json")
    assert info.format == "json" and info.dated_rows == 2
    assert rows[0].added == dt.datetime.fromtimestamp(1790000000, dt.timezone.utc)
    assert rows[0].track_id == "demo00000000000000001"


def test_csv_dates_are_local_minutes():
    rows, _ = load_export(FIX / "export_dated.csv", csv_tz=dt.timezone(dt.timedelta(hours=1)))
    # the same like as export.json row 0, which is 14:13:20 UTC; CSV shows 15:13 at UTC+1
    assert rows[0].added == dt.datetime(2026, 9, 21, 14, 13, tzinfo=dt.timezone.utc)


def test_missing_required_field_names_it(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text(json.dumps([{"name": "x", "duration": "1"}]))
    with pytest.raises(ExportError) as e:
        load_export(p)
    assert "artist" in str(e.value) and "isrc or track id" in str(e.value)


def test_unsupported_extension(tmp_path):
    p = tmp_path / "x.xml"
    p.write_text("<a/>")
    with pytest.raises(ExportError):
        load_export(p)


def test_soundiiz_youtube_music_export_loads_without_isrc():
    # synthetic rows; keys as in a real Soundiiz YouTube Music export: platform ytmusic,
    # no isrc, no position, unix addedDate
    rows, info = load_export(FIX / "export_ytmusic.json")
    assert info.rows == 3 and info.isrc_rows == 0 and info.dated_rows == 3
    assert info.services == {"ytmusic": 3}
    assert rows[2].added == dt.datetime.fromtimestamp(1794000000, dt.timezone.utc)
    assert [r.track_id for r in rows] == ["zzDemoVid01", "zzDemoVid02", "zzDemoVid03"]
    assert rows[1].isrc == "" and rows[2].isrc == "" and rows[0].duration == 214


def test_a_date_it_cannot_read_is_named(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("title,artist,isrc,addedDate\nSong,Mira Vale,Z1,12/25/2020\n")
    with pytest.raises(SystemExit, match='"12/25/2020", the like date of "Song"'):
        load_export(path)
