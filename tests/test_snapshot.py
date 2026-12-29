# SPDX-License-Identifier: AGPL-3.0-or-later
"""verify offers to delete snapshot.json once it passes: warned, asked, never silent."""
import json
import sys

import pytest

from songs_in_order.applier import EXIT_QUOTA
from songs_in_order.cli import main


def run(workdir, *args):
    return main([*args, "--demo", "--workdir", str(workdir)])


@pytest.fixture
def rebuilt(tmp_path):
    assert run(tmp_path, "plan") == 0
    while run(tmp_path, "apply", "--yes") == EXIT_QUOTA:
        pass
    assert (tmp_path / "snapshot.json").exists()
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


def test_yes_deletes_only_the_snapshot_after_a_warning(rebuilt, answer, capsys):
    before = {p.name for p in rebuilt.iterdir()}
    prompts = answer("yes")
    assert run(rebuilt, "verify") == 0
    assert before - {p.name for p in rebuilt.iterdir()} == {"snapshot.json"}
    assert len(prompts) == 1
    out = capsys.readouterr().out
    assert "can't be undone" in out and "original like dates" in out


@pytest.mark.parametrize("text", ["", "no", "y"])
def test_any_other_answer_keeps_it(rebuilt, answer, text):
    answer(text)
    assert run(rebuilt, "verify") == 0
    assert (rebuilt / "snapshot.json").exists()


def test_yes_flag_does_not_delete_without_asking(rebuilt, answer):
    prompts = answer("no")
    assert run(rebuilt, "verify", "--yes") == 0
    assert len(prompts) == 1 and (rebuilt / "snapshot.json").exists()


def test_without_a_terminal_it_is_kept_and_says_so(rebuilt, capsys):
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


def test_dry_run_never_offers(rebuilt, answer, monkeypatch):
    from songs_in_order.fake import FakeSpotify
    monkeypatch.setattr(FakeSpotify, "writes", False)
    prompts = answer("yes")
    assert run(rebuilt, "verify") == 0
    assert prompts == [] and (rebuilt / "snapshot.json").exists()


def test_after_deleting_verify_says_dates_are_unchecked_and_apply_does_not_retake_it(rebuilt, answer):
    prompts = answer("yes")
    run(rebuilt, "verify")
    assert run(rebuilt, "verify") == 0                           # nothing left to offer
    assert len(prompts) == 1
    assert "Untouched likes keep their dates: not checked" in (rebuilt / "verify_report.md").read_text()
    assert run(rebuilt, "apply") == 0                            # nothing to do, so nothing to save first
    assert not (rebuilt / "snapshot.json").exists()
