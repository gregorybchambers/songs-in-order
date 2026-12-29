# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Find export songs on Spotify that aren't in Liked Songs yet (plan --add-missing).

Search by ISRC first, then by title and artist, then by plain words for each way the row can
be read (see readings). A result is accepted by the same rules that pair an export with Liked
Songs, so a remix never stands in for the original. Only the length may differ more, by up to
CLOSE seconds, since a video often has an intro: additions.csv shows the difference. The nearest rejected result (same title
and artist, another mix or a longer difference) is kept too, for the user to judge, and so is the reason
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
from typing import NamedTuple

from .backend import Backend
from .matching import MIXWORDS, artist_set, comparable, match, norm, search_terms, spellings, title_parts
from .model import LikedTrack, SourceTrack

# why nothing was accepted, nearest miss first
LENGTH, MIX = "same song, another length", "same song, another mix"
REMIX = "same title and named remix, artist not confirmed"
ARTIST, TITLE = "same title, another artist", "same artist, another title"
UNRELATED, NOTHING, UNREADABLE = "only unrelated results", "no results", "title or artist can't be compared"
REASONS = [LENGTH, MIX, REMIX, ARTIST, TITLE, UNRELATED, NOTHING, UNREADABLE]

TAIL = re.compile(r"\s*(?:\||//|\s(?:official\s+(?:(?:music|lyrics?|hd|4k)\s+)*(?:video|audio|visuali[sz]er)|"
                  r"lyrics?\s+video|visuali[sz]er)\b).*$", re.I)       # "Song | Official Video", "Song Official Audio"
DASH = re.compile(r"\s+[-–—]\s+")
CLOSE = 25          # seconds; more than this is only suggested
VERSION = 6         # of the search: misses from an earlier one are searched again
NOT_THE_RECORDING = re.compile(r"\b(cover|covers|karaoke|mashup|megamix|medley|tribute|reaction|performs?|parody)\b")
ONLY_A_REMIX = re.compile(r"^[^()\[\]–—-]+\s(?:remix|mix|edit|dub|rework|bootleg|flip|version|vip)$", re.I)
GENERIC = set("the a original official club extended radio full long short main dance house video new".split())


def _title(t: SourceTrack) -> str:
    """The title without a "| Official Video" tail, unless the tail names a mix."""
    title = TAIL.sub("", t.title).strip()
    return title if title and not MIXWORDS.search(norm(t.title[len(title):])) else t.title


def same_named_remix(t: SourceTrack, x: LikedTrack) -> bool:
    """The same title and the same remix, named after someone ("Ada Quill Remix", not "Club Remix"), by
    an artist the row doesn't confirm: its artist is empty, or a channel name. The row can also hold just
    the remix as its title and the song as its artist."""
    named = lambda label: bool(set(MIXWORDS.sub(" ", label).split()) - GENERIC)
    title = _title(t)
    if t.artist and ONLY_A_REMIX.search(title) and named(norm(title)):
        t = replace(t, title=f"{t.artist} ({title})", artist="")
        title = t.title
    (core, mix), (song, theirs) = title_parts(title), title_parts(x.title)
    return bool(core and any(map(named, mix)) and core == song and mix == theirs
                and not artist_set(t.artist) & artist_set(x.artist))


def readings(t: SourceTrack) -> list[SourceTrack]:
    """The row as written, then the other ways a video can name a song: without a "| Official Video"
    tail, as "Artist - Title" on someone else's channel, and with title and artist swapped."""
    out, title = [t], _title(t)
    if NOT_THE_RECORDING.search(norm(t.title)):
        return [r for r in out if comparable(r)]
    if title != t.title:
        out.append(replace(t, title=title))
    left, *right = DASH.split(title, maxsplit=1)
    if right and not artist_set(left) & artist_set(t.artist) and not MIXWORDS.search(norm(DASH.split(right[0])[0].split("(")[0])):
        out.append(replace(t, title=right[0], artist=left))
    if not right:
        out.append(replace(t, title=t.artist, artist=title))
    return [r for r in out if comparable(r)]


class Answer(NamedTuple):
    found: LikedTrack | None
    near: LikedTrack | None = None      # when nothing was accepted: the nearest rejected result, if any
    why: str = ""                       # and the reason, one of REASONS


class Finder:
    def __init__(self, backend: Backend, workdir: pathlib.Path):
        self.backend = backend
        self.path = workdir / "lookups.jsonl"
        self.known = {}         # key -> Answer
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue                        # cut off while writing: that song is searched again
                if not d["found"] and d.get("v") != VERSION:
                    continue
                found, near = (LikedTrack.from_dict(x) if x else None for x in (d["found"], d.get("near")))
                self.known[tuple(d["key"])] = Answer(found, near, d.get("why", ""))
        self.searched = 0

    def __call__(self, t: SourceTrack) -> LikedTrack | None:
        if t.spotify_id:                            # the export already names the track
            return LikedTrack(t.spotify_id, "", t.title, t.artist, t.album, t.isrc, t.duration)
        key = _key(t)
        if key not in self.known:
            found, near, why = answer = self._search(t)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                # the leading newline ends a line that an interrupted run left unfinished
                f.write("\n" + json.dumps({"key": key, "found": found.to_dict() if found else None,
                                           "near": near.to_dict() if near else None, "why": why,
                                           "v": VERSION}) + "\n")
            self.known[key] = answer
            self.searched += 1
            if self.searched % 50 == 0:
                print(f"  looked up {self.searched} songs")
        return self.known[key].found

    def nearest(self, t: SourceTrack) -> tuple[LikedTrack | None, str]:
        """For a song that was looked up and not found: the nearest track, if any, and why it was turned down."""
        answer = self.known.get(_key(t), Answer(None))
        return answer.near, answer.why

    def why_not(self, source: list[SourceTrack]) -> str:
        """Counts only, no names: why the songs that were looked up and not found weren't accepted."""
        looked_up = [self.known[_key(t)] for t in source if not t.spotify_id and _key(t) in self.known]
        n = Counter(answer.why for answer in looked_up if not answer.found)
        lines = [f"  {n[r]:4}  {r}" for r in REASONS if n[r]]
        return "\n".join([f"Why {sum(n.values())} looked-up songs weren't added:", *lines]) if lines else ""

    def _search(self, t: SourceTrack) -> Answer:
        if t.isrc:
            hit = _best(t, self.backend.search(isrc=t.isrc))
            if hit:
                return Answer(hit)
        if not title_parts(t.title)[0] or (t.artist and not comparable(t)):
            return Answer(None, None, UNREADABLE)
        title, artist = search_terms(t.title, t.artist)
        seen = self.backend.search(title=title, artist=artist) if artist else []
        hit = _best(t, seen)
        if hit:
            return Answer(hit)

        asked = set()

        def ask(**query: str) -> None:
            """Search and add to seen, unless the same words were asked for already, in any order."""
            [(kind, words)] = query.items()
            key = kind, frozenset(words.lower().split())
            if key not in asked:
                asked.add(key)
                seen.extend(self.backend.search(**query))

        ways = readings(t)
        for r in ways:
            title, artist = search_terms(r.title, r.artist)
            for form in spellings(title):
                ask(words=f"{form} {artist}")
            hit = _best(r, seen)
            if hit:
                return Answer(hit)
        the_recording = not NOT_THE_RECORDING.search(norm(t.title))
        if the_recording:
            for r in [*ways, replace(t, title=_title(t))]:  # the title alone: a channel only gets in the way
                ask(words=search_terms(r.title, r.artist)[0])
                ways += _unseparated(r, seen)
        for r in ways:                                  # last, the artist alone: enough when they have few songs
            if not any(_best(w, seen) for w in ways):
                ask(artist=search_terms(r.title, r.artist)[1])
        return _judge(t, ways, seen, the_recording)


def _judge(t: SourceTrack, ways: list[SourceTrack], seen: list[LikedTrack], the_recording: bool) -> Answer:
    """Every search is done: the first reading with a match, else a close length, else the nearest miss."""
    for accept in (_best, _close):
        for r in ways:
            hit = accept(r, seen)
            if hit:
                return Answer(hit)
    for r in ways:
        near = _nearest(r, seen)
        if near:
            return Answer(None, *near)
    remixes = [x for x in seen if same_named_remix(t, x)] if the_recording else []
    if remixes:
        return Answer(None, min(remixes, key=lambda x: abs(x.duration - t.duration)), REMIX)
    return Answer(None, None, _why(ways, seen))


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


def _close(t: SourceTrack, results: list[LikedTrack]) -> LikedTrack | None:
    """The same title, artist and mix, at most CLOSE seconds longer or shorter."""
    mix = title_parts(t.title, artist_set(t.artist))[1]
    same = [x for x in results if title_parts(x.title, artist_set(x.artist))[1] == mix]
    near = _nearest(t, same)
    return near[0] if near and abs(near[0].duration - t.duration) <= CLOSE else None


def _unseparated(t: SourceTrack, results: list[LikedTrack]) -> list[SourceTrack]:
    """Readings of "Artist Title" or "Title Artist", with nothing in between. Only an artist that Spotify
    returned can tell where to cut, and the rest has to be the whole title of one of that artist's songs."""
    whole, mix = title_parts(t.title)
    out = []
    for x in results:
        song = title_parts(x.title, artist_set(x.artist))[0]
        for name in artist_set(x.artist):
            said = title_parts(name)[0]
            if song and said and whole in (f"{said} {song}", f"{song} {said}"):
                out.append(replace(t, title=" ".join([song, *(f"({m})" for m in sorted(mix))]), artist=name))
    return out


def _why(ways: list[SourceTrack], results: list[LikedTrack]) -> str:
    if not results:
        return NOTHING
    titles = {title_parts(r.title, artist_set(r.artist))[0] for r in ways}
    artists = set().union(*(artist_set(r.artist) for r in ways))
    if any(title_parts(x.title)[0] in titles for x in results):
        return ARTIST
    return TITLE if any(artist_set(x.artist) & artists for x in results) else UNRELATED
