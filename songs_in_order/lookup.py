# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Find export songs on Spotify that aren't in Liked Songs yet (plan --add-missing).

Search by ISRC first, then by title and artist, then by the same words without field filters,
which also finds a video whose title and artist are the wrong way round. A result is accepted
by the same rules that pair an export with Liked Songs, so a remix never stands in for the
original. The nearest rejected result (same title and artist, another length or mix) is kept
too, for the user to judge.
Answers are kept in <workdir>/lookups.jsonl: a plan stopped by the daily limit or Ctrl-C
carries on from the next song. Delete that file to search again from scratch.
"""
from __future__ import annotations

import json
import pathlib
from dataclasses import replace

from .backend import Backend
from .matching import comparable, match, search_terms
from .model import LikedTrack, SourceTrack


class Finder:
    def __init__(self, backend: Backend, workdir: pathlib.Path):
        self.backend = backend
        self.path = workdir / "lookups.jsonl"
        self.known = {}         # key -> (found, nearest rejected)
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue                        # cut off while writing: that song is searched again
                if not d["found"] and "near" not in d:
                    continue                        # a miss from before there was a wider search: try again
                self.known[tuple(d["key"])] = tuple(LikedTrack.from_dict(x) if x else None
                                                    for x in (d["found"], d.get("near")))
        self.searched = 0

    def __call__(self, t: SourceTrack) -> LikedTrack | None:
        if t.spotify_id:                            # the export already names the track
            return LikedTrack(t.spotify_id, "", t.title, t.artist, t.album, t.isrc, t.duration)
        key = _key(t)
        if key not in self.known:
            found, near = self._search(t)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                # the leading newline ends a line that an interrupted run left unfinished
                f.write("\n" + json.dumps({"key": key, "found": found.to_dict() if found else None,
                                           "near": near.to_dict() if near else None}) + "\n")
            self.known[key] = found, near
            self.searched += 1
            if self.searched % 50 == 0:
                print(f"  looked up {self.searched} songs")
        return self.known[key][0]

    def nearest(self, t: SourceTrack) -> LikedTrack | None:
        """For a song that was looked up and not found: the same title and artist in another length or mix."""
        return self.known.get(_key(t), (None, None))[1]

    def _search(self, t: SourceTrack) -> tuple[LikedTrack | None, LikedTrack | None]:
        if t.isrc:
            hit = _best(t, self.backend.search(isrc=t.isrc))
            if hit:
                return hit, None
        title, artist = search_terms(t.title, t.artist)
        if not (title and artist):
            return None, None
        seen = self.backend.search(title=title, artist=artist)
        hit = _best(t, seen)
        if hit:
            return hit, None
        more = self.backend.search(words=f"{title} {artist}")
        seen += more
        swapped = replace(t, title=t.artist, artist=t.title)
        hit = _best(t, more) or _best(swapped, more)
        return hit, None if hit else _nearest(t, seen) or _nearest(swapped, seen)


def _key(t: SourceTrack) -> tuple:
    return t.isrc, t.title, t.artist, t.album, t.duration


def _best(t: SourceTrack, results: list[LikedTrack]) -> LikedTrack | None:
    if not comparable(t):                           # only the ISRC can tell
        results = [r for r in results if t.isrc and r.isrc.upper() == t.isrc]
    j = match([t], results).keeper.get(t.row)
    return None if j is None else results[j]


def _nearest(t: SourceTrack, results: list[LikedTrack]) -> LikedTrack | None:
    if not comparable(t):
        return None
    pairs = match([t], results).pairs
    best = min(pairs, key=lambda p: (not p.mix_same, p.dur_diff, not results[p.liked].explicit), default=None)
    return results[best.liked] if best else None
