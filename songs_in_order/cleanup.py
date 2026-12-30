# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Offer to delete a finished rebuild's files. Spotify's Developer Terms (IV.3.1.1) allow storing its data
only while it is needed.

plan.csv stays, because a later combined rebuild needs it. So do the user's own files: exports, dates.csv
(from TIDAL) and the Spotify login.
"""
from __future__ import annotations

import pathlib
import sys

from .applier import RunLog
from .planner import Plan, Step

# plan.json goes first: with the plan but no run log, apply would start the whole rebuild again
FILES = {
    "plan.json": "the plan, as apply and verify read it",
    "snapshot.json": "your likes before the rebuild, with their original like dates",
    "run_log.csv": "the undo record: which songs were removed and saved",
    "removals.csv": "the songs you agreed to remove",
    "additions.csv": "the songs you agreed to add",
    "kept.csv": "export songs that were left as they are",
    "unmatched.csv": "export songs that were not saved",
    "overrides.csv": "the matches you chose yourself",
    "declined.csv": "the near matches you turned down",
    "lookups.jsonl": "what --add-missing found",
    "state.json": "songs you liked between runs",
    "verify_report.md": "the report above",
}


def finished(plan: Plan, removals: list[Step], workdir: pathlib.Path) -> bool:
    log = RunLog(workdir, persist=False)
    return ({s.spotify_id for s in plan.saves} <= log.done("save")
            and {s.spotify_id for s in removals} <= log.done("remove"))


def cleaned_up(workdir: pathlib.Path) -> bool:
    """Whether a finished rebuild's files were deleted here: of the plan, only plan.csv stays."""
    return (workdir / "plan.csv").exists() and not (workdir / "plan.json").exists()


def offer_cleanup(workdir: pathlib.Path) -> None:
    """Always asks: --yes doesn't cover this."""
    paths = [workdir / name for name in FILES if (workdir / name).exists()]
    print("\nThis rebuild is finished. Spotify's terms say to delete its data once you no longer need it.\n"
          "WARNING: this can't be undone. It deletes:\n"
          + "".join(f"  {p}: {FILES[p.name]}\n" for p in paths)
          + "Without them, you can't check what was really removed or see your likes as they were before, and apply "
          "and verify can't run again for this rebuild.\n"
          f"Look through Liked Songs first, and copy anything you still want from {workdir / 'unmatched.csv'}.\n"
          f"Nothing on Spotify changes. {workdir / 'plan.csv'} stays: it lists what was planned, and you need it to combine another export later.")
    if not sys.stdin.isatty():
        print("Kept everything: there is no one to ask here. Run verify in a terminal to delete them.")
        return
    if input('Type "yes" to delete these files, or press Enter to keep them: ').strip().lower() != "yes":
        print("Kept everything. Run verify again when you are ready to delete them.")
        return
    left = []
    for p in paths:
        try:
            p.unlink()
        except OSError as e:
            left.append(p)
            print(f"Couldn't delete {p} ({e.strerror or e}).")
            if p.name == "plan.json":
                print("Stopped; nothing was deleted. Run verify again to retry.")
                return
    print(f"Deleted {len(paths) - len(left)} files." + (" Close the rest and delete them yourself." if left else ""))
