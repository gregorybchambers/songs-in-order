# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Demo data: a fictional export and a fake Spotify library that exercise every path.

Everything here is made up: song titles, artists, ISRCs and ids. With --source, the fake
library is generated from the user's own export instead, so they can watch their order
(and dates, where the file has them) flow through plan and apply, still offline.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import pathlib

from .loader import load_export
from .model import UTC, SourceTrack, iso

TODAY = dt.datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
TRANSFER = dt.datetime(2026, 11, 20, 10, 0, tzinfo=UTC)
SECOND_RUN = dt.datetime(2026, 11, 25, 21, 0, tzinfo=UTC)

# (title, artist, album, seconds) all fictional
SONGS = [
    ("Paper Lanterns", "Mira Vale", "Low Tide", 214), ("Static Bloom", "The Gentle Machines", "Signal", 198),
    ("Northbound", "Oskar Lind", "Northbound", 245), ("Copper Sky", "Juniper Hall", "Weathervane", 231),
    ("Night Bus Home", "Ada Quill", "Late Routes", 187), ("Glasshouse", "Mira Vale", "Low Tide", 202),
    ("Slow Orbit", "Tessellate", "Slow Orbit", 263), ("Kite String", "Rue & The Pines", "Field Notes", 176),
    ("Lemon Haze", "Sunny Okafor", "Citrus", 209), ("Second Wind", "The Gentle Machines", "Signal", 221),
    ("Velvet Hours", "Noor Amari", "Afterglow", 240), ("Pocket Map", "Ada Quill", "Late Routes", 168),
    ("Undertow", "Juniper Hall", "Weathervane", 256), ("Foxglove", "Tessellate", "Bloomfield", 233),
    ("Echo Park Steps", "Oskar Lind", "Postcards", 199), ("Satellite Heart", "Noor Amari", "Afterglow", 227),
    ("Rainmaker", "Sunny Okafor", "Citrus", 218), ("Blue Hour", "Mira Vale", "Blue Hour", 250),
    ("Tin Roof", "Rue & The Pines", "Field Notes", 182), ("Open Water", "Oskar Lind", "Northbound", 274),
    ("Midnight Arcade", "Tessellate", "Slow Orbit", 205), ("Honeycomb", "Juniper Hall", "Honeycomb", 191),
    ("Long Way Round", "Ada Quill", "Long Way Round", 238), ("First Light", "The Gentle Machines", "First Light", 226),
]
OLD_SPOTIFY = [("Harbour Lights", "Wren Calloway", "Before", 210, "2015-03-14T19:20:00Z"),
               ("Chalk Lines", "Ivo Brandt", "Sketches", 189, "2015-09-02T08:11:00Z"),
               ("Driftwood", "Wren Calloway", "Before", 244, "2016-01-23T22:45:00Z")]
ORGANIC = [("Sunday Static", "Pell Merrin", "Weekdays", 201, "2020-06-07T16:02:00Z"),
           ("Brass Moon", "Lio Santos", "Brass Moon", 223, "2023-02-18T21:40:00Z"),
           ("Quiet Engine", "Pell Merrin", "Weekdays", 236, "2026-12-01T09:15:00Z")]
LATE = [("Late Night Errand", "Ada Quill", "Late Routes", 177)]


def _id(*parts) -> str:
    return "demo" + hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:18]


def _isrc(*parts) -> str:
    return "ZZDEM" + str(int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest(), 16))[:7]


def _like(title, artist, album, dur, isrc, added, explicit=False, salt="") -> dict:
    return {"id": _id(title, artist, album, dur, explicit, salt), "added_at": added, "title": title,
            "artist": artist, "album": album, "isrc": isrc, "duration": dur, "explicit": explicit}


def builtin_export() -> list[dict]:
    """Soundiiz-style JSON rows, newest like first, dated 2017-2026."""
    n = len(SONGS)
    start, end = dt.datetime(2017, 4, 1, 18, 0, tzinfo=UTC), dt.datetime(2026, 10, 30, 20, 0, tzinfo=UTC)
    rows = []
    for k, (title, artist, album, dur) in enumerate(SONGS):          # k = 0 is the oldest
        when = start + (end - start) * k / (n - 1)
        rows.append({"platform": "demo", "type": "track", "id": str(100000 + k), "title": title,
                     "artist": artist, "album": album, "isrc": _isrc(title, artist), "duration": str(dur),
                     "addedDate": str(int(when.timestamp()))})
    rows.reverse()
    for i, r in enumerate(rows):
        r["position"] = str(i)
    return rows


def fake_library(source: list[SourceTrack], daily_limit: int | None = None) -> dict:
    """A messy post-transfer library built from the source rows."""
    n = len(source)
    liked, catalog = [], {}
    when = lambda base, k: iso(base + dt.timedelta(seconds=k))
    cutoff = min((t.added for t in source if t.added), default=dt.datetime(2017, 1, 1, tzinfo=UTC))
    for title, artist, album, dur, added in OLD_SPOTIFY:
        if added >= iso(cutoff):
            added = iso(cutoff - dt.timedelta(days=400))
        liked.append(_like(title, artist, album, dur, _isrc(title, artist), added))
    for title, artist, album, dur, added in ORGANIC:
        if added < iso(cutoff):
            continue
        liked.append(_like(title, artist, album, dur, _isrc(title, artist), added))
    small = n <= 40
    picks = lambda r, mod, hit, few: (r in few) if small else (r % mod == hit)
    for k, t in enumerate(reversed(source)):        # the transfer saves oldest first, one a second
        r = t.row
        isrc = t.isrc or _isrc(t.title, t.artist)
        original = _like(t.title, t.artist, t.album, t.duration, isrc, "")
        catalog[original["id"]] = original          # on Spotify, whatever the transfer made of it
        if picks(r, 31, 7, {5}):                    # missed by the transfer
            continue
        if picks(r, 23, 11, {9}):                   # a remix stood in for the original
            liked.append(_like(f"{t.title} (Club Remix)", t.artist, t.album, t.duration + 95, isrc[:-1] + "9",
                               when(TRANSFER, k)))
            continue
        if picks(r, 15, 3, {2, 14}):                # clean and explicit copies; explicit is the keeper
            liked.append(_like(t.title, t.artist, t.album, t.duration, isrc, when(TRANSFER, k), explicit=True))
            liked.append(_like(t.title, t.artist, t.album + " (Clean)", t.duration, isrc[:-1] + "1",
                               when(SECOND_RUN, k), salt="clean"))
            continue
        liked.append(_like(t.title, t.artist, t.album, t.duration, isrc, when(TRANSFER, k)))
        if picks(r, 9, 4, {0, 6, 17}):              # the second transfer run copied it again
            liked.append(_like(t.title, t.artist, t.album + " (Deluxe)", t.duration, isrc, when(SECOND_RUN, k),
                               salt="copy"))
    if small and source and source[-1].added and source[-1].added > dt.datetime(2015, 4, 1, tzinfo=UTC):
        o = source[-1]   # an oldest source song that was also liked on Spotify long ago: keeps its old date
        liked.append(_like(o.title, o.artist, o.album, o.duration, o.isrc, "2015-04-01T12:00:00Z", salt="old"))
    liked.sort(key=lambda t: t["added_at"], reverse=True)
    catalog.update({t["id"]: t for t in liked})
    late = [_like(x[0], x[1], x[2], x[3], _isrc(x[0], x[1]), "", salt="late") for x in LATE]
    catalog.update({t["id"]: t for t in late})
    catalog = {i: {k: v for k, v in t.items() if k != "added_at"} for i, t in catalog.items()}
    pages = -(-len(liked) // 50)
    limit = daily_limit or max(12, (len(source) * 2) // 3 + pages)
    return {"now": iso(TODAY), "daily_limit": limit, "calls_today": 0, "blocked_until": None,
            "liked": liked, "catalog": catalog, "late_likes_pending": late}


def init_demo(workdir: pathlib.Path, source_path: str | None = None, force: bool = False) -> pathlib.Path:
    """Create the demo workdir (export + fake library) unless it exists. Returns the export path."""
    workdir.mkdir(parents=True, exist_ok=True)
    state = workdir / "fake_spotify.json"
    export = pathlib.Path(source_path) if source_path else workdir / "demo_export.json"
    if state.exists() and not force:
        return export
    if not source_path:
        export.write_text(json.dumps(builtin_export(), indent=1), encoding="utf-8")
    source, _ = load_export(export)
    state.write_text(json.dumps(fake_library(source), indent=1), encoding="utf-8")
    return export
