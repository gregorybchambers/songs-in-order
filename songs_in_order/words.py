# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Symbols, abbreviations and numbers, and the words they stand for. Services don't agree on which to write."""
from __future__ import annotations

import re

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen").split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
WORDS = {**{str(n): w for n, w in enumerate(ONES)}, "100": "one hundred",
         **{str(t * 10 + n): f"{w} {ONES[n]}" if n else w for t, w in enumerate(TENS, 2) for n in range(10)}}
DIGITS = {w: n for n, w in WORDS.items()}
NUMBER_WORDS = re.compile(r"\b(?:%s)\b(?!-)" % "|".join(sorted(DIGITS, key=len, reverse=True)).replace(" ", "[ -]"), re.I)
ORDINALS = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth",
            "twelve": "twelfth"}
ROMAN = {r: str(n) for n, r in enumerate("i ii iii iv v vi vii viii ix x".split(), 1)}
PARTS = "part|volume|chapter|act|opus"
PART = re.compile(rf"(?:{PARTS}) (?:{'|'.join(ONES[1:])})\b")

SHORT = {"pt": "part", "pts": "parts", "vol": "volume", "ch": "chapter", "op": "opus", "vs": "versus",
         "u": "you", "ur": "your", "ok": "okay", "xmas": "christmas", "mr": "mister", "mrs": "missus",
         "dr": "doctor", "st": "saint", "mt": "mount", "jr": "junior", "sr": "senior", "sgt": "sergeant",
         "capt": "captain", "rmx": "remix", "ver": "version", "inst": "instrumental", "orig": "original"}
ROADS = {"st": "street", "dr": "drive", "ave": "avenue", "rd": "road", "blvd": "boulevard"}     # at the end: "Baker St."


def _any(words: dict) -> str:
    return r"\b(%s)\b" % "|".join(words)


# each short form and its words, in the order they are applied
EXPANSIONS = [(re.compile(pattern, re.I), words) for pattern, words in (
    (r"\b(?:[^\W\d_]\.)+[^\W\d_]\b\.?", lambda m: m[0].replace(".", "")),                    # "U.S.A."
    (r"\$(\d+)\b", r"\1 dollars"), (r"£(\d+)\b", r"\1 pounds"), (r"€(\d+)\b", r"\1 euros"),
    (r"\s*%|\bper cent\b", " percent"), (r"\s*°", " degrees "),
    (r"(?:#|\bno\.)\s*(?=\d)", "number "),
    (r"\s(?:&|\+|['’]?n['’]?)(?=\s)", " and"), (r"\s=\s", " equals "), (r"\s@\s", " at "),
    (r"\bw/\s*", "with "), (r"\bv\.(?=\s)", "versus"), (r"\br(?=\s+u\b)", "are"),
    (r"(?<=\s)%s\.?\s*$" % _any(ROADS), lambda m: ROADS[m[1].lower()]),
    (_any(SHORT) + r"\.?(?!['’\w])", lambda m: SHORT[m[1].lower()]),
    (r"\b(%s|number)\s+(i|v|x)\b" % PARTS, lambda m: f"{m[1]} {ROMAN[m[2].lower()]}"),
    (_any({r: n for r, n in ROMAN.items() if len(r) > 1}), lambda m: ROMAN[m[1].lower()]),   # one letter could be a word
    (r"(?<!\d)['’]?([2-9]0)['’]?s\b", lambda m: WORDS[m[1]][:-1] + "ies"),
    (r"\b([1-9]\d?)(?:st|nd|rd|th)\b", lambda m: _ordinal(WORDS[m[1]])),
    (r"\b(100|\d{1,2})\b", lambda m: WORDS[str(int(m[1]))]),
)]


def _ordinal(number: str) -> str:
    *tens, last = number.split()
    last = ORDINALS.get(last) or (last[:-1] + "ieth" if last.endswith("y") else last + ("h" if last.endswith("t") else "th"))
    return " ".join([*tens, last])


NUMERALS = {word for n, words in WORDS.items() for word in (*words.split(), *_ordinal(words).split())} | {
    w[:-1] + "ies" for w in TENS}


def in_words(s: str) -> str:
    """Symbols, abbreviations and numbers written out: "Pt. II" -> "part two", "#1" -> "number one", "50%" -> "fifty
    percent". Both sides of a comparison go through this, so a wrong guess ("St." for a street) can miss a
    match but doesn't pair two titles unless they differ only in that word. "2" and "4" for "to" and "for" are
    left alone: they are far more often numbers."""
    for pattern, words in EXPANSIONS:
        s = pattern.sub(words, s)
    return " ".join(s.split())


def numbers(words: str) -> list[str]:
    """The numbers in a title that went through in_words, in order."""
    return [w for w in words.split() if w in NUMERALS or any(c.isdigit() for c in w)]


def in_symbols(s: str) -> str:
    """The other way, for searching: "One Percent" -> "1%", "Number One" -> "#1"."""
    s = NUMBER_WORDS.sub(lambda m: DIGITS[m[0].lower().replace("-", " ")], s)
    s = re.sub(r"\b(?:number\s+|no\.\s*)(?=\d)", "#", s, flags=re.I)
    return re.sub(r"(?<=\d)\s*per\s?cent\b", "%", s, flags=re.I)


def spellings(title: str) -> list[str]:
    """What to search for: the title as written, in symbols, without them (a search may choke on %), and in words."""
    short = in_symbols(title)
    out = []
    for form in (title, short, re.sub(r"[%#]", " ", short), in_words(title)):
        form = " ".join(form.split())
        if form.lower() not in map(str.lower, out):
            out.append(form)
    return out
