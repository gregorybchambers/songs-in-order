# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""What the tool needs from Spotify, so the real API and the demo's fake share one seam."""
from __future__ import annotations

import datetime as dt
from typing import Protocol

from .model import LikedTrack

MAX_IDS = 40          # PUT/DELETE /me/library take at most 40 URIs per call


class QuotaExceeded(Exception):
    """Spotify's daily limit: stop cleanly and resume after retry_after seconds. when says so on screen."""
    def __init__(self, retry_after: int, when: str = ""):
        super().__init__(f"daily limit reached; retry after {retry_after} s")
        self.retry_after = retry_after
        resume = dt.datetime.now().astimezone() + dt.timedelta(seconds=retry_after)
        self.when = when or f"after {resume:%a %d %b %H:%M %Z}"


class Backend(Protocol):
    name: str
    writes: bool

    def liked(self, stop_at: str | None = None) -> list[LikedTrack]:
        """Liked Songs, newest first. With stop_at, stop paging once that id is seen."""

    def search(self, isrc: str = "", title: str = "", artist: str = "", words: str = "") -> list[LikedTrack]:
        """Catalog tracks by ISRC, by title and artist, by artist alone, or by plain words, best first. added_at is ""."""

    def save(self, spotify_id: str) -> int:
        """Save one track (it moves to the top with the current time). Returns an HTTP-like status."""

    def remove(self, spotify_ids: list[str]) -> int:
        """Remove up to MAX_IDS tracks from Liked Songs."""

    def pace(self) -> None:
        """Wait between saves so each gets its own second (same-second saves sort unpredictably)."""
