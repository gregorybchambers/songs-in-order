# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Pair source rows with Spotify likes.

A pair is "good" when it is the same recording: Spotify id or ISRC equal, or the same title core,
a shared artist, compatible mix words (remix, edit, live...) and a length within
SAME_LENGTH seconds. Each source row gets at most one keeper (best score, explicit preferred,
then the older like). Other likes that pair with a source row are extra copies
(same mix) or other versions (different mix or length).
"""
from __future__ import annotations

import collections
import re
import unicodedata
from dataclasses import dataclass, field

from .model import LikedTrack, SourceTrack
from .words import PART, in_words

MIXWORDS = re.compile(r"\b(mix|remix|edit|dub|version|live|acoustic|instrumental|unplugged|demo|excerpt|rework|vip|"
                      r"extended|radio|mixed|sped|slowed|acapella|cappella|bootleg|flip|interlude|freestyle|session|reprise)\b")
FILLER = re.compile(r"^(album version|main version|original mix|original version|explicit|clean|single version|"
                    r"lp version|bonus track|mono|stereo)$|remaster")

SAME_LENGTH = 3     # seconds two copies of one recording may differ

KEEP, EXTRA, OTHER, ONLY = "KEEP", "EXTRA_COPY_SAME_MIX", "OTHER_VERSION", "SPOTIFY_ONLY"
REPEAT, NOT_LIKED = "COPY_USED_BY_REPEAT_ROW", "NOT_LIKED_ON_SPOTIFY"     # why a source row has no keeper
OTHER_LIKED = "ONLY_OTHER_VERSION_LIKED"


LETTERS = str.maketrans({"ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ß": "ss", "ł": "l", "Ł": "L",
                         "đ": "d", "Đ": "D", "ð": "d", "Ð": "D", "þ": "th", "Þ": "TH", "ı": "i"})     # NFKD keeps these


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").replace("’", "'").replace("‘", "'").translate(LETTERS)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


CREDIT = re.compile(r"\s(feat\.|ft\.|featuring)\s.*$", re.I)      # "Song ft. Someone", outside or inside brackets


def _split_title(title: str, artists: set | None = None) -> tuple[str, list]:
    """Title core and mix labels, as written. With artists, a video-style "Artist - Title" drops the artist."""
    t = unicodedata.normalize("NFKC", title or "")
    segs = re.findall(r"[\(\[]([^\)\]]+)[\)\]]", t)
    core = re.sub(r"[\(\[][^\)\]]+[\)\]]", " ", t)
    m = re.search(r"\s[-–]\s(.+)$", core)
    if m and artists and artist_key(core[:m.start()]) in artists:
        core = m.group(1)
    elif m:
        segs.append(m.group(1))
        core = core[:m.start()]
    core = CREDIT.sub("", core)
    mix = []
    for s in segs:
        s = CREDIT.sub("", s)
        n = norm(in_words(s))
        if n.startswith(("feat ", "featuring ", "with ", "from ")) or FILLER.search(n):
            continue
        if MIXWORDS.search(n):
            mix.append(s)
        elif PART.match(n):
            core = f"{core.strip()} {s}"             # "Song (Pt. 2)" isn't "Song (Pt. 1)"
    return core.strip(), mix


def title_parts(title: str, artists: set | None = None) -> tuple[str, frozenset]:
    """Title core and mix words, normalized for comparing."""
    core, mix = _split_title(title, artists)
    return norm(in_words(core)), frozenset(norm(in_words(m)) for m in mix)


# YouTube channels: "Name - Topic", "NameVEVO", "Name Official"
CHANNEL_SUFFIX = re.compile(r"(?:\s+-\s+topic|\s*vevo|\s+\(?official\)?(?:\s+(?:artist\s+)?(?:channel|music|tv|video))?|"
                            r"\s+(?:tv|channel))$", re.I)
JOINED = re.compile(r"\s+(?:&|\+|/|x|×|and|with|w/|vs\.?|meets|presents|pres\.|\(?(?:feat|ft)\.?|\(?featuring)\s+", re.I)
NOBODY = {"friends", "band", "orchestra", "choir", "family", "co", "company", "guests", "others"}     # "Name & Friends"


def _credits(a: str) -> list[str]:
    """The names a field lists, as written."""
    return [x.strip() for x in re.split(r"[,;]", a or "") if x.strip()]


def artist_names(a: str) -> list[str]:
    """Every name an artist field can stand for, as written. "A & B" can be A, B or the duo, "A, B" can be one
    name, and "Name TV" a channel or a band."""
    names = [a or ""]
    for name in _credits(a):
        for whole in (name, CHANNEL_SUFFIX.sub("", name)):
            first, *others = JOINED.split(whole)
            names += [whole, first, *(n for n in others if artist_key(n) not in NOBODY)]
    return [n for n in dict.fromkeys(names) if artist_key(n)]


def artist_key(name: str) -> str:
    """For comparing: without spaces ("MiraValeVEVO", "Jay-Z" and "Jay Z") or a leading "The", and with $ and ! read
    as letters inside a word ("Ke$ha", "P!nk")."""
    name = re.sub(r"(?<=[^\W\d_])!(?=[^\W\d_])", "i", re.sub(r"\$(?=[^\W\d_])", "s", name))
    return re.sub(r"^the (?=.)", "", norm(in_words(name))).replace(" ", "")


def artist_set(a: str) -> set:
    """The names in an artist field, normalized for comparing."""
    return set(map(artist_key, artist_names(a)))


def comparable(t: SourceTrack) -> bool:
    """False when nothing is left to compare after norm (a title or artist in another script)."""
    artists = artist_set(t.artist)
    return bool(artists and title_parts(t.title, artists)[0])


def search_terms(title: str, artist: str) -> tuple[str, str]:
    """What to type into a search: the title with its mix but no filler, and the first artist."""
    core, mix = _split_title(title, artist_set(artist))
    first = next(iter(_credits(artist)), "")
    return " ".join([core, *mix]).strip(), CHANNEL_SUFFIX.sub("", first)


def _mix_compatible(a: frozenset, b: frozenset) -> bool:
    if a == b:
        return True
    if len(a) != len(b):
        return False
    wa = [set(x.split()) for x in sorted(a)]
    wb = [set(x.split()) for x in sorted(b)]
    return all(x <= y or y <= x for x, y in zip(wa, wb))


@dataclass
class Pair:
    row: int
    liked: int          # index into the liked list
    good: bool
    score: int
    isrc_same: bool
    album_same: bool
    dur_diff: int
    mix_same: bool


@dataclass
class MatchResult:
    keeper: dict = field(default_factory=dict)      # source row -> liked index
    role: dict = field(default_factory=dict)        # liked index -> KEEP | EXTRA... | OTHER... | SPOTIFY_ONLY
    pairs: list = field(default_factory=list)
    rows_for: dict = field(default_factory=dict)    # liked index -> sorted source rows it pairs with

    def status(self, row: int) -> str:
        if row in self.keeper:
            return "MATCHED"
        mine = [p for p in self.pairs if p.row == row]
        if any(p.good for p in mine):
            return REPEAT
        if mine:
            return OTHER_LIKED
        return NOT_LIKED


def match(source: list[SourceTrack], liked: list[LikedTrack]) -> MatchResult:
    def parts(t):
        arts = artist_set(t.artist)
        return title_parts(t.title, arts), arts
    S, L = [parts(t) for t in source], [parts(t) for t in liked]
    by_id = {t.id: j for j, t in enumerate(liked) if t.id}
    by_isrc, by_core = collections.defaultdict(list), collections.defaultdict(list)
    for j, t in enumerate(liked):
        if t.isrc:
            by_isrc[t.isrc.upper()].append(j)
        by_core[L[j][0][0]].append(j)

    pairs = []
    for i, t in enumerate(source):
        (core, mix), arts = S[i]
        cands = set(by_isrc.get(t.isrc, [])) if t.isrc else set()
        cands |= {j for j in by_core.get(core, []) if not arts or arts & L[j][1]}
        if t.spotify_id in by_id:
            cands.add(by_id[t.spotify_id])
        for j in cands:
            s = liked[j]
            id_same = bool(t.spotify_id) and s.id == t.spotify_id
            isrc_same = bool(t.isrc) and s.isrc.upper() == t.isrc
            dd = abs(s.duration - t.duration) if t.duration and s.duration else 0
            mix_ok = _mix_compatible(mix, L[j][0][1])
            good = id_same or (dd <= SAME_LENGTH and (mix_ok or isrc_same)) or (isrc_same and mix_ok and dd <= 5)
            album_same = norm(s.album) == norm(t.album)
            score = 10 + 100 * id_same + 3 * isrc_same + 3 * album_same + 2 * (dd <= 1) + 1 * s.explicit
            pairs.append(Pair(t.row, j, good, score, isrc_same, album_same, dd, mix_ok))

    res = MatchResult(pairs=pairs)
    taken = set()
    # best score first; ties -> more recent source row first, then the older like (keeps its date)
    for p in sorted((p for p in pairs if p.good), key=lambda p: (-p.score, p.row, liked[p.liked].added_at)):
        if p.row not in res.keeper and p.liked not in taken:
            res.keeper[p.row] = p.liked
            taken.add(p.liked)
    good_extra = {p.liked for p in pairs if p.good and p.liked not in taken}
    for j in range(len(liked)):
        if j in taken:
            res.role[j] = KEEP
        elif j in good_extra:
            res.role[j] = EXTRA
        elif any(p.liked == j for p in pairs):
            res.role[j] = OTHER
        else:
            res.role[j] = ONLY
    rows_for = collections.defaultdict(set)
    for p in pairs:
        rows_for[p.liked].add(p.row)
    res.rows_for = {k: sorted(v) for k, v in rows_for.items()}
    return res
