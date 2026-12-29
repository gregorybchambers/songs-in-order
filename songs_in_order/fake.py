# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""An in-memory Spotify for --demo: no network, no account, nothing real is touched.

State lives in <workdir>/fake_spotify.json so a demo run can stop at the (small, fake)
daily limit and resume on the next run, like the real thing. Time is simulated: the
next run after a stop fast-forwards to when the limit resets, and one "late like"
is slipped in while you were away, so you can watch the tool handle it.
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib

from .backend import MAX_IDS, QuotaExceeded
from .matching import artist_set, norm
from .model import LikedTrack, iso, parse_iso

PAGE = 50


class FakeSpotify:
    name = "demo (fake Spotify)"
    writes = True

    def __init__(self, workdir: pathlib.Path, quiet: bool = False):
        self.file = workdir / "fake_spotify.json"
        self.s = json.loads(self.file.read_text(encoding="utf-8"))
        if self.s.get("blocked_until") and parse_iso(self.s["now"]) < parse_iso(self.s["blocked_until"]):
            self.s["now"] = self.s["blocked_until"]
            self.s["blocked_until"] = None
            self.s["calls_today"] = 0
            if not quiet:
                print(f"(demo) Fast-forwarding to {self.s['now']}, when the fake daily limit resets.")
            late = self.s.get("late_likes_pending") or []
            if late:
                for k, t in enumerate(late):    # liked "while you were away"
                    t["added_at"] = iso(parse_iso(self.s["now"]) - dt.timedelta(minutes=30 - k))
                    self.s["liked"].insert(0, t)
                self.s["late_likes_pending"] = []
                if not quiet:
                    print(f"(demo) Meanwhile you liked {len(late)} new song(s) on Spotify: "
                          + "; ".join(t["title"] for t in late))
            self._store()

    def _store(self) -> None:
        self.file.write_text(json.dumps(self.s, indent=1), encoding="utf-8")

    def _call(self) -> None:
        self.s["calls_today"] += 1
        if self.s["calls_today"] > self.s["daily_limit"]:
            reset = parse_iso(self.s["now"]) + dt.timedelta(hours=23)
            self.s["blocked_until"] = iso(reset)
            self._store()
            raise QuotaExceeded(int((reset - parse_iso(self.s["now"])).total_seconds()))

    def now(self) -> dt.datetime:
        return parse_iso(self.s["now"])

    def liked(self, stop_at: str | None = None) -> list[LikedTrack]:
        out = []
        rows = self.s["liked"]
        for start in range(0, max(len(rows), 1), PAGE):
            self._call()
            for t in rows[start:start + PAGE]:
                out.append(LikedTrack.from_dict(t))
                if stop_at and t["id"] == stop_at:
                    self._store()
                    return out
        self._store()
        return out

    def search(self, isrc: str = "", title: str = "", artist: str = "", words: str = "") -> list[LikedTrack]:
        self._call()
        self._store()
        hits = [t for t in self.s["catalog"].values()
                if (t["isrc"] == isrc if isrc else
                    set(norm(words).split()) <= set(norm(t["title"] + " " + t["artist"]).split()) if words else
                    norm(title) in norm(t["title"]) and artist_set(artist) & artist_set(t["artist"]))]
        return [LikedTrack.from_dict(dict(t, added_at="")) for t in hits]

    def save(self, spotify_id: str) -> int:
        self._call()
        meta = self.s["catalog"].get(spotify_id)
        if not meta:
            self._store()
            return 404
        self.s["liked"] = [t for t in self.s["liked"] if t["id"] != spotify_id]
        self.s["liked"].insert(0, dict(meta, added_at=self.s["now"]))
        self._store()
        return 200

    def remove(self, spotify_ids: list[str]) -> int:
        assert len(spotify_ids) <= MAX_IDS
        self._call()
        drop = set(spotify_ids)
        self.s["liked"] = [t for t in self.s["liked"] if t["id"] not in drop]
        self._store()
        return 200

    def pace(self) -> None:
        self.s["now"] = iso(parse_iso(self.s["now"]) + dt.timedelta(seconds=1))
