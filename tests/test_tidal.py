# SPDX-License-Identifier: AGPL-3.0-or-later
"""The TIDAL login file, with tidalapi replaced."""
import os
import pathlib
import sys
import types

import pytest

from songs_in_order.tidal import fetch_dates

EXPORT = pathlib.Path(__file__).parent / "fixtures" / "export.csv"


class Session:
    user = types.SimpleNamespace(id=1)
    request = types.SimpleNamespace(request=lambda *a, **k: types.SimpleNamespace(json=lambda: {"items": []}))
    works = True

    def login_session_file(self, path):
        if self.works:
            path.write_text("{}")
        return self.works


@pytest.fixture(autouse=True)
def tidalapi(monkeypatch):
    monkeypatch.setitem(sys.modules, "tidalapi", types.SimpleNamespace(Session=Session))


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such permissions")
def test_only_you_can_read_the_login(tmp_path):
    fetch_dates(str(EXPORT), tmp_path)
    assert (tmp_path / ".tidal_session.json").stat().st_mode & 0o777 == 0o600


def test_a_failed_login_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(Session, "works", False)
    with pytest.raises(SystemExit, match="login failed"):
        fetch_dates(str(EXPORT), tmp_path)
