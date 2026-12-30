# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Combine several exports into one source, in one like order (repeated --source).

Like dates are the only thing two services share, so every export needs them. A song that
is in more than one export is kept once, at the date it was first liked (or last liked,
with --latest-like).
"""
from __future__ import annotations

from dataclasses import replace

from .loader import ExportError
from .matching import comparable, match
from .model import LikedTrack, SourceTrack, iso
from .planner import fill_dates


def combine(exports: list[tuple[str, list[SourceTrack]]], latest: bool = False) -> tuple[list[SourceTrack], int]:
    """(name, rows) per export -> (rows newest first and renumbered, songs found in more than one)."""
    undated = [name for name, rows in exports if rows and not any(t.added for t in rows)]
    if undated:
        raise ExportError(f"To combine exports, each one needs like dates. None in: {', '.join(undated)}. "
                          "For one TIDAL export, the dates command can fetch them.")
    merged, same = [], 0
    for _, rows in exports:
        fill_dates(rows)
        pairs = _same_songs(rows, merged)
        same += len(pairs)
        for i, j in pairs.items():
            merged[j] = _join(merged[j], rows[i], latest)
        merged += [t for i, t in enumerate(rows) if i not in pairs]
    merged.sort(key=lambda t: t.added, reverse=True)
    return [replace(t, row=n) for n, t in enumerate(merged)], same


def _same_songs(rows: list[SourceTrack], merged: list[SourceTrack]) -> dict:
    """{index in rows: index in merged}, by the rules that pair an export with Liked Songs."""
    rows = [replace(t, row=i) for i, t in enumerate(rows)]
    as_liked = [LikedTrack(t.spotify_id, iso(t.added), t.title, t.artist, t.album, t.isrc, t.duration) for t in merged]
    return {i: j for i, j in match(rows, as_liked).keeper.items() if _joinable(rows[i], merged[j])}


def _joinable(a: SourceTrack, b: SourceTrack) -> bool:
    if a.spotify_id and b.spotify_id:
        return a.spotify_id == b.spotify_id         # separate releases, each liked on purpose
    return comparable(a) or bool(a.isrc and a.isrc == b.isrc)


def _join(a: SourceTrack, b: SourceTrack, latest: bool) -> SourceTrack:
    """One row for the same song: the better identified one, with the earlier (or latest) like."""
    best, other = (b, a) if (bool(b.spotify_id), bool(b.isrc)) > (bool(a.spotify_id), bool(a.isrc)) else (a, b)
    return replace(best, isrc=best.isrc or other.isrc, duration=best.duration or other.duration,
                   artist_link=best.artist_link or other.artist_link,
                   added=(max if latest else min)(a.added, b.added))
