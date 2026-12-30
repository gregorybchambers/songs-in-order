# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Command line: check, plan, apply, verify (+ auth, dates). Run with --demo to try it offline."""
from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import sys

from . import __version__
from .applier import EXIT_QUOTA, _resume_at, apply_plan
from .backend import QuotaExceeded
from .cleanup import finished, offer_cleanup
from .combine import combine
from .demo import demo_export, init_demo
from .loader import describe, load_export
from .lookup import Finder
from .musicbrainz import MusicBrainz
from .planner import BY_HAND, NEW_LIKE, Plan, build_plan, reviewed_removals, reviewed_saves, summary, write_plan_files
from .tidal import apply_dates_file, fetch_dates
from .verify import verify

DEFAULT_WORKDIR = "songs-in-order-run"
DEMO_WORKDIR = "songs-in-order-demo"

BANNER = ("songs-in-order {v}: unofficial, not affiliated with Spotify, Soundiiz or any other music service. "
          "Provided as is, without warranty (AGPL-3.0-or-later).")


def _backend(args, workdir: pathlib.Path):
    if args.demo:
        from .fake import FakeSpotify
        return FakeSpotify(workdir)
    from .spotify import SpotifyBackend
    return SpotifyBackend(workdir, dry_run=args.dry_run)


def _tz(name: str | None):
    if not name:
        return None
    if name.upper() == "UTC":
        return dt.timezone.utc
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        raise SystemExit(f"Unknown time zone: {name} (use a name like Europe/Paris)")


def _source(args, workdir: pathlib.Path):
    """The source rows, from one export or several combined, after printing what is in them."""
    exports = args.source or ([str(demo_export(workdir))] if args.demo else [])
    if not exports:
        raise SystemExit("Pass your export with --source FILE (JSON or CSV), or try --demo.")
    if (workdir / "plan.csv").resolve() in {pathlib.Path(p).resolve() for p in exports}:
        raise SystemExit(f"{workdir}/plan.csv belongs to the rebuild in that folder. "
                         "To build on it, plan the new one in another folder with --workdir.")
    parts = []
    for path in exports:
        source, info = load_export(path, _tz(args.csv_tz))
        print(describe(info))
        parts.append((path, source))
    undated = [source for _, source in parts if not any(t.added for t in source)]
    if len(undated) == 1 and apply_dates_file(undated[0], workdir):
        print(f"Using like dates from {workdir / 'dates.csv'} (date adapter).")
    if len(parts) > 1:
        source, same = combine(parts, latest=args.latest_like)
        print(f"Combined: {len(source)} songs from {len(parts)} exports"
              + (f" (oldest like {source[-1].added:%Y-%m-%d}, newest {source[0].added:%Y-%m-%d})" if source else "")
              + f"; {same} in more than one, kept once at the {'latest' if args.latest_like else 'first'} like")
    if args.demo:
        init_demo(workdir, source)
    return source


def _load_plan(workdir: pathlib.Path) -> Plan:
    p = workdir / "plan.json"
    if not p.exists() and (workdir / "plan.csv").exists():
        raise SystemExit(f"The rebuild in {workdir}/ is finished and its files were deleted, so there is nothing to "
                         "apply or verify.")
    if not p.exists():
        raise SystemExit(f"No plan in {workdir}/. Run plan first.")
    plan = Plan.from_json(p.read_text(encoding="utf-8"))
    plan.saves = reviewed_saves(plan, workdir)
    return plan


def cmd_check(args, workdir):
    _source(args, workdir)
    return 0


def cmd_plan(args, workdir):
    source = _source(args, workdir)
    print()
    backend = _backend(args, workdir)
    liked = backend.liked()
    print(f"Liked Songs on {backend.name}: {len(liked)}\n")
    overrides = workdir / "overrides.csv"
    find = None
    if args.add_missing:
        print("Looking up songs that aren't in Liked Songs yet. If this stops, run the same command to carry on.")
        other_names = MusicBrainz() if args.musicbrainz else None
        if other_names:
            print("For songs that aren't found, the artist's name and link in your export are sent to MusicBrainz.")
        find = Finder(backend, workdir, other_names)
    plan, _ = build_plan(source, liked, since=args.since or "", overrides=overrides,
                         keep_before=args.keep_before or "", find=find, latest=args.latest_like)
    write_plan_files(plan, workdir)
    print(summary(plan, workdir))
    print("\nNothing on Spotify changed. Before you run apply, look at:\n"
          + (f"  {workdir / 'additions.csv'}: delete the row of any song you don't want added\n" if args.add_missing else "")
          + f"  {workdir / 'removals.csv'}: delete the row of any song you want to keep\n"
          + (f"  {workdir / 'unmatched.csv'}: songs left out. To choose a match yourself, put its row in "
             f"{overrides} and run plan again\n" if plan.unmatched else "")
          + f"Every planned change is in {workdir / 'plan.csv'}. Running plan again replaces these files, except {overrides}.")
    return 0


def cmd_apply(args, workdir):
    plan = _load_plan(workdir)
    removals = reviewed_removals(plan, workdir)
    backend = _backend(args, workdir)
    first = not (workdir / "run_log.csv").exists()
    if first and backend.writes:
        added = sum(s.reason in (NEW_LIKE, BY_HAND) for s in plan.saves)
        print(f"This will remove {len(removals)} extra copies and re-save {len(plan.saves) - added} songs"
              + (f", and add {added} new to your Liked Songs," if added else "") + f" on {backend.name}.\n"
              f"{'Saved' if added else 'Re-saved'} songs show today's date (Spotify does not let apps set like dates). "
              f"A snapshot is saved to {workdir / 'snapshot.json'} first.")
        if not args.yes and input('Type "yes" to continue: ').strip().lower() != "yes":
            print("Stopped; nothing changed.")
            return 1
    return apply_plan(plan, removals, backend, workdir, leave_late_likes=args.leave_late_likes)


def cmd_verify(args, workdir):
    plan = _load_plan(workdir)
    removals, backend = reviewed_removals(plan, workdir), _backend(args, workdir)
    ok, text = verify(plan, removals, backend, workdir)
    print(text)
    print(f"Report saved to {workdir / 'verify_report.md'}.")
    if ok and backend.writes and finished(plan, removals, workdir):
        offer_cleanup(workdir)
    return 0 if ok else 1


def cmd_auth(args, workdir):
    if args.demo:
        print("The demo needs no login.")
        return 0
    from .spotify import SCOPES_READ, SCOPES_WRITE, Auth
    Auth(workdir, SCOPES_READ if args.dry_run else SCOPES_WRITE).token()
    print("Spotify login saved.")
    return 0


def cmd_dates(args, workdir):
    if len(args.source or []) != 1:
        raise SystemExit("Pass the TIDAL export, and only that one, with --source FILE.")
    fetch_dates(args.source[0], workdir)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="songs-in-order", description=__doc__)
    ap.add_argument("command", choices=["check", "plan", "apply", "verify", "auth", "dates"])
    ap.add_argument("--source", action="append", metavar="FILE",
                    help="your export file (Soundiiz JSON or CSV); repeat it to combine several into one like order")
    ap.add_argument("--workdir", help=f"where plan and logs go (default ./{DEFAULT_WORKDIR}, demo ./{DEMO_WORKDIR})")
    ap.add_argument("--demo", action="store_true", help="offline demo with fictional data and a fake Spotify")
    ap.add_argument("--dry-run", action="store_true", help="real account, read-only: print what would change")
    ap.add_argument("--since", help="propose removals only for likes added on/after this date (YYYY-MM-DD)")
    ap.add_argument("--keep-before", help="never re-save or remove likes added before this date (YYYY-MM-DD)")
    ap.add_argument("--add-missing", action="store_true",
                    help="with plan: look up export songs you haven't liked on Spotify, and add them in order")
    ap.add_argument("--musicbrainz", action="store_true",
                    help="with plan --add-missing: for songs that aren't found, ask musicbrainz.org for the artist's other "
                         "names. Sends the artist's name and link from your export, and a contact address it asks you for once")
    ap.add_argument("--latest-like", action="store_true",
                    help="place a song you liked more than once, or in several exports, at its latest like, not its first")
    ap.add_argument("--csv-tz", help="time zone of dates in a CSV export, e.g. Europe/Paris (default UTC)")
    ap.add_argument("--leave-late-likes", action="store_true", help="don't move songs liked between runs")
    ap.add_argument("--yes", action="store_true", help="with apply: skip the confirmation prompt")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)
    if args.demo and args.dry_run:
        ap.error("choose --demo or --dry-run, not both")
    if args.musicbrainz and (args.demo or not args.add_missing):
        ap.error("--musicbrainz goes with plan --add-missing, and not with --demo, which stays offline")
    workdir = pathlib.Path(args.workdir or (DEMO_WORKDIR if args.demo else DEFAULT_WORKDIR))
    print(BANNER.format(v=__version__) + "\n")
    try:
        return {"check": cmd_check, "plan": cmd_plan, "apply": cmd_apply, "verify": cmd_verify,
                "auth": cmd_auth, "dates": cmd_dates}[args.command](args, workdir)
    except QuotaExceeded as e:
        when = "now (the demo fast-forwards the clock)" if args.demo else f"after {_resume_at(e.retry_after)}"
        print(f"Spotify's daily limit is reached before {args.command} could finish. Nothing changed.\n"
              f"Run it again {when}.")
        return EXIT_QUOTA
