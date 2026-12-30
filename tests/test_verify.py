# SPDX-License-Identifier: AGPL-3.0-or-later
"""What verify and apply report when something is missing or fails."""
import json

import pytest

from songs_in_order.applier import EXIT_QUOTA
from songs_in_order.cli import main
from songs_in_order.fake import FakeSpotify


@pytest.fixture
def run(tmp_path):
    return lambda *args: main([*args, "--demo", "--workdir", str(tmp_path)])


def test_one_unliked_song_is_missing_and_no_other_is_out_of_place(run, tmp_path, capsys):
    run("plan")
    while run("apply", "--yes") == EXIT_QUOTA:
        pass
    path = tmp_path / "fake_spotify.json"
    state = json.loads(path.read_text())
    gone = state["liked"].pop(3)
    path.write_text(json.dumps(state))
    capsys.readouterr()
    assert run("verify") == 1
    out = capsys.readouterr().out
    assert "## Order of the rebuilt songs: OK, 1 missing" in out
    assert f"- missing from Liked Songs: {gone['title']} - {gone['artist']}" in out and "position" not in out


def test_a_failed_removal_is_not_reported_as_removed(run, monkeypatch, capsys):
    run("plan")
    monkeypatch.setattr(FakeSpotify, "remove", lambda self, ids: 500)
    while run("apply", "--yes") == EXIT_QUOTA:
        pass
    out = capsys.readouterr().out
    assert "Removing 7 songs failed with status 500" in out and "Removed" not in out and "7 actions failed" in out
