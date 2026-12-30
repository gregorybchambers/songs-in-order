# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Shared records."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

UTC = dt.timezone.utc


@dataclass
class SourceTrack:
    """One row of the source export. row 0 = most recent like."""
    row: int
    title: str
    artist: str
    album: str = ""
    isrc: str = ""
    duration: int = 0          # seconds
    track_id: str = ""         # id on the source service
    added: dt.datetime | None = None   # real like date (UTC), when known
    spotify_id: str = ""       # when the export names the exact Spotify track
    artist_link: str = ""      # the artist's page on the source service


@dataclass
class LikedTrack:
    """One entry of Spotify Liked Songs."""
    id: str
    added_at: str              # ISO 8601 UTC, as Spotify returns it: 2026-12-07T08:35:39Z
    title: str
    artist: str
    album: str = ""
    isrc: str = ""
    duration: int = 0
    explicit: bool = False

    def to_dict(self) -> dict:
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d: dict) -> "LikedTrack":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})

    @classmethod
    def from_api(cls, item: dict) -> "LikedTrack":
        return cls.from_track(item["track"], item["added_at"])

    @classmethod
    def from_track(cls, t: dict, added_at: str = "") -> "LikedTrack":
        """A track object from the API; added_at stays "" for a song that isn't liked."""
        return cls(
            id=t["id"], added_at=added_at, title=t.get("name", ""),
            artist=", ".join(a.get("name", "") for a in t.get("artists", [])),
            album=(t.get("album") or {}).get("name", ""),
            isrc=(t.get("external_ids") or {}).get("isrc", ""),
            duration=int(t.get("duration_ms", 0)) // 1000, explicit=bool(t.get("explicit")))


def iso(d: dt.datetime) -> str:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> dt.datetime:
    s = s.strip().replace("Z", "+00:00")
    if len(s) >= 5 and s[-5] in "+-" and s[-3] != ":":   # +0000 -> +00:00
        s = s[:-2] + ":" + s[-2:]
    d = dt.datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=UTC)


@dataclass
class ExportInfo:
    path: str
    format: str                # json | csv
    columns: list[str]
    rows: int
    dated_rows: int
    isrc_rows: int
    oldest: str = ""           # ISO, oldest like date in the export ("" when undated)
    newest: str = ""
    services: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
