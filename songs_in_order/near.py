# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Ask in the terminal about each song that plan --add-missing left out but has a suggestion for.

A yes goes into overrides.csv, so the song joins the plan in its place and stays there when plan runs again.
A no goes into declined.csv, so that suggestion isn't asked about again. Each answer is written at once:
Ctrl+C loses none of them.
"""
from __future__ import annotations

import csv
import pathlib
import sys

from .model import LikedTrack, SourceTrack, iso
from .planner import CHECK_ARTIST, CHECK_TITLE, OTHER_FOUND, OTHER_LIKED, Plan

DECLINED = "declined.csv"
WHY = {OTHER_FOUND: "it is another length or mix",
       OTHER_LIKED: "it is another length or mix, already in your Liked Songs",
       CHECK_ARTIST: "your export doesn't confirm the artist",
       CHECK_TITLE: "the title is only similar"}
QUESTION = "Use this one? y = yes, n = no, Enter = decide later, q = stop asking: "


def ask(plan: Plan, source: list[SourceTrack], liked: list[LikedTrack], workdir: pathlib.Path) -> int:
    """Ask about every open suggestion, oldest like first (latest first if the plan uses latest likes, so that
    a song on several rows is offered at the like that counts). Returns how many were accepted.
    source is the one the plan was built from, with its filled-in dates."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return 0
    when = {t.row: (iso(t.added) if t.added else "", -t.row) for t in source}
    declined = _declined(workdir / DECLINED)
    # a song that has a place already, or keeps its old date: a yes would take it from there
    taken = ({s.spotify_id for s in plan.saves if s.source_row} | {k["spotify_id"] for k in plan.kept}
             | {t.id for t in liked if plan.cutoff and t.added_at < plan.cutoff})
    todo = [u for u in plan.unmatched if u.get("spotify_id") and u["spotify_id"] not in taken and _key(u) not in declined]
    todo.sort(key=lambda u: when[u["source_row"]], reverse=plan.latest)
    if not todo:
        return 0
    print(f"Songs left out that have a near match on Spotify: {len(todo)}. A yes puts the song in the plan, at the place "
          "where you liked it.\nNothing on Spotify changes until you run apply.")
    yes = 0
    for n, u in enumerate(todo, 1):
        if u["spotify_id"] in taken:                # just chosen for another row
            continue
        print(f"\n{n} of {len(todo)}\n{_describe(u, plan, when)}")
        answer = _answer()
        if answer == "q":
            break
        if answer == "y":
            _append(workdir / "overrides.csv", u)
            taken.add(u["spotify_id"])
            yes += 1
        elif answer == "n":
            _append(workdir / DECLINED, u)
    print(f"\nAdded to the plan: {yes}. Your answers are in {workdir / 'overrides.csv'} (yes) and {workdir / DECLINED} (no). "
          "To change one, delete its row and run plan again.\n")
    return yes


def _answer() -> str:
    while True:
        try:
            answer = input(QUESTION).strip().lower()
        except EOFError:
            print()
            return "q"
        if answer in ("", "y", "yes", "n", "no", "q", "quit"):
            return answer[:1]
        print("Please type y, n or q, or press Enter.")


def _describe(u: dict, plan: Plan, when: dict) -> str:
    before, after = _neighbors(plan, when[u["source_row"]])
    length = lambda s: f" ({s})" if s else ""
    lines = [("In your export", f"{u['title']} - {u['artist']}{length(u['length'])}"),
             ("On Spotify", f"{u['on_spotify']}{length(u['spotify_length'])}"),
             ("Listen", f"https://open.spotify.com/track/{u['spotify_id']}"),
             ("Not added because", WHY[u["status"]] + (f", {u['similarity']} alike" if u.get("similarity") else ""))]
    if u["liked_at"]:
        lines.append(("You liked it", u["liked_at"][:10]))
    lines += [("Goes after", before or "nothing: it would be your oldest song here"),
              ("and before", after or "nothing: it would be your newest song here")]
    return "\n".join(f"  {name + ':':<19}{value}" for name, value in lines)


def _neighbors(plan: Plan, key: tuple) -> tuple[str, str]:
    """The songs saved just before and just after a like with this key ("" at either end)."""
    before = after = ""
    for s in plan.saves:                            # oldest first
        name = f"{s.title} - {s.artist}" + (f" ({s.real_date[:10]})" if s.real_date else "")
        if (s.real_date, -int(s.source_row or 0)) > key:
            after = name
            break
        before = name
    return before, after


def _key(row: dict) -> tuple:
    """Not the row number: that moves when the export is made again."""
    return row["title"], row["artist"], row["spotify_id"]


def _declined(path: pathlib.Path) -> set:
    if not path.exists():
        return set()
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {_key(r) for r in csv.DictReader(f) if {"title", "artist", "spotify_id"} <= r.keys()}


def _append(path: pathlib.Path, row: dict) -> None:
    """Add a row under the columns the file already has: the user may have made overrides.csv by hand."""
    old = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    columns = next(csv.reader(old.splitlines()), None) or ["source_row", "title", "artist", "spotify_id", "on_spotify"]
    with open(path, "a", encoding="utf-8", newline="") as f:
        if old and not old.endswith("\n"):
            f.write("\n")
        w = csv.DictWriter(f, columns, extrasaction="ignore")
        if not old:
            w.writeheader()
        w.writerow({k: v for k, v in row.items() if k != "keep_also"})
