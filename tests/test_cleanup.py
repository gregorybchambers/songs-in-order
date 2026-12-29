# SPDX-License-Identifier: AGPL-3.0-or-later
"""verify offers to delete a finished rebuild's files: warned, asked, never silent."""
import csv
import json
import pathlib
import sys

import pytest

from songs_in_order.applier import EXIT_QUOTA
from songs_in_order.cli import main


def run(workdir, *args):
    return main([*args, "--demo", "--workdir", str(workdir)])


@pytest.fixture
def rebuilt(tmp_path):
    assert run(tmp_path, "plan", "--add-missing") == 0
    while run(tmp_path, "apply", "--yes") == EXIT_QUOTA:
        pass
    return tmp_path


@pytest.fixture
def answer(monkeypatch):
    """Sit at a terminal and give this answer; returns the prompts that were shown."""
    def _answer(text):
        prompts = []
        monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
        monkeypatch.setattr("builtins.input", lambda prompt="": prompts.append(prompt) or text)
        return prompts
    return _answer


def files(workdir):
    return {p.name for p in workdir.iterdir()}


def test_yes_deletes_the_rebuild_but_not_plan_csv_or_the_users_own_files(rebuilt, answer, capsys):
    mine = {"dates.csv", ".spotify_token.json", "my_export.json"}
    for name in mine | {"overrides.csv"}:
        (rebuilt / name).write_text("")
    (rebuilt / "overrides.csv").write_text("source_row,spotify_id\n")
    prompts = answer("yes")
    before = files(rebuilt)
    capsys.readouterr()
    assert run(rebuilt, "verify") == 0
    out = capsys.readouterr().out
    assert files(rebuilt) == mine | {"plan.csv", "demo_export.json", "fake_spotify.json"}
    assert len(prompts) == 1
    warning = out[out.index("WARNING"):]
    assert "can't be undone" in warning and "undo record" in warning
    assert all(str(rebuilt / name) in warning for name in before - files(rebuilt))      # each one named first


@pytest.mark.parametrize("text", ["", "no", "y"])
def test_any_other_answer_keeps_everything(rebuilt, answer, text):
    answer(text)
    before = files(rebuilt) | {"verify_report.md"}
    assert run(rebuilt, "verify") == 0
    assert files(rebuilt) == before


def test_yes_flag_does_not_delete_without_asking(rebuilt, answer):
    prompts = answer("no")
    assert run(rebuilt, "verify", "--yes") == 0
    assert len(prompts) == 1 and (rebuilt / "snapshot.json").exists()


def test_without_a_terminal_everything_is_kept_and_it_says_so(rebuilt, capsys):
    assert run(rebuilt, "verify", "--yes") == 0
    assert (rebuilt / "snapshot.json").exists()
    assert "Kept" in capsys.readouterr().out


def test_failed_verify_never_offers(rebuilt, answer):
    path = rebuilt / "fake_spotify.json"
    state = json.loads(path.read_text())
    state["liked"].pop(0)
    path.write_text(json.dumps(state))
    prompts = answer("yes")
    assert run(rebuilt, "verify") == 1
    assert prompts == [] and (rebuilt / "snapshot.json").exists()


@pytest.mark.parametrize("kind", ["save", "remove"])
def test_a_pass_with_work_left_never_offers(rebuilt, answer, kind):
    """verify can pass while the log still lacks an action, such as a removal that failed."""
    path = rebuilt / "run_log.csv"
    rows = list(csv.DictReader(open(path)))
    rows.remove(next(r for r in rows if r["kind"] == kind))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)
    prompts = answer("yes")
    assert run(rebuilt, "verify") == 0
    assert prompts == [] and (rebuilt / "snapshot.json").exists()


def test_dry_run_never_offers(rebuilt, answer, monkeypatch):
    from songs_in_order.fake import FakeSpotify
    monkeypatch.setattr(FakeSpotify, "writes", False)
    prompts = answer("yes")
    assert run(rebuilt, "verify") == 0
    assert prompts == [] and (rebuilt / "snapshot.json").exists()


@pytest.mark.parametrize("command", ["apply", "verify"])
def test_afterwards_nothing_can_run_twice_and_the_message_says_why(rebuilt, answer, command):
    answer("yes")
    run(rebuilt, "verify")
    with pytest.raises(SystemExit, match="finished"):
        run(rebuilt, command)


def test_a_file_that_cannot_be_deleted_is_named(rebuilt, answer, monkeypatch, capsys):
    """Windows refuses while a spreadsheet has the file open."""
    real = pathlib.Path.unlink

    def unlink(self, *a, **k):
        if self.name == "removals.csv":
            raise PermissionError("in use")
        real(self, *a, **k)
    monkeypatch.setattr(pathlib.Path, "unlink", unlink)
    answer("yes")
    assert run(rebuilt, "verify") == 0
    assert files(rebuilt) & {"removals.csv", "run_log.csv", "snapshot.json"} == {"removals.csv"}
    assert f"Couldn't delete {rebuilt / 'removals.csv'}" in capsys.readouterr().out
