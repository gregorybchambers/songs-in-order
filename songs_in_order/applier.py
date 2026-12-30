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

    def add(self, kind: str, sid: str, status, title: str = "") -> None:
        if self.persist:
            self._append(kind, sid, status, title)
        self.rows.append(dict(zip(LOG_COLS, [kind, sid, str(status), _now(), title])))

    def _append(self, kind: str, sid: str, status, title: str) -> None:
        new = not self.path.exists()
        with open(self.path, "a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(LOG_COLS)
            w.writerow([kind, sid, status, _now(), title])


def _resume_at(seconds: int) -> str:
    when = dt.datetime.now().astimezone() + dt.timedelta(seconds=seconds)
    return when.strftime("%a %d %b %H:%M %Z")


def find_late_likes(backend: Backend, log: RunLog, plan: Plan) -> list[LikedTrack]:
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
               leave_late_likes: bool = False, log_every: int = 50) -> int:
    log = RunLog(workdir, persist=backend.writes)
    state_path = workdir / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {"late_likes": []}
    try:
        snap = workdir / "snapshot.json"
        if not snap.exists() and backend.writes:
            liked = backend.liked()
            snap.write_text(json.dumps([t.to_dict() for t in liked], indent=1), encoding="utf-8")
            print(f"Snapshot of {len(liked)} Liked Songs saved to {snap} (your undo list).")

        late = find_late_likes(backend, log, plan)
        planned = {s.spotify_id for s in plan.saves}
        known = {t["id"] for t in state["late_likes"]}
        fresh = [t for t in late if t.id not in planned and t.id not in known]
        if fresh:
            state["late_likes"] += [t.to_dict() for t in fresh]
            if backend.writes:
                state_path.write_text(json.dumps(state, indent=1))
            names = "; ".join(f"{t.title} - {t.artist}" for t in fresh)
            if leave_late_likes:
                print(f"{len(fresh)} song(s) were liked since the last run; leaving them where they are: {names}\n"
                      "  verify will report songs out of place because of this.")
            else:
                print(f"{len(fresh)} song(s) were liked since the last run. They'll be moved above your rebuilt "
                      f"history at the end: {names}")

        removed = log.done("remove")
        todo = [s for s in removals if s.spotify_id not in removed]
        for k in range(0, len(todo), MAX_IDS):
            batch = todo[k:k + MAX_IDS]
            status = backend.remove([s.spotify_id for s in batch])
            for s in batch:
                log.add("remove", s.spotify_id, status, s.title)
            if status != 200:
                print(f"Removal batch failed with status {status}; it will be retried on the next run.")
        if todo:
            print(f"{'Removed' if backend.writes else 'Would remove'} {len(todo)} extra copies.")

        saved = log.done("save")
        todo = [s for s in plan.saves if s.spotify_id not in saved]
        print(f"Re-saves: {len(plan.saves) - len(todo)} done earlier, {len(todo)} to go.")
        failed = 0
        for n, s in enumerate(todo, 1):
            backend.pace()
            status = backend.save(s.spotify_id)
            log.add("save", s.spotify_id, status, s.title)
            failed += status != 200
            if n % log_every == 0 or n == len(todo):
                print(f"  {'saved' if backend.writes else 'would save'} {n}/{len(todo)}" + (f" ({failed} failed)" if failed else ""))

        if not leave_late_likes:
            moved = log.done("late")
            pending = [t for t in reversed(state["late_likes"]) if t["id"] not in moved]   # oldest first
            for t in pending:
                backend.pace()
                log.add("late", t["id"], backend.save(t["id"]), t["title"])
            if pending:
                print(f"{'Moved' if backend.writes else 'Would move'} {len(pending)} late like(s) back above the rebuilt history.")
    except QuotaExceeded as e:
        left = len([s for s in plan.saves if s.spotify_id not in log.done("save")])
        when = "now (the demo fast-forwards the clock)" if backend.name.startswith("demo") else \
            f"after {_resume_at(e.retry_after)}"
        print(f"\nSpotify's daily limit is reached. Nothing is lost: {left} re-saves remain.\n"
              f"Run apply again {when} and it will continue where it stopped.")
        return EXIT_QUOTA
    bad = [r for r in log.rows if r["status"] != "200" and r["spotify_id"] not in log.done(r["kind"])]
    if bad:
        print(f"{len(bad)} actions failed (see {workdir / 'run_log.csv'}); run apply again to retry them.\n"
              "If the same songs fail every time, open https://open.spotify.com/track/ followed by the spotify_id to see "
              "whether Spotify still has them. verify lists the ones that couldn't be saved.")
        return 1
    if not backend.writes:
        print("Dry run finished; nothing on Spotify changed. To make these changes, run apply without --dry-run.")
        return 0
    print("Done. Run verify to check the result.")
    return 0
