# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Other names of an artist, from MusicBrainz (plan --add-missing --musicbrainz).

Sends the artist's link and name from the export, and nothing else: no titles, and nothing that came from
Spotify. A link that MusicBrainz knows identifies the artist. A name does only when exactly one artist has it.
"""
from __future__ import annotations

import re
import sys
import time

import requests

from . import __version__
from .matching import artist_key, search_terms
from .model import SourceTrack
from .progress import progress
from .settings import save_setting, setting

API = "https://musicbrainz.org/ws/2"
GAP = 1.1           # seconds between requests: MusicBrainz allows one per second
PATIENCE = 60       # seconds to keep trying: when busy, it turns most requests away and says to retry in a second
CHANNEL = re.compile(r"youtube\.com(/channel/[\w-]+)")


def _contact() -> str:
    """MUSICBRAINZ_CONTACT from .env, else asked for once and saved there."""
    contact = setting("MUSICBRAINZ_CONTACT")
    if contact:
        return contact
    if not sys.stdin.isatty():
        raise SystemExit("MusicBrainz asks for a way to reach whoever is calling. Set MUSICBRAINZ_CONTACT in .env to an "
                         "email address or a web page. It is sent to MusicBrainz with each lookup.")
    print("MusicBrainz asks for a way to reach whoever is calling: an email address, or a web page if you'd rather not "
          "give one.\nIt is sent to MusicBrainz with each lookup, and saved in .env so you're asked only once.")
    contact = input("Your email address or web page (press Enter to stop): ").strip()
    if not contact:
        raise SystemExit("Stopped; nothing was sent to MusicBrainz. Without --musicbrainz, plan doesn't need this.")
    if not re.fullmatch(r"[!-~]+\.[!-~]+", contact):
        raise SystemExit("That doesn't look like an email address or a web page. Run the command again to retry.")
    save_setting("MUSICBRAINZ_CONTACT", contact)
    return contact


class MusicBrainz:
    def __init__(self):
        self.headers = {"User-Agent": f"songs-in-order/{__version__} ( {_contact()} )"}
        self.known = {}         # (link, name) -> names
        self.last = 0.0

    def __call__(self, t: SourceTrack) -> list[str]:
        """What else the artist of this row is called, main name first. [] when MusicBrainz can't tell who it is."""
        name = search_terms("", t.artist)[1]
        key = t.artist_link, name
        if key not in self.known:
            with progress.during("asking MusicBrainz about the artist"):
                artist = self._by_link(t.artist_link) or self._by_name(name)
            self.known[key] = _names(artist) if artist else []
        return self.known[key]

    def _by_link(self, link: str) -> dict | None:
        if not link:
            return None
        channel = CHANNEL.search(link)              # listed under either address
        links = [f"https://{host}.youtube.com{channel[1]}" for host in ("www", "music")] if channel else [link]
        for x in links:
            found = self._get("url", resource=x, inc="artist-rels").get("relations", [])
            ids = {r["artist"]["id"] for r in found if "artist" in r}
            if len(ids) == 1:
                return self._get(f"artist/{ids.pop()}", inc="aliases")
        return None

    def _by_name(self, name: str) -> dict | None:
        if not name:
            return None
        quoted = '"%s"' % re.sub(r'(["\\])', r"\\\1", name)
        found = self._get("artist", query=f"artist:{quoted} OR alias:{quoted}").get("artists", [])
        same = [a for a in found if _same_name(name, a)]
        return same[0] if len(same) == 1 else None

    def _get(self, path: str, **params) -> dict:
        give_up = time.monotonic() + PATIENCE
        while True:
            time.sleep(max(0.0, self.last + GAP - time.monotonic()))
            try:
                r = requests.get(f"{API}/{path}", params={**params, "fmt": "json"}, headers=self.headers, timeout=15)
            except requests.RequestException:
                r = None
            self.last = time.monotonic()
            if r is not None and r.status_code == 404:
                return {}
            if r is not None and r.status_code != 429 and r.status_code < 500:    # those: too fast, busy or down
                if not r.ok:
                    raise SystemExit(f"MusicBrainz refused the request (status {r.status_code}). Check MUSICBRAINZ_CONTACT in "
                                     ".env, or run the same command without --musicbrainz. What was found so far is saved.")
                return r.json()
            left = give_up - time.monotonic()
            if left <= 0:
                raise SystemExit("MusicBrainz is too busy or can't be reached. What was found so far is saved: run the same "
                                 "command again later, or without --musicbrainz.")
            with progress.during(f"MusicBrainz is busy, trying again for up to {left:.0f} seconds"):
                time.sleep(1)


def _names(artist: dict) -> list[str]:
    return list(dict.fromkeys([artist["name"], *(a["name"] for a in artist.get("aliases", []))]))


def _same_name(name: str, artist: dict) -> bool:
    key = artist_key(name)
    return any(artist_key(n) == key if key else n == name for n in _names(artist))    # no key: another script
