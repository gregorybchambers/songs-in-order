# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Build the save order and the removal list. Writes files; changes nothing on Spotify.

Save order (oldest first):
  * dated source: every matched source song with its real like date, plus Spotify-only
    likes added on/after the cutoff (oldest source like), sorted by date. Likes older
    than the cutoff are never touched.
  * undated source: matched source songs in file order, oldest (last row) first.
    Spotify-only likes are left alone.
Removals: likes that pair with a source song but are not its keeper, added on or after
the transfer start (detected from the save burst, or --since), for the user to review.
keep_before (--keep-before): likes added before this date are never re-saved or removed,
in either mode, so they keep their dates.
find (--add-missing): looks up a source song that isn't liked yet. What it finds is saved in
its place in the order, and listed in additions.csv for the user to review.
For a song it doesn't find, it can name the nearest one it turned down. That is listed in unmatched.csv,
whose rows can be used as overrides.csv. A saved song in another length also takes that row's like date.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import pathlib
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from .lookup import LENGTH, REMIX, SIMILAR, Answer
from .matching import EXTRA, KEEP, NOT_LIKED, ONLY, OTHER, OTHER_LIKED, REPEAT, SAME_LENGTH, MatchResult, match
from .model import UTC, LikedTrack, SourceTrack, iso, parse_iso
from .progress import progress

SAVES_PER_DAY = 700      # observed, not published by Spotify
NEW_LIKE = "not liked yet"
BY_HAND = "chosen in overrides.csv"
NOT_FOUND, OTHER_FOUND = "NOT_FOUND_ON_SPOTIFY", "ONLY_OTHER_VERSION_ON_SPOTIFY"
CHECK_ARTIST = "SAME_REMIX_CHECK_ARTIST"      # nothing in the export confirms who it is by
CHECK_TITLE = "SIMILAR_TITLE_CHECK_IT"
UNMATCHED_COLS = ["source_row", "title", "artist", "status", "liked_at", "spotify_id", "on_spotify", "length",
                  "spotify_length", "similarity", "note"]
LONG_SET, SET_NOTE = 15 * 60, "long: maybe a full set or mix"    # seconds; Spotify may have it as an album or playlist
KEPT_COLS = ["source_row", "title", "artist", "liked_at", "spotify_id", "on_spotify", "liked_on_spotify", "reason"]
BURST_COUNT, BURST_WINDOW = 20, dt.timedelta(hours=1)

Find = Callable[[SourceTrack], Answer]


@dataclass
class Step:
    step: int
    kind: str              # save | remove
    spotify_id: str
    title: str
    artist: str
    source_row: str = ""   # "" for Spotify-only
    real_date: str = ""    # the date this song was really liked (when known)
    reason: str = ""
    in_export: str = ""    # new likes only: the song as the export names it
    length: str = ""       # new likes only, as are the next two: m:ss in the export
    spotify_length: str = ""
    seconds_off: str = ""  # "+18" when Spotify's is longer; "" within the usual tolerance


@dataclass
class Plan:
    mode: str                      # dated | order-only
    cutoff: str                    # ISO; likes older than this are never touched ("" when order-only)
    since: str                     # ISO; removals only for likes added on/after this ("" = no removals)
    saves: list = field(default_factory=list)
    removals: list = field(default_factory=list)
    unmatched: list = field(default_factory=list)
    untouched: int = 0
    created: str = ""
    looked_up: bool = False        # songs without a match were searched for on Spotify
    kept: list = field(default_factory=list)      # export songs that need no save of their own, and why
    source_rows: int = 0           # how many songs the export has
    latest: bool = False           # a song on several rows is placed at its latest like, not its first
    undated_older: int = 0         # order-only: re-saves of songs liked before the transfer, or of any like if none

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=1)

    @classmethod
    def from_json(cls, s: str) -> "Plan":
        d = json.loads(s)
        d["saves"] = [Step(**x) for x in d["saves"]]
        d["removals"] = [Step(**x) for x in d["removals"]]
        return cls(**d)


def fill_dates(source: list[SourceTrack]) -> int:
    """Give undated rows a date between their neighbours so order is kept: the row
    below (older) + 1 s, filled bottom-up. Returns how many rows were filled."""
    if not any(t.added for t in source):
        return 0
    one, filled = dt.timedelta(seconds=1), 0
    for i in range(len(source) - 2, -1, -1):
        if source[i].added is None and source[i + 1].added:
            source[i].added = source[i + 1].added + one
            filled += 1
    for i in range(len(source)):
        if source[i].added is None:
            source[i].added = source[i - 1].added - one
            filled += 1
    return filled


def detect_transfer_start(liked: list[LikedTrack], m: MatchResult) -> str:
    """First moment when BURST_COUNT likes that pair with the source landed within an hour."""
    times = sorted(parse_iso(liked[j].added_at) for j, r in m.role.items() if r != ONLY)
    for a in range(len(times)):
        b = a + BURST_COUNT - 1
        if b < len(times) and times[b] - times[a] <= BURST_WINDOW:
            return iso(times[a])
    return ""


def apply_overrides(m: MatchResult, liked: list[LikedTrack], path: pathlib.Path, source: list[SourceTrack]) -> tuple[dict, set]:
    """Returns ({row: id chosen for it that isn't liked yet}, ids never to remove). overrides.csv: source_row,spotify_id[,keep_also]. Sets the keeper for a row (the id may be
    a song not liked yet). keep_also=yes keeps that like as a second copy (never removed).
    A title column, as in a copy of unmatched.csv, is checked against the row it is for."""
    chosen, keep_also = {}, set()
    if not path.exists():
        return chosen, keep_also
    titles = {t.row: t.title for t in source}
    index = {t.id: j for j, t in enumerate(liked)}
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        _need(path, rows, "source_row", "spotify_id")
        for r in rows:
            sid = (r["spotify_id"] or "").strip()
            if not sid:                             # a row of unmatched.csv with nothing to suggest
                continue
            if not (r["source_row"] or "").strip().isdigit() or int(r["source_row"]) not in titles:
                raise SystemExit(f"{path}: there is no source_row \"{r['source_row']}\" in the export. Copy the number "
                                 f"from {path.with_name('unmatched.csv')}, not your spreadsheet's row number.")
            if not sid.isalnum():
                raise SystemExit(f"{path}: \"{sid}\" is not a Spotify id. Use only the part of the song's link after "
                                 "/track/ and before any ?")
            row = int(r["source_row"])
            if r.get("title") and r["title"] != titles[row]:
                raise SystemExit(f"{path}: row {row} is no longer \"{r['title']}\". The rows have moved since this file "
                                 f"was made. Take the new source_row from {path.with_name('unmatched.csv')}, or delete the line.")
            if (r.get("keep_also") or "").strip().lower() in ("yes", "y", "1", "true"):
                keep_also.add(sid)
                continue
            chosen.pop(row, None)
            old = m.keeper.pop(row, None)
            if old is not None:
                m.role[old] = EXTRA
            if sid in index:
                for k, v in list(m.keeper.items()):
                    if v == index[sid]:
                        del m.keeper[k]
                m.keeper[row] = index[sid]
                m.role[index[sid]] = KEEP
            else:
                chosen[row] = sid
    return chosen, keep_also


def find_missing(source: list[SourceTrack], liked: list[LikedTrack], m: MatchResult, overridden: dict,
                 find: Find) -> tuple[dict, dict, dict]:
    """Look up source songs that have no keeper. Returns ({row: track to add},
    {row: id of the track, for a song that another row already has}, {row: Answer, when nothing was found}).
    A find that is liked after all (matching didn't see it) becomes that row's keeper instead."""
    index = {t.id: j for j, t in enumerate(liked)}
    used = {liked[j].id for j in m.keeper.values()} | set(overridden.values())
    new, repeats, misses = {}, {}, {}
    todo = [t for t in source if t.row not in m.keeper and t.row not in overridden and m.status(t.row) != REPEAT]
    for n, t in enumerate(todo, 1):
        progress.show(f"Looking up song {n} of {len(todo)}, {len(new)} found so far", log=n % 10 == 1)
        answer = find(t)
        hit = answer.found
        if hit is None:
            misses[t.row] = answer
        elif hit.id in used:
            repeats[t.row] = hit.id
        else:
            used.add(hit.id)
            if hit.id in index:
                m.keeper[t.row] = index[hit.id]
                m.role[index[hit.id]] = KEEP
            else:
                new[t.row] = hit
    progress.clear()
    return new, repeats, misses


def like_dates(source: list[SourceTrack], liked: list[LikedTrack], m: MatchResult, row_ids: dict, repeats: dict,
               misses: dict, latest: bool) -> dict:
    """{track id: its like date}: the first (or latest) of all the rows that stand for that track. Those are
    the row it is saved for, repeats of it, and videos of it in another length. Another mix doesn't count."""
    saved, dates = set(row_ids.values()), {}
    good = {}
    for p in m.pairs:
        if p.good and liked[p.liked].id in saved:
            good.setdefault(p.row, liked[p.liked].id)
    for t in source:
        sid = row_ids.get(t.row) or repeats.get(t.row)
        if not sid and not t.spotify_id:            # a row that names another Spotify id is a separate release
            sid = good.get(t.row)
            miss = misses.get(t.row)
            if not sid and miss and miss.why == LENGTH and miss.near.id in saved:
                sid = miss.near.id
        if sid:
            dates.setdefault(sid, []).append(t.added)
    return {sid: (max if latest else min)(d) for sid, d in dates.items()}


def _clock(seconds: int) -> str:
    if seconds >= 3600:
        return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
    return f"{seconds // 60}:{seconds % 60:02d}" if seconds else ""


def _export_row(t: SourceTrack, really_dated: set) -> dict:
    """How kept.csv and unmatched.csv name a song of the export. A date that was filled in isn't shown."""
    return {"source_row": t.row, "title": t.title, "artist": t.artist,
            "liked_at": iso(t.added) if t.row in really_dated else ""}


def _other_liked(t: SourceTrack, liked: list[LikedTrack], m: MatchResult) -> tuple[LikedTrack, bool] | None:
    """The nearest other version of the song in Liked Songs that no row uses, and whether it is the same mix."""
    pairs = [p for p in m.pairs if p.row == t.row and m.role[p.liked] == OTHER]
    best = min(pairs, key=lambda p: (not p.mix_same, p.dur_diff, not liked[p.liked].explicit), default=None)
    return (liked[best.liked], best.mix_same) if best else None


def _unmatched_row(t: SourceTrack, status: str, saved: set, miss: Answer | None, really_dated: set,
                   other: tuple[LikedTrack, bool] | None) -> dict:
    """status is NOT_LIKED or another reason of matching's; miss is the answer when the song was looked up;
    other is _other_liked's."""
    if miss and status == NOT_LIKED:
        status = NOT_FOUND
    row = {**_export_row(t, really_dated), "status": status, "length": _clock(t.duration),
           "note": SET_NOTE if t.duration > LONG_SET else ""}
    if miss and status == OTHER_LIKED and other:
        version, same_mix = other
        if same_mix or miss.why != LENGTH:
            return {**row, **_suggestion(version)}
        return {**row, "status": OTHER_FOUND, **_suggestion(miss.near)}     # the right mix beats a liked wrong one
    if status != NOT_FOUND or not miss.near:
        return row
    near = miss.near
    found = {REMIX: CHECK_ARTIST, SIMILAR: CHECK_TITLE}.get(miss.why, OTHER_FOUND)
    if near.id in saved and found == OTHER_FOUND:
        return {**row, "status": REPEAT}            # saved for another row already
    return {**row, "status": found, **_suggestion(near), "similarity": f"{miss.score}%" if miss.score else ""}


def _suggestion(x: LikedTrack) -> dict:
    return {"spotify_id": x.id, "on_spotify": f"{x.title} - {x.artist}", "spotify_length": _clock(x.duration)}


def build_plan(source: list[SourceTrack], liked: list[LikedTrack], since: str = "",
               overrides: pathlib.Path | None = None, keep_before: str = "",
               find: Find | None = None, latest: bool = False) -> Plan:
    m = match(source, liked)
    chosen, keep_also = apply_overrides(m, liked, overrides, source) if overrides else ({}, set())
    new, repeats, misses = find_missing(source, liked, m, chosen, find) if find else ({}, {}, {})
    dated = any(t.added for t in source)
    really_dated = {t.row for t in source if t.added}
    if dated:
        fill_dates(source)
    cutoff = iso(min(t.added for t in source)) if dated else ""
    if keep_before:
        keep_before = iso(parse_iso(keep_before))
        cutoff = max(cutoff, keep_before)
    since = since or detect_transfer_start(liked, m)
    row_ids = {**{r: liked[j].id for r, j in m.keeper.items()}, **chosen, **{r: x.id for r, x in new.items()}}
    dates = like_dates(source, liked, m, row_ids, repeats, misses, latest) if dated else {}

    kept = []
    def leave(t: SourceTrack, sid: str, name: str, at: str, why: str) -> None:
        kept.append({**_export_row(t, really_dated), "spotify_id": sid, "on_spotify": name, "liked_on_spotify": at,
                     "reason": why})

    items = []   # (sort key, Step)
    for t in source:
        extra = {}
        if t.row in m.keeper:
            lk = liked[m.keeper[t.row]]
            sid, title, artist = lk.id, lk.title, lk.artist
            if cutoff and lk.added_at < cutoff:
                leave(t, sid, f"{title} - {artist}", lk.added_at, f"already liked on Spotify before {cutoff[:10]}")
                continue                    # it keeps its older date
        elif t.row in chosen:
            sid, title, artist, extra = chosen[t.row], t.title, t.artist, {"reason": BY_HAND}
        elif t.row in new:
            sid, title, artist, extra = new[t.row].id, new[t.row].title, new[t.row].artist, _new_like(t, new[t.row])
        else:
            continue
        date = iso(dates[sid]) if dated else ""
        items.append(((date, 0, -t.row), Step(0, "save", sid, title, artist, str(t.row), date, **extra)))
    if dated:
        for j, lk in enumerate(liked):     # liked is newest first: -j keeps same-second order
            if m.role[j] == ONLY and lk.added_at >= cutoff:
                items.append(((lk.added_at, 1, j), Step(0, "save", lk.id, lk.title, lk.artist, "", lk.added_at)))
    items.sort(key=lambda x: x[0])
    saves, saved, by_row = [], set(), {str(t.row): t for t in source}
    for _, s in items:
        if s.spotify_id not in saved:
            saved.add(s.spotify_id)
            saves.append(s)
        elif s.source_row:
            leave(by_row[s.source_row], s.spotify_id, f"{s.title} - {s.artist}", "", "same Spotify track as another row")

    removals = _removals(liked, m, max(since, keep_before), saved | keep_also) if since else []
    for n, s in enumerate(removals + saves, 1):
        s.step = n
    unmatched = [_unmatched_row(t, REPEAT if t.row in repeats else m.status(t.row), saved, misses.get(t.row), really_dated,
                                _other_liked(t, liked, m))
                 for t in source if t.row not in row_ids]
    touched = saved | {s.spotify_id for s in removals}
    liked_at = {t.id: t.added_at for t in liked}
    older = sum(1 for s in saves if s.spotify_id in liked_at and not (since and liked_at[s.spotify_id] >= since))
    return Plan("dated" if dated else "order-only", cutoff, since, saves, removals, unmatched,
                untouched=sum(1 for t in liked if t.id not in touched),
                created=iso(dt.datetime.now(UTC)), looked_up=find is not None,
                kept=sorted(kept, key=lambda k: k["source_row"]), source_rows=len(source), latest=latest,
                undated_older=0 if dated or keep_before else older)


def _new_like(t: SourceTrack, x: LikedTrack) -> dict:
    """What additions.csv shows to compare a song found on Spotify with the export's."""
    off = x.duration - t.duration if x.duration and t.duration else 0
    return {"reason": NEW_LIKE, "in_export": f"{t.title} - {t.artist}", "length": _clock(t.duration),
            "spotify_length": _clock(x.duration), "seconds_off": f"{off:+d}" if abs(off) > SAME_LENGTH else ""}


def _removals(liked: list[LikedTrack], m: MatchResult, since: str, keep: set) -> list[Step]:
    """Likes added on or after since that pair with a source song but aren't the one to keep."""
    reasons = {EXTRA: "extra copy of the same mix", OTHER: "other version"}
    return [Step(0, "remove", lk.id, lk.title, lk.artist, ",".join(map(str, m.rows_for[j])), lk.added_at, reasons[m.role[j]])
            for j, lk in enumerate(liked) if m.role[j] in reasons and lk.added_at >= since and lk.id not in keep]


def write_plan_files(plan: Plan, workdir: pathlib.Path) -> None:
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "plan.json").write_text(plan.to_json(), encoding="utf-8")
    cols = ["step", "kind", "spotify_id", "title", "artist", "source_row", "real_date", "reason"]
    with open(workdir / "plan.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for s in plan.removals + plan.saves:
            w.writerow([getattr(s, c) for c in cols])
    with open(workdir / "removals.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["spotify_id", "title", "artist", "liked_at", "reason", "source_rows"])
        for s in plan.removals:
            w.writerow([s.spotify_id, s.title, s.artist, s.real_date, s.reason, s.source_row])
    with open(workdir / "additions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["spotify_id", "title", "artist", "in_export", "source_row", "length", "spotify_length", "seconds_off"])
        for s in new_likes(plan.saves):
            w.writerow([s.spotify_id, s.title, s.artist, s.in_export, s.source_row, s.length, s.spotify_length, s.seconds_off])
    with open(workdir / "kept.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, KEPT_COLS)
        w.writeheader()
        w.writerows(plan.kept)
    with open(workdir / "unmatched.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, UNMATCHED_COLS)
        w.writeheader()
        w.writerows(plan.unmatched)


def unaccounted(plan: Plan) -> list[int]:
    """Export rows that are in no list. Always empty unless there is a bug."""
    listed = ({int(s.source_row) for s in plan.saves if s.source_row} | {u["source_row"] for u in plan.unmatched}
              | {k["source_row"] for k in plan.kept})
    return [r for r in range(plan.source_rows) if r not in listed]


def new_likes(saves: list[Step]) -> list[Step]:
    return [s for s in saves if s.reason == NEW_LIKE]


def _need(path: pathlib.Path, rows: csv.DictReader, *columns: str) -> None:
    missing = [c for c in columns if c not in (rows.fieldnames or [])]
    if missing:
        raise SystemExit(f"{path}: no {' or '.join(missing)} column, so nothing was done. Keep the first row as it was, and "
                         "save as CSV with commas: some spreadsheet apps use semicolons.")


def _listed_ids(path: pathlib.Path) -> set:
    if not path.exists():
        return set()
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        _need(path, rows, "spotify_id")
        return {(r["spotify_id"] or "").strip() for r in rows}


def reviewed_removals(plan: Plan, workdir: pathlib.Path) -> list[Step]:
    """The removals the user left in removals.csv (deleting a row keeps that song)."""
    ids = _listed_ids(workdir / "removals.csv")
    return [s for s in plan.removals if s.spotify_id in ids]


def reviewed_saves(plan: Plan, workdir: pathlib.Path) -> list[Step]:
    """The saves, less any new like the user deleted from additions.csv."""
    ids = _listed_ids(workdir / "additions.csv")
    return [s for s in plan.saves if s.reason != NEW_LIKE or s.spotify_id in ids]


def summary(plan: Plan, workdir: pathlib.Path) -> str:
    additions, unmatched = workdir / "additions.csv", workdir / "unmatched.csv"
    lines = [f"Mode: {plan.mode}; " + (f"likes before {plan.cutoff[:10]} are never touched" if plan.cutoff else
                                       "Spotify likes not in the export are left as they are")]

    if plan.mode == "order-only":
        lines.append("  No like dates, so the order is the file's own, newest like first. If the first and last saves below "
                     "are the wrong way round, export again")
    if plan.undated_older:
        before = f"before {plan.since[:10]}" if plan.since else "on Spotify already"
        lines.append(f"  WARNING: {plan.undated_older} songs you liked {before} would lose their like date. To keep "
                     f"those dates, run plan again with --keep-before {plan.since[:10] or 'YYYY-MM-DD'}")

    new = len(new_likes(plan.saves))
    by_hand = sum(s.reason == BY_HAND for s in plan.saves)
    lines.append(f"Re-saves: {len(plan.saves) - new - by_hand} (each gets today's date; order is what's preserved)")
    if plan.looked_up:
        lines.append(f"New likes: {new} (found on Spotify, not liked yet; see {additions})")
    off = sum(bool(s.seconds_off) for s in plan.saves)
    if off:
        lines.append(f"  {off} of them are longer or shorter on Spotify: check seconds_off in {additions}")
    if by_hand:
        lines.append(f"New likes you chose: {by_hand} (from {workdir / 'overrides.csv'})")

    removals = f"Removals proposed: {len(plan.removals)}"
    if plan.removals:
        reasons = Counter(s.reason for s in plan.removals)
        removals += " (" + ", ".join(f"{reason}: {n}" for reason, n in reasons.items()) + ")"
    if plan.since:
        removals += (f"; transfer taken to start {plan.since[:16].replace('T', ' ')} UTC. "
                     "If that's wrong, run plan again with --since YYYY-MM-DD")
    else:
        removals += ("; no transfer burst found. That's right if you never used a transfer service. "
                     "If you did, run plan again with --since and the day it ran, YYYY-MM-DD")
    lines.append(removals)

    hint = "" if plan.looked_up or not plan.unmatched else "; run plan with --add-missing to look for them on Spotify"
    lines.append(f"Source songs without a match: {len(plan.unmatched)} (see {unmatched}{hint})")
    status = Counter(u["status"] for u in plan.unmatched)
    if status[OTHER_FOUND]:
        lines.append(f"  {status[OTHER_FOUND]} of them are on Spotify in another length or mix only: "
                     f"pick the ones you want from {unmatched}")
    if status[CHECK_ARTIST]:
        lines.append(f"  {status[CHECK_ARTIST]} of them have the same title and named remix on Spotify: "
                     f"check the artist in {unmatched}")
    if status[CHECK_TITLE]:
        lines.append(f"  {status[CHECK_TITLE]} of them have a similar title by the same artist on Spotify: "
                     f"check the title in {unmatched}")
    sets = sum(bool(u["note"]) for u in plan.unmatched)
    if sets:
        lines.append(f"  {sets} of them run over {LONG_SET // 60} minutes, maybe a full set or mix: see note in {unmatched}")

    if plan.kept:
        lines.append(f"Export songs left as they are: {len(plan.kept)} (already liked before the cutoff, or the same track "
                     f"as another row; see {workdir / 'kept.csv'})")
    lost = unaccounted(plan)
    lines.append(f"Export songs accounted for: {plan.source_rows - len(lost)} of {plan.source_rows}")
    if lost:
        lines[-1] += (f". Missing source_row: {', '.join(map(str, lost))}. "
                      "This is a bug: please report it before you run apply")

    lines.append(f"Untouched likes: {plan.untouched}")
    days = math.ceil((len(plan.saves) + len(plan.removals)) / SAVES_PER_DAY)
    lines.append(f"Estimated days: {days}, at roughly {SAVES_PER_DAY} calls a day (observed, not published)")
    if plan.saves:
        lines.append("First saves (oldest): " + "; ".join(f"{s.title} - {s.artist}" for s in plan.saves[:3]))
        lines.append("Last saves (newest): " + "; ".join(f"{s.title} - {s.artist}" for s in plan.saves[-3:]))
    return "\n".join(lines)
