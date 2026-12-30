# SPDX-License-Identifier: AGPL-3.0-or-later
"""plan --add-missing asks about near matches, and a yes puts the song in its place."""
import csv
import io
import json

import pytest

from songs_in_order import near
from songs_in_order.applier import EXIT_QUOTA
from songs_in_order.cli import main
from songs_in_order.demo import _like, builtin_export, fake_library
from songs_in_order.loader import load_export


class Terminal(io.StringIO):
    def isatty(self):
        return True


def rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class Demo:
    """The demo, where two songs exist on Spotify only as another version."""
    def __init__(self, folder, monkeypatch, capsys):
        self.w, self.monkeypatch, self.capsys, self.asked = folder / "w", monkeypatch, capsys, 0
        self.w.mkdir()
        self.export = self.w / "demo_export.json"
        self.export.write_text(json.dumps(builtin_export()))
        source, _ = load_export(str(self.export), None)
        lib = {**fake_library(source), "daily_limit": 500}
        # row 5 was missed by the transfer; row 9 became a Club Remix. Take their originals off Spotify
        for t in (source[5], source[9]):
            lib["catalog"] = {i: x for i, x in lib["catalog"].items() if (x["title"], x["artist"]) != (t.title, t.artist)}
        long = _like(source[5].title, source[5].artist, "Live Set", source[5].duration + 200, "ZZLONG", "")
        lib["catalog"][long["id"]] = long
        self.long, self.remix = long["id"], next(t["id"] for t in lib["liked"] if "Club Remix" in t["title"])
        self.state = self.w / "fake_spotify.json"
        self.state.write_text(json.dumps(lib))

    def plan(self, *answers, tty=True, options=()):
        """Run plan, give these answers in turn, and return what it printed."""
        left = list(answers)

        def reply(prompt):
            self.asked += 1
            a = left.pop(0)
            if isinstance(a, type):
                raise a
            return a
        self.asked = 0
        out = Terminal() if tty else io.StringIO()
        with self.monkeypatch.context() as m:
            m.setattr("builtins.input", reply)
            m.setattr("sys.stdin", Terminal() if tty else io.StringIO())
            m.setattr("sys.stdout", out)
            self.code = main(["plan", "--demo", "--add-missing", "--workdir", str(self.w), *options])
        assert not left
        return out.getvalue()

    def saves(self):
        return [r["spotify_id"] for r in rows(self.w / "plan.csv") if r["kind"] == "save"]

    def row_of(self, sid):
        return next(int(r["source_row"]) for r in rows(self.w / "plan.csv") if r["spotify_id"] == sid)


@pytest.fixture
def demo(tmp_path, monkeypatch, capsys):
    return Demo(tmp_path, monkeypatch, capsys)


def in_order(demo):
    """Every export row in the plan, oldest (highest row) first."""
    listed = [int(r["source_row"]) for r in rows(demo.w / "plan.csv") if r["kind"] == "save" and r["source_row"]]
    return listed == sorted(listed, reverse=True)


def test_a_yes_puts_the_song_in_its_place_all_the_way_through_apply(demo):
    said = demo.plan("y", "y")
    assert "Added to the plan: 2" in said and "Source songs without a match: 0" in said
    assert demo.row_of(demo.long) == 5 and demo.row_of(demo.remix) == 9 and in_order(demo)
    assert demo.remix not in [r["spotify_id"] for r in rows(demo.w / "removals.csv")]     # it was proposed before
    run = lambda command, *more: main([command, "--demo", "--workdir", str(demo.w), *more])
    while run("apply", "--yes") == EXIT_QUOTA:
        pass
    liked = [t["id"] for t in json.loads(demo.state.read_text())["liked"]]
    planned = [s for s in liked if s in set(demo.saves())]
    assert planned == demo.saves()[::-1]
    assert run("verify") == 0


def test_the_question_shows_both_versions_and_the_neighbors(demo):
    said = demo.plan("", "")
    titles = {int(r["position"]): r["title"] for r in json.loads(demo.export.read_text())}
    first, second = said.split("\n1 of 2\n")[1].split("\n2 of 2\n")
    assert titles[9] in first and "already in your Liked Songs" in first               # the oldest like comes first
    assert f"Goes after:        {titles[10]}" in first and "and before:        Brass Moon" in first      # a like of Spotify's own
    assert f"https://open.spotify.com/track/{demo.long}" in second
    assert "another length or mix" in second


def test_a_yes_survives_the_next_plan_and_nothing_is_asked_twice(demo):
    demo.plan("n", "y")
    saves = demo.saves()
    demo.plan()
    assert demo.asked == 0 and demo.saves() == saves and demo.long in saves and demo.remix not in saves
    (demo.w / near.DECLINED).unlink()
    demo.plan("")
    assert demo.asked == 1


def test_enter_decides_later(demo):
    before = demo.plan(tty=False)
    assert "Added to the plan" not in before and demo.asked == 0            # no one to ask
    unasked = demo.saves()
    demo.plan("", "")
    assert demo.saves() == unasked and not (demo.w / "overrides.csv").exists() and not (demo.w / near.DECLINED).exists()
    demo.plan("", "")
    assert demo.asked == 2


@pytest.mark.parametrize("stop", ["q", EOFError])
def test_stopping_keeps_the_answers_so_far(demo, stop):
    demo.plan("y", stop)
    assert demo.code == 0 and demo.remix in demo.saves() and demo.long not in demo.saves()


def test_ctrl_c_keeps_the_answers_so_far(demo):
    assert "Run plan again with the same options" in demo.plan("y", KeyboardInterrupt)
    assert demo.code == 130
    demo.plan("n")
    assert demo.remix in demo.saves()


def test_anything_else_is_asked_again(demo):
    assert "Please type y, n or q" in demo.plan("maybe", "Y", "NO")
    assert demo.remix in demo.saves() and demo.long not in demo.saves()


def test_an_overrides_file_made_by_hand_keeps_its_rows_and_columns(demo):
    path = demo.w / "overrides.csv"
    other = json.loads(demo.state.read_text())["late_likes_pending"][0]["id"]
    path.write_text(f"\ufeffspotify_id,source_row,keep_also\n{other},3,yes", encoding="utf-8")    # no newline at the end
    demo.plan("y", "")
    assert path.read_text(encoding="utf-8-sig").splitlines() == ["spotify_id,source_row,keep_also", f"{other},3,yes", f"{demo.remix},9,"]
    assert demo.row_of(demo.remix) == 9


@pytest.mark.parametrize("options, row", [([], 6), (["--latest-like"], 5)])
def test_one_suggestion_for_two_rows_is_asked_once_at_the_like_that_counts(demo, options, row):
    export = json.loads(demo.export.read_text())
    export[6].update({k: export[5][k] for k in ("title", "artist", "album", "isrc", "duration")})
    demo.export.write_text(json.dumps(export))
    said = demo.plan(*(["y", ""] if options else ["", "y"]), options=options)
    assert demo.asked == 2 and "Added to the plan: 1" in said
    assert demo.saves().count(demo.long) == 1 and demo.row_of(demo.long) == row
    demo.plan("", options=options)                                          # only the remix is still open


def test_a_song_that_has_a_place_or_an_older_date_is_not_offered(demo):
    demo.plan("", options=["--keep-before", "2026-11-22"])                  # the remix was liked before that
    assert demo.asked == 1
    state = json.loads(demo.state.read_text())
    assert demo.remix in [t["id"] for t in state["liked"]]


def test_undated_export_goes_by_the_order_of_the_file(demo):
    export = json.loads(demo.export.read_text())
    for r in export:
        r.pop("addedDate")
    demo.export.write_text(json.dumps(export))
    said = demo.plan("y", "y")
    assert "You liked it" not in said and f"Goes after:        {export[10]['title']}" in said
    assert demo.row_of(demo.long) == 5 and in_order(demo)
