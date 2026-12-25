# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Find export songs on Spotify that aren't in Liked Songs yet (plan --add-missing).

Search by ISRC first, then by title and artist. A result is accepted by the same rules
that pair an export with Liked Songs, so a remix never stands in for the original.
Answers are kept in <workdir>/lookups.jsonl: a plan stopped by the daily limit or Ctrl-C
carries on from the next song. Delete that file to search again from scratch.
"""
from __future__ import annotations

import json
import pathlib

from .backend import Backend
from .matching import comparable, match, search_terms
from .model import LikedTrack, SourceTrack


class Finder:
    def __init__(self, backend: Backend, workdir: pathlib.Path):
        self.backend = backend
        self.path = workdir / "lookups.jsonl"
        self.known = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue                        # cut off while writing: that song is searched again
                self.known[tuple(d["key"])] = LikedTrack.from_dict(d["found"]) if d["found"] else None
        self.searched = 0

    def __call__(self, t: SourceTrack) -> LikedTrack | None:
        if t.spotify_id:                            # the export already names the track
            return LikedTrack(t.spotify_id, "", t.title, t.artist, t.album, t.isrc, t.duration)
        key = (t.isrc, t.title, t.artist, t.album, t.duration)
        if key not in self.known:
            found = self._search(t)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                # the leading newline ends a line that an interrupted run left unfinished
                f.write("\n" + json.dumps({"key": key, "found": found.to_dict() if found else None}) + "\n")
            self.known[key] = found
            self.searched += 1
            if self.searched % 50 == 0:
                print(f"  looked up {self.searched} songs")
        return self.known[key]

    def _search(self, t: SourceTrack) -> LikedTrack | None:
        if t.isrc:
            hit = _best(t, self.backend.search(isrc=t.isrc))
            if hit:
                return hit
        title, artist = search_terms(t.title, t.artist)
        return _best(t, self.backend.search(title=title, artist=artist)) if title and artist else None


def _best(t: SourceTrack, results: list[LikedTrack]) -> LikedTrack | None:
    if not comparable(t):                           # only the ISRC can tell
        results = [r for r in results if t.isrc and r.isrc.upper() == t.isrc]
    j = match([t], results).keeper.get(t.row)
    return None if j is None else results[j]
