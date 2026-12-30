# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Command line: check, plan, apply, verify (+ auth, dates). Run with --demo to try it offline."""
from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import pathlib
import sys

import requests

from . import __version__
from .applier import EXIT_QUOTA, RunLog, _resume_at, apply_plan
from .backend import QuotaExceeded
from .cleanup import cleaned_up, finished, offer_cleanup
from .combine import combine
from .model import iso, parse_iso
from .demo import demo_export, init_demo
from .loader import describe, load_export
from .lookup import Finder
from .musicbrainz import MusicBrainz
from .near import ask
from .planner import BY_HAND, NEW_LIKE, Plan, build_plan, reviewed_removals, reviewed_saves, summary, write_plan_files
from .progress import progress
from .tidal import apply_dates_file, fetch_dates
from .verify import verify

DEFAULT_WORKDIR = "songs-in-order-run"
DEMO_WORKDIR = "songs-in-order-demo"

# The options that do something only with some commands. The checks and --help are built from this, and a
# test compares it with the table in docs/fine-tune.md.
USED_BY = {
    "--source": ("check", "plan", "dates"),
    "--csv-tz": ("check", "plan"),
    "--latest-like": ("check", "plan"),
    "--since": ("plan",),
    "--keep-before": ("plan",),
    "--add-missing": ("plan",),
    "--musicbrainz": ("plan",),
    "--leave-late-likes": ("apply",),
    "--yes": ("apply",),
    "--dry-run": ("apply", "plan", "verify", "auth"),
}
CHANGES_THE_PLAN = [o for o, commands in USED_BY.items()        # --source is only named and ignored: it can't change less
                    if "plan" in commands and "apply" not in commands and o != "--source"]

EXAMPLES = f"""\
in order, for your own library (docs/your-library.md explains each step):
  songs-in-order check --source my_export.json
  songs-in-order auth
  songs-in-order plan --source my_export.json --add-missing
  songs-in-order apply --dry-run      see every change without making any
  songs-in-order apply                changes your Liked Songs; run it again to carry on
  songs-in-order verify

to practice with made-up songs: plan --demo, apply --demo (twice), verify --demo

These options shape the plan, so give them to plan, all in one command:
  {" ".join(CHANGES_THE_PLAN)}
If you use --workdir, give the same folder to every command.
"""

CARRY_ON = {"apply": "Nothing is lost: run apply again to carry on from the next song.",
            "plan": "Nothing on Spotify changed. Run plan again with the same options."}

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


def _day(value: str) -> str:
    """--since and --keep-before: a date, or a date and time. Compared as ISO text, so it has to be one."""
    try:
        if len(value) == 10:
            return dt.date.fromisoformat(value).isoformat()
        return iso(parse_iso(value))
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a date it can read. Use YYYY-MM-DD, such as 2026-11-20")


def _check_options(ap: argparse.ArgumentParser, args) -> None:
    """Say so when an option does nothing with this command. Stop when apply would do something else than asked."""
    if args.demo and args.command == "dates":
        ap.error("dates has no demo: it logs in to TIDAL for real. Leave out --demo to go ahead")
    unused = [o for o, commands in USED_BY.items()
              if getattr(args, o[2:].replace("-", "_")) and args.command not in commands]
    if args.command == "apply" and (late := [o for o in unused if o in CHANGES_THE_PLAN]):
        ap.error(f"{', '.join(late)} belongs with plan, not apply. Nothing changed. apply carries out the plan you "
                 "already made. If the rebuild hasn't started, run plan again with every option you want, review its "
                 "files, then run apply. If it has, run apply without this option")
    for o in unused:
        print(f"Note: {o} does nothing with {args.command}. It is for {' and '.join(USED_BY[o])}.")


def _refuse_to_replan(args, workdir: pathlib.Path) -> None:
    """A new plan would replace the one apply needs to finish, or the plan.csv that a finished rebuild leaves."""
    other = ("To practice again, delete that folder first." if args.demo else
             "For a new rebuild, add --workdir and a new folder name to every command, from auth on.")
    if RunLog(workdir, persist=False).started():
        raise SystemExit(f"A rebuild has already started in {workdir}/, so plan stopped and changed nothing. Songs already "
                         f"re-saved have new dates, and a new plan would mix them up.\n"
                         f"To finish that rebuild, run apply. To check it, run verify. {other}")
    if cleaned_up(workdir):
        raise SystemExit(f"{workdir / 'plan.csv'} is from a finished rebuild, and a new plan would replace it, so plan "
                         f"stopped. You need that file to combine another export later.\n{other}")


def _source(args, workdir: pathlib.Path):
    """The source rows, from one export or several combined, after printing what is in them."""
    exports = args.source or ([str(demo_export(workdir))] if args.demo else [])
    if not exports:
        raise SystemExit(f"Pass your export with --source, such as: songs-in-order {args.command} --source my_export.json\n"
                         f"To practice with made-up songs: songs-in-order {args.command} --demo")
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
        print(f"Using like dates from {workdir / 'dates.csv'} (date adapter).\n"
              "  They fit only the file you gave to dates. If you have exported again since, run dates again first.")
    if len(parts) > 1:
        source, same = combine(parts, latest=args.latest_like)
        print(f"Combined: {len(source)} songs from {len(parts)} exports"
              + (f" (oldest like {source[-1].added:%Y-%m-%d}, newest {source[0].added:%Y-%m-%d})" if source else "")
              + f"; {same} in more than one, kept once at the {'latest' if args.latest_like else 'first'} like")
    if args.demo:
        init_demo(workdir, source)
    return source


def _load_plan(workdir: pathlib.Path, own_folder: bool = False) -> Plan:
    p = workdir / "plan.json"
    if cleaned_up(workdir):
        raise SystemExit(f"The rebuild in {workdir}/ is finished and its files were deleted, so there is nothing to "
                         "apply or verify.")
    if not p.exists():
        raise SystemExit(f"No plan in {workdir}/. Run plan first."
                         + ("" if own_folder else " If you gave plan a --workdir, give it here too."))
    plan = Plan.from_json(p.read_text(encoding="utf-8"))
    plan.saves = reviewed_saves(plan, workdir)
    return plan


def cmd_check(args, workdir):
    source = _source(args, workdir)
    if args.demo:
        print("\nNext: songs-in-order plan --demo")
        return 0
    print("\nNext: connect Spotify with songs-in-order auth, if you haven't. Then run plan with the same options.\n"
          "  Add --add-missing if your likes aren't on Spotify yet, or a transfer missed some.")
    if not any(t.added for t in source):
        print("  There are no like dates, so older Spotify likes that are also in this file would get a new date.\n"
              "  To protect them, add --keep-before and the day your transfer began, or today if you never ran one.")
    return 0


def cmd_plan(args, workdir):
    _refuse_to_replan(args, workdir)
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

    def build():
        rows = [dataclasses.replace(t) for t in source]         # build_plan fills in missing dates
        plan, _ = build_plan(rows, liked, since=args.since or "", overrides=overrides,
                             keep_before=args.keep_before or "", find=find, latest=args.latest_like)
        return plan, rows

    plan, rows = build()
    if find and ask(plan, rows, liked, workdir):
        plan, _ = build()                           # with the new overrides; the lookups are kept
    write_plan_files(plan, workdir)
    print(summary(plan, workdir))
    print("\nNothing on Spotify changed. Before you run apply, look at:\n"
          + (f"  {workdir / 'additions.csv'}: delete the row of any song you don't want added\n" if args.add_missing else "")
          + f"  {workdir / 'removals.csv'}: delete the row of any song you want to keep\n"
          + (f"  {workdir / 'unmatched.csv'}: songs left out. To choose a match yourself, put its row in "
             f"{overrides} and run plan again\n" if plan.unmatched else "")
          + f"Every planned change is in {workdir / 'plan.csv'}. Running plan again replaces these files, except {overrides}.")
    return 0


def _agreed() -> bool:
    try:
        if input('Type "yes" to continue: ').strip().lower() == "yes":
            return True
        print("Stopped; nothing changed.")
    except EOFError:
        print("\nStopped; nothing changed. There is no one to ask here: run apply in a terminal, or add --yes to skip "
              "the question.")
    return False


def cmd_apply(args, workdir):
    plan = _load_plan(workdir, bool(args.workdir))
    removals = reviewed_removals(plan, workdir)
    backend = _backend(args, workdir)
    first = not (workdir / "run_log.csv").exists()
    if first and backend.writes:
        added = sum(s.reason in (NEW_LIKE, BY_HAND) for s in plan.saves)
        print(f"This will remove {len(removals)} extra copies and re-save {len(plan.saves) - added} songs"
              + (f", and add {added} new to your Liked Songs," if added else "") + f" on {backend.name}.\n"
              f"{'Saved' if added else 'Re-saved'} songs show today's date (Spotify does not let apps set like dates). "
              f"A snapshot is saved to {workdir / 'snapshot.json'} first.")
        if not args.yes and not _agreed():
            return 1
    return apply_plan(plan, removals, backend, workdir, leave_late_likes=args.leave_late_likes)


def cmd_verify(args, workdir):
    plan = _load_plan(workdir, bool(args.workdir))
    removals, backend = reviewed_removals(plan, workdir), _backend(args, workdir)
    ok, text = verify(plan, removals, backend, workdir)
    print(text)
    print(f"Report saved to {workdir / 'verify_report.md'}.")
    if not ok and not finished(plan, removals, workdir):
        print("The rebuild isn't finished, so differences are expected. Run apply until it says Done, then verify again.")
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


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="songs-in-order", description=__doc__, epilog=EXAMPLES,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["check", "plan", "apply", "verify", "auth", "dates"])
    ap.add_argument("--source", action="append", metavar="FILE",
                    help="your export file (Soundiiz JSON or CSV); repeat it to combine several into one like order")
    ap.add_argument("--workdir", help=f"where plan and logs go (default ./{DEFAULT_WORKDIR}, demo ./{DEMO_WORKDIR})")
    ap.add_argument("--demo", action="store_true", help="offline demo with fictional data and a fake Spotify (not for dates)")
    ap.add_argument("--dry-run", action="store_true", help="read your real account and change nothing. apply prints what it would change")
    ap.add_argument("--since", type=_day, metavar="YYYY-MM-DD",
                    help="the day your transfer ran (UTC). Only likes added from then on can be proposed for "
                         "removal. Needed only when plan finds no transfer, or the wrong date")
    ap.add_argument("--keep-before", type=_day, metavar="YYYY-MM-DD",
                    help="never re-save or remove likes added before this date. Use it when your export has "
                         "no like dates and you liked songs on Spotify before the transfer")
    ap.add_argument("--add-missing", action="store_true",
                    help="look up export songs you haven't liked on Spotify, and add them in order")
    ap.add_argument("--musicbrainz", action="store_true",
                    help="needs --add-missing. For songs that aren't found, ask musicbrainz.org for the artist's other "
                         "names. Sends the artist's name and link from your export, and a contact address it asks you for once")
    ap.add_argument("--latest-like", action="store_true",
                    help="place a song you liked more than once, or in several exports, at its latest like, not its first")
    ap.add_argument("--csv-tz", help="time zone of dates in a CSV export, e.g. Europe/Paris (default UTC)")
    ap.add_argument("--leave-late-likes", action="store_true", help="don't move songs liked between runs")
    ap.add_argument("--yes", action="store_true", help="skip the confirmation prompt. verify always asks before it deletes files")
    ap.add_argument("--version", action="version", version=__version__)
    for a in ap._actions:
        if commands := USED_BY.get(a.option_strings[-1] if a.option_strings else ""):
            a.help = f"with {', '.join(commands)}: {a.help}"
    return ap


def main(argv=None) -> int:
    ap = _parser()
    args = ap.parse_args(argv)
    if args.demo and args.dry_run:
        ap.error("choose --demo or --dry-run, not both")
    if args.musicbrainz and (args.demo or not args.add_missing):
        ap.error("--musicbrainz goes with plan --add-missing, and not with --demo, which stays offline")
    workdir = pathlib.Path(args.workdir or (DEMO_WORKDIR if args.demo else DEFAULT_WORKDIR))
    print(BANNER.format(v=__version__) + "\n")
    _check_options(ap, args)
    try:
        try:
            return {"check": cmd_check, "plan": cmd_plan, "apply": cmd_apply, "verify": cmd_verify,
                    "auth": cmd_auth, "dates": cmd_dates}[args.command](args, workdir)
        finally:
            progress.clear()                        # before any message about why it stopped
    except QuotaExceeded as e:
        when = "now (the demo fast-forwards the clock)" if args.demo else f"after {_resume_at(e.retry_after)}"
        print(f"Spotify's daily limit is reached before {args.command} could finish. Nothing changed.\n"
              f"Run it again {when}, with the same options.")
        return EXIT_QUOTA
    except KeyboardInterrupt:
        print(f"\nStopped. {CARRY_ON[args.command] if args.command in CARRY_ON else 'Run it again when you are ready.'}")
        return 130
    except requests.RequestException as e:
        print(f"\nStopped: {'TIDAL' if args.command == 'dates' else 'Spotify'} couldn't be reached, or refused the request ({e}).\n"
              f"Check your connection. {CARRY_ON[args.command] if args.command in CARRY_ON else 'Then run it again.'}")
        return 1
