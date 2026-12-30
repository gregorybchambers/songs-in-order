# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Load a source export (Soundiiz JSON or CSV) into SourceTrack rows.

Soundiiz publishes no schema or version for its exports, so fields are mapped by
name with aliases, unknown fields are ignored, and a missing required field stops
with a message naming it. Row order is like order, newest first. The plan.csv of an
earlier rebuild can be read too: it holds that rebuild's order, dates and Spotify ids.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import pathlib
from collections import Counter

from .model import UTC, ExportInfo, SourceTrack, iso, parse_iso

ALIASES = {
    "title": ("title", "name", "track", "trackName"),
    "artist": ("artist", "artists", "artistName"),
    "artist_link": ("artistLink",),
    "album": ("album", "albumName"),
    "isrc": ("isrc",),
    "duration": ("duration", "durationSeconds"),
    "track_id": ("id", "trackId", "track_id"),
    "spotify_id": ("spotify_id", "spotifyId"),
    "added": ("addedDate", "added_at", "addedAt", "dateAdded", "real_date", "real_added_utc"),
    "position": ("position",),
    "platform": ("platform",),
}


class ExportError(SystemExit):
    pass


def _pick(row: dict, key: str):
    for name in ALIASES[key]:
        if name in row and row[name] not in (None, ""):
            return row[name]
    return None


def _has(columns: set, key: str) -> bool:
    return any(a in columns for a in ALIASES[key])


def _no_zone(v) -> bool:
    s = str(v or "").strip()
    return len(s) == 16 and s[10] == " "             # Soundiiz CSV: 'YYYY-MM-DD HH:MM', local time


def _parse_date(v, csv_tz: dt.tzinfo | None) -> dt.datetime | None:
    if v in (None, ""):
        return None
    s = str(v).strip()
    if s.isdigit():                                  # Soundiiz JSON: unix seconds
        return dt.datetime.fromtimestamp(int(s), UTC)
    if _no_zone(s):
        d = dt.datetime.strptime(s, "%Y-%m-%d %H:%M")
        return d.replace(tzinfo=csv_tz or UTC).astimezone(UTC)
    return parse_iso(s)


def _rows(path: pathlib.Path) -> tuple[str, list[dict]]:
    if path.suffix.lower() == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as e:
            raise ExportError(f"{path}: this isn't complete JSON ({e}). Download the export again.")
        if isinstance(data, dict):                   # tolerate a wrapper object
            data = next((v for v in data.values() if isinstance(v, list)), [])
        if not isinstance(data, list):
            raise ExportError(f"{path}: expected a JSON list of tracks")
        return "json", [r for r in data if isinstance(r, dict)]
    if path.suffix.lower() in (".csv", ".txt"):
        with open(path, encoding="utf-8-sig", newline="") as f:
            return "csv", list(csv.DictReader(f))
    raise ExportError(f"{path}: unsupported file type (use .json or .csv)")


def load_export(path: str | pathlib.Path, csv_tz: dt.tzinfo | None = None) -> tuple[list[SourceTrack], ExportInfo]:
    path = pathlib.Path(path)
    if not path.exists():
        raise ExportError(f"Export not found: {path}")
    fmt, raw = _rows(path)
    if not raw:
        raise ExportError(f"{path}: there are no songs in this file. Select the songs before you export, and try again.")
    columns = sorted({k for r in raw for k in r})
    cols = set(columns)
    missing = [k for k in ("title", "artist") if not _has(cols, k)]
    if not any(_has(cols, k) for k in ("isrc", "track_id", "spotify_id")):
        missing.append("isrc or track id")
    if missing:
        raise ExportError(f"{path}: required field(s) missing: {', '.join(missing)}. Columns found: {', '.join(columns)}")

    warnings = []
    raw = [r for r in raw if r.get("kind") != "remove"]       # plan.csv: songs that rebuild took out
    if raw and _has(cols, "position"):               # JSON carries position; trust it over file order if present
        try:
            raw = sorted(raw, key=lambda r: int(_pick(r, "position") or 0))
        except ValueError:
            warnings.append("position field is not numeric; using file order")
    tracks = []
    for i, r in enumerate(raw):
        title, artist = _pick(r, "title"), _pick(r, "artist")
        if not title:
            warnings.append(f"row {i}: blank title, skipped")
            continue
        try:
            dur = int(float(_pick(r, "duration") or 0))
        except ValueError:
            dur = 0
        date = _pick(r, "added")
        try:
            added = _parse_date(date, csv_tz)
        except ValueError:
            raise ExportError(f"{path}: \"{date}\", the like date of \"{title}\", is not a date it can read. Write every date "
                              "like 2026-11-20 18:30, or delete the date column to use the order of the file.")
        track_id = str(_pick(r, "track_id") or "")
        on_spotify = str(_pick(r, "platform") or "").lower() == "spotify"
        tracks.append(SourceTrack(
            row=len(tracks), title=str(title), artist=str(artist or ""), album=str(_pick(r, "album") or ""),
            isrc=str(_pick(r, "isrc") or "").upper(), duration=dur, track_id=track_id,
            spotify_id=str(_pick(r, "spotify_id") or (track_id if on_spotify else "")),
            artist_link=str(_pick(r, "artist_link") or ""),
            added=added))
    keys = Counter((t.isrc or t.track_id or t.spotify_id or t.title.lower()) for t in tracks)
    dups = sum(c - 1 for c in keys.values() if c > 1)
    if dups:
        warnings.append(f"{dups} repeated rows (same ISRC or id); kept, each is matched on its own")
    if csv_tz is None and any(_no_zone(_pick(r, "added")) for r in raw):
        warnings.append("its dates don't say their time zone, so they are read as UTC. If they are in your local time, "
                        "add --csv-tz, such as --csv-tz Europe/Paris, to check and plan")
    dated = [t for t in tracks if t.added]
    if dated:
        breaks = sum(1 for a, b in zip(dated, dated[1:]) if a.added < b.added)
        if 2 * breaks > len(dated) - 1:
            tracks.reverse()
            for n, t in enumerate(tracks):
                t.row = n
            warnings.append("the file is oldest first; read in reverse")
        elif breaks:
            warnings.append(f"{breaks} rows are dated newer than the row above them; dates win over file order")
    info = ExportInfo(
        path=str(path), format=fmt, columns=columns, rows=len(tracks), dated_rows=len(dated),
        isrc_rows=sum(1 for t in tracks if t.isrc),
        oldest=iso(min(t.added for t in dated)) if dated else "",
        newest=iso(max(t.added for t in dated)) if dated else "",
        services=dict(Counter(str(_pick(r, "platform") or "unknown") for r in raw)), warnings=warnings)
    return tracks, info


def describe(info: ExportInfo) -> str:
    lines = [
        f"Export: {info.path}",
        f"  format: {info.format}; columns: {', '.join(info.columns)}",
        f"  rows: {info.rows}; services: {', '.join(f'{k} {v}' for k, v in info.services.items())}",
        f"  with ISRC: {info.isrc_rows} ({100 * info.isrc_rows // max(info.rows, 1)}%)",
        f"  with like date: {info.dated_rows}" + (f" (oldest {info.oldest[:10]}, newest {info.newest[:10]})"
            if info.dated_rows else
            "  (order only: songs keep their order, but can't be interleaved with Spotify likes by date)"),
    ]
    lines += [f"  note: {w}" for w in info.warnings]
    return "\n".join(lines)
