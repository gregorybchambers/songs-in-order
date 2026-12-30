# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Carry out a plan: snapshot, removals, re-saves, then late likes. Resumable.

Every action is appended to run_log.csv as it happens. A re-run skips what the log
shows as done, so a run stopped by Spotify's daily limit (or Ctrl-C) just continues.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import pathlib

from .backend import MAX_IDS, Backend, QuotaExceeded
from .model import UTC, LikedTrack, iso
from .planner import Plan, Step

EXIT_QUOTA = 75       # EX_TEMPFAIL: try again later
REPORT_EVERY = 50     # saves
LOG_COLS = ["kind", "spotify_id", "status", "utc", "title"]


def _now() -> str:
    return iso(dt.datetime.now(UTC))


class RunLog:
    """persist=False (dry run): reads the real log, so progress shows, but writes nothing to it."""

    def __init__(self, workdir: pathlib.Path, persist: bool = True):
        self.path = workdir / "run_log.csv"
        self.persist = persist
        self.rows = []
        if self.path.exists():
            with open(self.path, encoding="utf-8", newline="") as f:
                self.rows = list(csv.DictReader(f))

    def done(self, kind: str) -> set:
        return {r["spotify_id"] for r in self.rows if r["kind"] == kind and r["status"] == "200"}

    def started(self) -> bool:
        """Whether anything on Spotify has changed."""
        return any(r["status"] == "200" for r in self.rows)

    def last_saved(self) -> str | None:
        for r in reversed(self.rows):
            if r["kind"] in ("save", "late") and r["status"] == "200":
                return r["spotify_id"]
        return None

    def add(self, kind: str, sid: str, status: int, title: str) -> None:
        row = dict(zip(LOG_COLS, [kind, sid, str(status), _now(), title]))
        self.rows.append(row)
        if not self.persist:
            return
        new = not self.path.exists()
        with open(self.path, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, LOG_COLS)
            if new:
                w.writeheader()
            w.writerow(row)


def late_likes(workdir: pathlib.Path) -> list[dict]:
    """Songs liked between runs, as state.json remembers them: newest first within a run."""
    path = workdir / "state.json"
    return json.loads(path.read_text())["late_likes"] if path.exists() else []


def find_late_likes(backend: Backend, log: RunLog) -> list[LikedTrack]:
    """Likes added above our last save since the previous run (newest first)."""
    last = log.last_saved()
    if not last:
        return []
    top = backend.liked(stop_at=last)
    if not top or top[-1].id != last:
        print("Note: the last song this tool saved is no longer in Liked Songs (unliked?). Late likes not checked.")
        return []
    ours = log.done("save") | log.done("late")
    return [t for t in top[:-1] if t.id not in ours]


def apply_plan(plan: Plan, removals: list[Step], backend: Backend, workdir: pathlib.Path,
               leave_late_likes: bool = False) -> int:
    log = RunLog(workdir, persist=backend.writes)
    try:
        _snapshot(backend, workdir)
        late = _note_late_likes(plan, backend, log, workdir, leave_late_likes)
        _remove(removals, backend, log)
        _save(plan.saves, backend, log)
        if not leave_late_likes:
            _move_late_likes(late, backend, log)
    except QuotaExceeded as e:
        left = len([s for s in plan.saves if s.spotify_id not in log.done("save")])
        print(f"\nSpotify's daily limit is reached. Nothing is lost: {left} re-saves remain.\n"
              f"Run apply again {e.when} and it will continue where it stopped.")
        return EXIT_QUOTA
    bad = {(r["kind"], r["spotify_id"]) for r in log.rows if r["status"] != "200"} - {
        (kind, sid) for kind in ("remove", "save", "late") for sid in log.done(kind)}
    if bad:
        print(f"{len(bad)} actions failed (see {log.path}); run apply again to retry them.\n"
              "If the same songs fail every time, open https://open.spotify.com/track/ followed by the spotify_id to see "
              "whether Spotify still has them. verify lists the ones that couldn't be saved.")
        return 1
    if not backend.writes:
        print("Dry run finished; nothing on Spotify changed. To make these changes, run apply without --dry-run.")
        return 0
    print("Done. Run verify to check the result.")
    return 0


def _snapshot(backend: Backend, workdir: pathlib.Path) -> None:
    path = workdir / "snapshot.json"
    if path.exists() or not backend.writes:
        return
    liked = backend.liked()
    path.write_text(json.dumps([t.to_dict() for t in liked], indent=1), encoding="utf-8")
    print(f"Snapshot of {len(liked)} Liked Songs saved to {path} (your undo list).")


def _note_late_likes(plan: Plan, backend: Backend, log: RunLog, workdir: pathlib.Path, leave: bool) -> list[dict]:
    """Remember what was liked since the last run, and return every late like of this rebuild."""
    late = late_likes(workdir)
    known = {t["id"] for t in late} | {s.spotify_id for s in plan.saves}
    fresh = [t for t in find_late_likes(backend, log) if t.id not in known]
    if not fresh:
        return late
    late += [t.to_dict() for t in fresh]
    if backend.writes:
        (workdir / "state.json").write_text(json.dumps({"late_likes": late}, indent=1))
    names = "; ".join(f"{t.title} - {t.artist}" for t in fresh)
    if leave:
        print(f"{len(fresh)} song(s) were liked since the last run; leaving them where they are: {names}\n"
              "  verify will report songs out of place because of this.")
    else:
        print(f"{len(fresh)} song(s) were liked since the last run. They'll be moved above your rebuilt "
              f"history at the end: {names}")
    return late


def _remove(removals: list[Step], backend: Backend, log: RunLog) -> None:
    before = log.done("remove")
    todo = [s for s in removals if s.spotify_id not in before]
    removed = 0
    for k in range(0, len(todo), MAX_IDS):
        batch = todo[k:k + MAX_IDS]
        status = backend.remove([s.spotify_id for s in batch])
        for s in batch:
            log.add("remove", s.spotify_id, status, s.title)
        if status == 200:
            removed += len(batch)
        else:
            print(f"Removing {len(batch)} songs failed with status {status}; the next run will try again.")
    if removed:
        print(f"{'Removed' if backend.writes else 'Would remove'} {removed} extra copies.")


def _save(saves: list[Step], backend: Backend, log: RunLog) -> None:
    before = log.done("save")
    todo = [s for s in saves if s.spotify_id not in before]
    print(f"Re-saves: {len(saves) - len(todo)} done earlier, {len(todo)} to go.")
    failed = 0
    for n, s in enumerate(todo, 1):
        backend.pace()
        status = backend.save(s.spotify_id)
        log.add("save", s.spotify_id, status, s.title)
        failed += status != 200
        if n % REPORT_EVERY == 0 or n == len(todo):
            print(f"  {'saved' if backend.writes else 'would save'} {n - failed}/{len(todo)}"
                  + (f" ({failed} failed)" if failed else ""))


def _move_late_likes(late: list[dict], backend: Backend, log: RunLog) -> None:
    before, moved = log.done("late"), 0
    for t in reversed(late):                        # oldest first
        if t["id"] not in before:
            backend.pace()
            status = backend.save(t["id"])
            log.add("late", t["id"], status, t["title"])
            moved += status == 200
    if moved:
        print(f"{'Moved' if backend.writes else 'Would move'} {moved} late like(s) back above the rebuilt history.")
