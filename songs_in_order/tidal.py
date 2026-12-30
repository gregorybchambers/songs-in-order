# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Optional TIDAL date adapter: read your real like dates from TIDAL.

Soundiiz's TIDAL exports carry no like dates. This reads them from your TIDAL favorites
with the community `tidalapi` library (unofficial, not a TIDAL product; it may break when
TIDAL changes). Read-only. Install with: pip install "tidalapi>=0.8".
Writes <workdir>/dates.csv: source_row,added_utc. The planner uses it when present.
"""
from __future__ import annotations

import csv
import pathlib

from .loader import load_export
from .model import iso, parse_iso


def fetch_dates(export: str, workdir: pathlib.Path) -> None:
    try:
        import tidalapi
    except ImportError:
        raise SystemExit('This step needs tidalapi: pip install "tidalapi>=0.8"')
    source, _ = load_export(export)
    workdir.mkdir(parents=True, exist_ok=True)
    session_file = workdir / ".tidal_session.json"
    s = tidalapi.Session()
    if not s.login_session_file(session_file):    # the saved login, else prints a link.tidal.com URL and waits
        raise SystemExit("TIDAL login failed. Run dates again to retry.")
    session_file.chmod(0o600)                     # it holds the login
    dates, offset = {}, 0
    path = f"users/{s.user.id}/favorites/tracks"
    while True:
        page = s.request.request("GET", path, params={
            "limit": 100, "offset": offset, "order": "DATE", "orderDirection": "DESC"}).json()
        items = page.get("items", [])
        for it in items:
            dates[str(it["item"]["id"])] = it["created"]
        offset += len(items)
        if not items or offset >= page.get("totalNumberOfItems", 0):
            break
    found = 0
    with open(workdir / "dates.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["source_row", "added_utc"])
        for t in source:
            d = dates.get(t.track_id)
            if d:
                found += 1
                w.writerow([t.row, iso(parse_iso(d))])
    print(f"TIDAL favorites read: {len(dates)}; dated {found} of {len(source)} export rows "
          f"(the rest are no longer favorited and get a date between their neighbours).\n"
          f"Dates saved to {workdir / 'dates.csv'}. plan uses them from there.")


def apply_dates_file(source, workdir: pathlib.Path) -> int:
    path = workdir / "dates.csv"
    if not path.exists() or any(t.added for t in source):
        return 0
    with open(path, encoding="utf-8", newline="") as f:
        d = {int(r["source_row"]): parse_iso(r["added_utc"]) for r in csv.DictReader(f)}
    for t in source:
        t.added = d.get(t.row)
    return len(d)
