# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Find export songs on Spotify that aren't in Liked Songs yet (plan --add-missing).

Search by ISRC first, then by title and artist, then by plain words for each way the row can
be read (see readings). A result is accepted by the same rules that pair an export with Liked
Songs, so a remix never stands in for the original. The nearest rejected result (same title
and artist, another length or mix) is kept too, for the user to judge, and so is the reason
nothing was accepted.
Answers are kept in <workdir>/lookups.jsonl: a plan stopped by the daily limit or Ctrl-C
carries on from the next song. Delete that file to search again from scratch.
"""
from __future__ import annotations

import json
import pathlib
import re
from collections import Counter
from dataclasses import replace

from .backend import Backend
from .matching import MIXWORDS, artist_set, comparable, digits, match, norm, search_terms, title_parts
from .model import LikedTrack, SourceTrack

# why nothing was accepted, nearest miss first
LENGTH, MIX = "same song, another length", "same song, another mix"
ARTIST, TITLE = "same title, another artist", "same artist, another title"
UNRELATED, NOTHING, UNREADABLE = "only unrelated results", "no results", "title or artist can't be compared"
REASONS = [LENGTH, MIX, ARTIST, TITLE, UNRELATED, NOTHING, UNREADABLE]

TAIL = re.compile(r"\s*(?:\||//|\s(?:official\s+(?:(?:music|lyrics?|hd|4k)\s+)*(?:video|audio|visuali[sz]er)|"
                  r"lyrics?\s+video|visuali[sz]er)\b).*$", re.I)       # "Song | Official Video", "Song Official Audio"
DASH = re.compile(r"\s+[-–—]\s+")
NOT_THE_RECORDING = re.compile(r"\b(cover|covers|karaoke|mashup|megamix|medley|tribute|reaction|performs?|parody)\b")


def readings(t: SourceTrack) -> list[SourceTrack]:
    """The row as written, then the other ways a video can name a song: without a "| Official Video"
    tail, as "Artist - Title" on someone else's channel, and with title and artist swapped."""
    out, title = [t], TAIL.sub("", t.title).strip()
    said = norm(t.title)
    if NOT_THE_RECORDING.search(said):
        return out
    if title and title != t.title and not MIXWORDS.search(norm(t.title[len(title):])):
        out.append(replace(t, title=title))
    else:
        title = t.title
    left, *right = DASH.split(title, maxsplit=1)
    if right and not artist_set(left) & artist_set(t.artist) and not MIXWORDS.search(norm(DASH.split(right[0])[0].split("(")[0])):
        out.append(replace(t, title=right[0], artist=left))
    if not right:
        out.append(replace(t, title=t.artist, artist=title))
    return [r for r in out if comparable(r)]


class Finder:
    def __init__(self, backend: Backend, workdir: pathlib.Path):
        self.backend = backend
        self.path = workdir / "lookups.jsonl"
        self.known = {}         # key -> (found, nearest rejected, reason)
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue                        # cut off while writing: that song is searched again
                if not d["found"] and "why" not in d:
                    continue                        # a miss from an earlier, narrower search: try again
                found, near = (LikedTrack.from_dict(x) if x else None for x in (d["found"], d.get("near")))
                self.known[tuple(d["key"])] = found, near, d.get("why", "")
        self.searched = 0

    def __call__(self, t: SourceTrack) -> LikedTrack | None:
        if t.spotify_id:                            # the export already names the track
            return LikedTrack(t.spotify_id, "", t.title, t.artist, t.album, t.isrc, t.duration)
        key = _key(t)
        if key not in self.known:
            found, near, why = self._search(t)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                # the leading newline ends a line that an interrupted run left unfinished
                f.write("\n" + json.dumps({"key": key, "found": found.to_dict() if found else None,
                                           "near": near.to_dict() if near else None, "why": why}) + "\n")
            self.known[key] = found, near, why
            self.searched += 1
            if self.searched % 50 == 0:
                print(f"  looked up {self.searched} songs")
        return self.known[key][0]

    def nearest(self, t: SourceTrack) -> LikedTrack | None:
        """For a song that was looked up and not found: the same title and artist in another length or mix."""
        return self.known.get(_key(t), (None, None, ""))[1]

    def why_not(self, source: list[SourceTrack]) -> str:
        """Counts only, no names: why the songs that were looked up and not found weren't accepted."""
        looked_up = [self.known[_key(t)] for t in source if not t.spotify_id and _key(t) in self.known]
        n = Counter(why for found, _, why in looked_up if not found)
        lines = [f"  {n[r]:4}  {r}" for r in REASONS if n[r]]
        return "\n".join([f"Why {sum(n.values())} looked-up songs weren't added:", *lines]) if lines else ""

    def _search(self, t: SourceTrack) -> tuple[LikedTrack | None, LikedTrack | None, str]:
        if t.isrc:
            hit = _best(t, self.backend.search(isrc=t.isrc))
            if hit:
                return hit, None, ""
        if not comparable(t):
            return None, None, UNREADABLE
        title, artist = search_terms(t.title, t.artist)
        seen, asked = self.backend.search(title=title, artist=artist), set()
        hit = _best(t, seen)
        if hit:
            return hit, None, ""
        ways = readings(t)
        for r in ways:
            title, artist = search_terms(r.title, r.artist)
            for words in (f"{title} {artist}", f"{digits(title)} {artist}"):
                same = frozenset(words.lower().split())     # swapping title and artist asks nothing new
                if same not in asked:
                    asked.add(same)
                    seen += self.backend.search(words=words)
            hit = _best(r, seen)
            if hit:
                return hit, None, ""
        near = next(filter(None, (_nearest(r, seen) for r in ways)), None)
        return None, near[0] if near else None, near[1] if near else _why(ways, seen)


def _key(t: SourceTrack) -> tuple:
    return t.isrc, t.title, t.artist, t.album, t.duration


def _best(t: SourceTrack, results: list[LikedTrack]) -> LikedTrack | None:
    if not comparable(t):                           # only the ISRC can tell
        results = [r for r in results if t.isrc and r.isrc.upper() == t.isrc]
    j = match([t], results).keeper.get(t.row)
    return None if j is None else results[j]


def _nearest(t: SourceTrack, results: list[LikedTrack]) -> tuple[LikedTrack, str] | None:
    pairs = match([t], results).pairs
    best = min(pairs, key=lambda p: (not p.mix_same, p.dur_diff, not results[p.liked].explicit), default=None)
    return (results[best.liked], LENGTH if best.mix_same else MIX) if best else None


def _why(ways: list[SourceTrack], results: list[LikedTrack]) -> str:
    if not results:
        return NOTHING
    titles = {title_parts(r.title, artist_set(r.artist))[0] for r in ways}
    artists = set().union(*(artist_set(r.artist) for r in ways))
    if any(title_parts(x.title)[0] in titles for x in results):
        return ARTIST
    return TITLE if any(artist_set(x.artist) & artists for x in results) else UNRELATED
