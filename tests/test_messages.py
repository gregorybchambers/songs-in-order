# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the screen says when an option is misplaced or a file or folder isn't what a command expects."""
import csv
import json
import pathlib
import re

import pytest
import requests

from songs_in_order import cli
from songs_in_order.applier import EXIT_QUOTA
from songs_in_order.cli import USED_BY, main

FIXTURES = pathlib.Path(__file__).parent / "fixtures"


@pytest.fixture
def run(tmp_path):
    return lambda *args: main([*args, "--demo", "--workdir", str(tmp_path / "w")])


@pytest.fixture
def stopped(run, capsys):
    """Run a command that has to stop, and return everything it said."""
    def go(*args):
        with pytest.raises(SystemExit) as e:
            run(*args)
        out = capsys.readouterr()
        return f"{out.out}{out.err}{e.value}"
    return go


@pytest.mark.parametrize("option", ["--since", "--keep-before"])
@pytest.mark.parametrize("value", ["11/20/2026", "2026-13-40", "last-year", ""])
def test_a_date_it_cannot_read_stops_plan(stopped, tmp_path, option, value):
    """--since is compared as text: 11/20/2026 sorted before every like, so any copy could be proposed."""
    assert "Use YYYY-MM-DD" in stopped("plan", option, value)
    assert not (tmp_path / "w").exists()


@pytest.mark.parametrize("option", [["--since", "2026-11-20"], ["--keep-before", "2026-11-20"], ["--add-missing"],
                                    ["--latest-like"], ["--csv-tz", "UTC"]])
def test_apply_stops_on_an_option_that_only_plan_uses(run, stopped, tmp_path, option):
    run("plan")
    before = (tmp_path / "w" / "fake_spotify.json").read_text()
    said = stopped("apply", "--yes", *option)
    assert option[0] in said and "belongs with plan" in said
    assert (tmp_path / "w" / "fake_spotify.json").read_text() == before


def test_other_misplaced_options_are_named_and_ignored(run, capsys):
    assert run("check", "--since", "2026-11-20", "--leave-late-likes") == 0
    out = capsys.readouterr().out
    assert "--since does nothing with check. It is for plan." in out and "--leave-late-likes does nothing" in out
    run("plan", "--since", "2026-11-20")
    assert "does nothing" not in capsys.readouterr().out


def test_the_docs_table_lists_every_option_with_its_commands():
    text = (pathlib.Path(__file__).parents[1] / "docs" / "fine-tune.md").read_text(encoding="utf-8")
    table = dict(re.findall(r"^\| `(--[\w-]+)[^|]*\| ([^|]+) \|", text.split("## Every option")[1], re.M))
    options = {a.option_strings[-1] for a in cli._parser()._actions if a.option_strings} - {"--help", "--version"}
    assert set(table) == options and set(USED_BY) <= options
    assert {o: set(re.findall(r"`(\w+)`", table[o])) for o in USED_BY} == {o: set(c) for o, c in USED_BY.items()}


def test_apply_stops_on_every_option_that_shapes_the_plan():
    assert set(cli.CHANGES_THE_PLAN) == {"--csv-tz", "--latest-like", "--since", "--keep-before", "--add-missing", "--musicbrainz"}


def test_dates_has_no_demo(stopped):
    assert "logs in to TIDAL for real" in stopped("dates", "--source", "x.json")


def test_plan_stops_once_a_rebuild_has_started(run, stopped, tmp_path):
    run("plan")
    plan = (tmp_path / "w" / "plan.json").read_text()
    assert run("apply", "--yes") == EXIT_QUOTA
    assert "already started" in stopped("plan", "--add-missing")
    assert (tmp_path / "w" / "plan.json").read_text() == plan
    assert run("apply") == 0 and run("verify") == 0


def test_plan_keeps_the_plan_csv_of_a_finished_rebuild(run, stopped, tmp_path):
    run("plan")
    (tmp_path / "w" / "plan.json").unlink()
    assert "finished rebuild" in stopped("plan")


def test_apply_without_anyone_to_ask_changes_nothing(run, capsys, monkeypatch, tmp_path):
    run("plan")

    def nobody(prompt):
        raise EOFError
    monkeypatch.setattr("builtins.input", nobody)
    assert run("apply") == 1
    assert "--yes" in capsys.readouterr().out and not (tmp_path / "w" / "run_log.csv").exists()


def test_verify_before_apply_says_the_rebuild_is_not_finished(run, capsys):
    run("plan")
    assert run("verify") == 1
    assert "Run apply until it says Done" in capsys.readouterr().out


@pytest.mark.parametrize("error, code, said", [(KeyboardInterrupt(), 130, "carry on from the next song"),
                                               (requests.ConnectionError("no route"), 1, "no route")])
def test_an_interrupted_apply_says_how_to_carry_on(run, capsys, monkeypatch, error, code, said):
    run("plan")

    def fail(*a, **kw):
        raise error
    monkeypatch.setattr(cli, "apply_plan", fail)
    assert run("apply", "--yes") == code
    out = capsys.readouterr().out
    assert said in out and "run apply again" in out


def _undated(tmp_path, rows):
    for r in rows:
        r.pop("addedDate")
    path = tmp_path / "undated.json"
    path.write_text(json.dumps(rows))
    return str(path)


def test_undated_export_warns_about_older_likes_until_keep_before(run, capsys, tmp_path):
    from songs_in_order.demo import builtin_export
    run("check")
    export = _undated(tmp_path, builtin_export())
    capsys.readouterr()
    run("check", "--source", export)
    run("plan", "--source", export)
    out = capsys.readouterr().out
    assert "WARNING: 1 songs you liked before 2026-11-20 would lose their like date" in out
    assert "--keep-before 2026-11-20" in out
    run("plan", "--source", export, "--keep-before", "2026-11-20")
    assert "WARNING" not in capsys.readouterr().out


def test_check_on_a_real_export_names_the_next_step(capsys, tmp_path):
    main(["check", "--source", str(FIXTURES / "export.csv"), "--workdir", str(tmp_path)])
    out = capsys.readouterr().out
    assert "songs-in-order auth" in out and "--add-missing" in out and "--keep-before" in out


def test_csv_dates_without_a_time_zone_are_pointed_out(capsys, tmp_path):
    args = ["check", "--source", str(FIXTURES / "export_dated.csv"), "--workdir", str(tmp_path)]
    main(args)
    assert "read as UTC" in capsys.readouterr().out
    main([*args, "--csv-tz", "UTC"])
    assert "read as UTC" not in capsys.readouterr().out


@pytest.mark.parametrize("text, said", [("[]", "there are no songs"), ('[{"title": ', "isn't complete JSON")])
def test_an_export_it_cannot_use(stopped, tmp_path, text, said):
    path = tmp_path / "x.json"
    path.write_text(text)
    assert said in stopped("check", "--source", str(path))


@pytest.mark.parametrize("name", ["removals.csv", "additions.csv"])
def test_a_review_file_saved_with_semicolons_stops_apply(run, stopped, tmp_path, name):
    run("plan", "--add-missing")
    path = tmp_path / "w" / name
    path.write_text(path.read_text().replace(",", ";"))
    said = stopped("apply", "--yes")
    assert name in said and "semicolons" in said
    assert not (tmp_path / "w" / "run_log.csv").exists()


@pytest.mark.parametrize("line, said", [("999,abc", "no source_row"), ("x,abc", "no source_row"),
                                        ("5,https://open.spotify.com/track/abc?si=1", "after /track/")])
def test_overrides_that_cannot_be_used(run, stopped, tmp_path, line, said):
    run("plan")
    (tmp_path / "w" / "overrides.csv").write_text(f"source_row,spotify_id\n{line}\n")
    assert said in stopped("plan")


def test_dry_run_never_says_it_changed_anything(run, capsys, tmp_path):
    from songs_in_order.applier import apply_plan
    from songs_in_order.fake import FakeSpotify
    from songs_in_order.planner import reviewed_removals
    run("plan")
    capsys.readouterr()
    w = tmp_path / "w"
    plan, backend = cli._load_plan(w), FakeSpotify(w)
    backend.writes = False
    backend.s["daily_limit"] = 1000
    assert apply_plan(plan, reviewed_removals(plan, w), backend, w) == 0
    out = capsys.readouterr().out
    assert "Would remove 7" in out and "would save 24/24" in out and "apply without --dry-run" in out
    assert "Done" not in out and "Removed" not in out
