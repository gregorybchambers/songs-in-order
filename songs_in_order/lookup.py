# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Find export songs on Spotify that aren't in Liked Songs yet (plan --add-missing).

Search by ISRC first, then by title and artist, then by plain words for each way the row can
be read (see readings). A result is accepted by the same rules that pair an export with Liked
Songs, so a remix never stands in for the original. Only the length may differ more, by up to
CLOSE seconds, since a video often has an intro: additions.csv shows the difference. The nearest
rejected result (same title and artist, another mix or a longer difference) is kept too, for the
user to judge. Failing that, so is the most similar title by the same artist, with a score.
Answers are kept in <workdir>/lookups.jsonl: a plan stopped by the daily limit or Ctrl-C
carries on from the next song. Delete that file to search again from scratch.
With other_names (--musicbrainz), a song that isn't found is searched for once more under the artist's
other names, by the same rules.
"""
from __future__ import annotations

import difflib
import json
import pathlib
import re
from collections.abc import Callable
from dataclasses import replace
from typing import NamedTuple

from .backend import Backend
from .matching import MIXWORDS, artist_names, artist_set, comparable, match, norm, search_terms, title_parts
from .model import LikedTrack, SourceTrack
from .words import numbers, spellings

# how the nearest rejected result differs, nearest first
LENGTH, MIX = "same song, another length", "same song, another mix"
REMIX = "same title and named remix, artist not confirmed"
SIMILAR = "similar title, same artist"

TAIL = re.compile(r"\s*(?:\||//|\s(?:official\s+(?:(?:music|lyrics?|hd|4k)\s+)*(?:video|audio|visuali[sz]er)|"
                  r"lyrics?\s+video|visuali[sz]er)\b).*$", re.I)       # "Song | Official Video", "Song Official Audio"
DASH = re.compile(r"\s+[-–—]\s+")
ALIKE = 80          # percent; a less similar title isn't suggested
CLOSE = 25          # seconds; more than this is only suggested
VERSION = 7         # of the search: misses from an earlier one are searched again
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
    if not right and ";" not in t.artist:            # a list of artists isn't a title
        out.append(replace(t, title=t.artist, artist=title))
    return [r for r in out if comparable(r)]


class Answer(NamedTuple):
    found: LikedTrack | None
    near: LikedTrack | None = None      # when nothing was accepted: the nearest rejected result, if any
    why: str = ""                       # and how it differs: LENGTH, MIX, REMIX or SIMILAR
    score: int = 0                      # SIMILAR only: how alike the titles are, in percent


class Finder:
    def __init__(self, backend: Backend, workdir: pathlib.Path,
                 other_names: Callable[[SourceTrack], list[str]] | None = None):
        self.backend = backend
        self.other_names = other_names
        self.path = workdir / "lookups.jsonl"
        self.known = {}         # key -> Answer
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue                        # cut off while writing: that song is searched again
                if not d["found"] and (d.get("v") != VERSION or self.other_names and not d.get("other_names")):
                    continue                        # missed by a narrower search: search again
                found, near = (LikedTrack.from_dict(x) if x else None for x in (d["found"], d.get("near")))
                self.known[tuple(d["key"])] = Answer(found, near, d.get("why", ""), d.get("score", 0))
        self.searched = 0

    def __call__(self, t: SourceTrack) -> Answer:
        if t.spotify_id:                            # the export already names the track
            return Answer(LikedTrack(t.spotify_id, "", t.title, t.artist, t.album, t.isrc, t.duration))
        key = _key(t)
        if key not in self.known:
            found, near, why, score = answer = self._look_up(t)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                # the leading newline ends a line that an interrupted run left unfinished
                f.write("\n" + json.dumps({"key": key, "found": found.to_dict() if found else None,
                                           "near": near.to_dict() if near else None, "why": why, "score": score,
                                           "v": VERSION, "other_names": bool(self.other_names)}) + "\n")
            self.known[key] = answer
            self.searched += 1
            if self.searched % 50 == 0:
                print(f"  looked up {self.searched} songs")
        return self.known[key]

    def _look_up(self, t: SourceTrack) -> Answer:
        answer = self._search(t)
        if answer.found or not self.other_names or not title_parts(t.title)[0]:
            return answer
        names = self.other_names(t)
        if not names:
            return answer
        listed = "; ".join(re.sub("[,;]", " ", n) for n in [*names, t.artist])
        again = self._search(replace(t, artist=listed, isrc=""))
        return answer if answer.near and not again.found else again

    def _search(self, t: SourceTrack) -> Answer:
        if t.isrc:
            hit = _best(t, self.backend.search(isrc=t.isrc))
            if hit:
                return Answer(hit)
        if not title_parts(t.title)[0] or (t.artist and not comparable(t)):
            return Answer(None)
        title, artist = search_terms(t.title, t.artist)
        seen = self.backend.search(title=title, artist=artist) if artist else []
        hit = _best(t, seen)
        if hit:
            return Answer(hit)

        asked = set()

        def ask(kind: str, text: str) -> None:
            """Search and add to seen, unless the same words were asked for already, in any order."""
            key = kind, frozenset(text.lower().split())
            if key not in asked:
                asked.add(key)
                seen.extend(self.backend.search(**{kind: text}))

        ways = readings(t)
        for r in ways:
            title, artist = search_terms(r.title, r.artist)
            for form in spellings(title):
                ask("words", f"{form} {artist}")
            hit = _best(r, seen)
            if hit:
                return Answer(hit)
        the_recording = not NOT_THE_RECORDING.search(norm(t.title))
        if the_recording:
            for r in [*ways, replace(t, title=_title(t))]:  # the title alone: a channel only gets in the way
                ask("words", search_terms(r.title, r.artist)[0])
                ways += _unseparated(r, seen)
        for r in ways:                                  # last, the artist alone: enough when they have few songs
            if not any(_best(w, seen) for w in ways):
                ask("artist", search_terms(r.title, r.artist)[1])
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
    if not the_recording:
        return Answer(None)
    remixes = [x for x in seen if same_named_remix(t, x)]
    if remixes:
        return Answer(None, min(remixes, key=lambda x: abs(x.duration - t.duration)), REMIX)
    score, near = max(((_alike(r, x), x) for r in ways for x in seen), key=lambda s: s[0], default=(0, None))
    return Answer(None, near, SIMILAR, score) if score >= ALIKE else Answer(None)


def _alike(t: SourceTrack, x: LikedTrack) -> int:
    """How similar two titles are, in percent, by their least similar word. 0 unless the artist, the mix and
    any numbers are the same. Whole titles score too high: "Paper Lanterns" and "Paper Planes" get 85."""
    ours, theirs = artist_set(t.artist), artist_set(x.artist)
    (a, mix), (b, their_mix) = title_parts(t.title, ours), title_parts(x.title, theirs)
    if not ours & theirs or mix != their_mix or numbers(a) != numbers(b):
        return 0
    if a.replace(" ", "") == b.replace(" ", ""):        # "Good Bye", "Goodbye"
        return 100
    pairs = list(zip(a.split(), b.split()))
    if len(a.split()) != len(b.split()) or not pairs:
        return 0
    return round(100 * min(difflib.SequenceMatcher(None, x, y).ratio() for x, y in pairs))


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
        for name in artist_names(x.artist):
            said = title_parts(name)[0]
            if song and said and whole in (f"{said} {song}", f"{song} {said}"):
                out.append(replace(t, title=" ".join([song, *(f"({m})" for m in sorted(mix))]), artist=name))
    return out
