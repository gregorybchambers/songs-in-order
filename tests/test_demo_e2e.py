# SPDX-License-Identifier: AGPL-3.0-or-later
"""The demo is the end-to-end test: plan, stop at the fake daily limit, resume, verify."""
import csv
import json

from songs_in_order.applier import EXIT_QUOTA
from songs_in_order.cli import main


def run(tmp_path, *args):
    return main([*args, "--demo", "--workdir", str(tmp_path), "--yes"])


def test_demo_end_to_end(tmp_path, capsys):
    assert run(tmp_path, "check") == 0
    assert run(tmp_path, "plan") == 0
    assert run(tmp_path, "apply") == EXIT_QUOTA                  # stops cleanly at the fake limit
    assert run(tmp_path, "apply") == 0                           # resumes, then moves the late like
    out = capsys.readouterr().out
    assert "liked since the last run" in out and "Late Night Errand" in out
    assert run(tmp_path, "verify") == 0
    assert "Result: PASS" in (tmp_path / "verify_report.md").read_text()
    liked = json.loads((tmp_path / "fake_spotify.json").read_text())["liked"]
    assert liked[0]["title"] == "Late Night Errand"              # late like on top
    assert sum(r["kind"] == "save" for r in csv.DictReader(open(tmp_path / "run_log.csv"))) == 24


def test_deleting_a_removal_row_keeps_that_song(tmp_path):
    assert run(tmp_path, "plan") == 0
    path = tmp_path / "removals.csv"
    rows = list(csv.DictReader(open(path)))
    kept = rows.pop(0)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    while run(tmp_path, "apply") == EXIT_QUOTA:
        pass
    ids = {t["id"] for t in json.loads((tmp_path / "fake_spotify.json").read_text())["liked"]}
    assert kept["spotify_id"] in ids
    assert not ({r["spotify_id"] for r in rows} & ids)


def test_demo_with_own_export(tmp_path):
    from pathlib import Path
    src = Path(__file__).parent / "fixtures" / "export.csv"
    assert main(["plan", "--demo", "--source", str(src), "--workdir", str(tmp_path)]) == 0
    assert (tmp_path / "plan.csv").exists()


def test_limit_during_verify_is_a_clean_stop(tmp_path, capsys):
    assert run(tmp_path, "plan") == 0
    while run(tmp_path, "apply") == EXIT_QUOTA:
        pass
    state = json.loads((tmp_path / "fake_spotify.json").read_text())
    state["calls_today"] = state["daily_limit"]
    (tmp_path / "fake_spotify.json").write_text(json.dumps(state))
    assert run(tmp_path, "verify") == EXIT_QUOTA
    assert "Run it again now" in capsys.readouterr().out
    assert run(tmp_path, "verify") == 0
