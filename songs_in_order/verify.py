# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Read Liked Songs back and check the rebuild. Read-only. Writes verify_report.md."""
from __future__ import annotations

import datetime as dt
import json
import pathlib
from collections import Counter

from .applier import late_likes
from .backend import Backend
from .model import UTC
from .planner import Plan, Step


def verify(plan: Plan, removals: list[Step], backend: Backend, workdir: pathlib.Path) -> tuple[bool, str]:
    liked = backend.liked()
    ids = [t.id for t in liked]
    late = late_likes(workdir)
    late_ids = [t["id"] for t in reversed(late)]                         # oldest first
    want = [s.spotify_id for s in plan.saves if s.spotify_id not in late_ids] + late_ids
    want.reverse()                                                       # newest first, like Liked Songs
    names = {s.spotify_id: f"{s.title} - {s.artist}" for s in plan.saves}
    names.update({t["id"]: f"{t['title']} - {t['artist']}" for t in late})
    out = [f"# songs-in-order verification ({dt.datetime.now(UTC):%Y-%m-%d %H:%M} UTC)", "",
           f"- Liked Songs now: {len(liked)}", f"- Planned re-saves: {len(plan.saves)}; late likes: {len(late_ids)}", ""]

    now, rebuilt = set(ids), set(want)
    present, missing = [w for w in want if w in now], [w for w in want if w not in now]     # one gap moves no other song
    found = [i for i in ids if i in rebuilt]
    bad = [(k, w, g) for k, (w, g) in enumerate(zip(present, found), 1) if w != g]
    out.append("## Order of the rebuilt songs: " + (f"{len(bad)} out of place" if bad else "OK")
               + (f", {len(missing)} missing" if missing else ""))
    out += [f"- position {k}: expected {names.get(w, w)}, found {names.get(g, g)}" for k, w, g in bad[:25]]
    out += [f"- missing from Liked Songs: {names.get(m, m)}" for m in missing]
    others = [i for i in ids[:len(present)] if i not in rebuilt]
    if others:
        out.append(f"- note: {len(others)} other likes sit among the rebuilt songs")
    out.append("")

    snap_path = workdir / "snapshot.json"
    changed = []
    if snap_path.exists():
        before = {t["id"]: t["added_at"] for t in json.loads(snap_path.read_text())}
        touched = rebuilt | {s.spotify_id for s in removals}
        rest = [t for t in liked if t.id not in touched]
        changed = [t for t in rest if t.id in before and before[t.id] != t.added_at]
        out.append(f"## Untouched likes keep their dates: {len(rest) - len(changed)}/{len(rest)}")
        out += [f"- CHANGED {t.title} - {t.artist}: was {before[t.id]}, now {t.added_at}" for t in changed[:25]]
        out.append("")
    still = [s for s in removals if s.spotify_id in now]
    out.append(f"## Removed copies gone: {len(removals) - len(still)}/{len(removals)}")
    out += [f"- still liked: {s.title} - {s.artist} (liked again on purpose? then it stays)" for s in still[:25]]
    out.append("")
    dups = [i for i, c in Counter(ids).items() if c > 1]
    out.append(f"## Repeated songs: {len(dups) or 'none'}")
    ok = not bad and not missing and not changed and not dups
    out += ["", f"**Result: {'PASS' if ok else 'CHECK THE ITEMS ABOVE'}**"]
    text = "\n".join(out) + "\n"
    (workdir / "verify_report.md").write_text(text, encoding="utf-8")
    return ok, text
