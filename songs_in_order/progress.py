# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""What the tool is doing right now, on one line that is rewritten in place.

Counts and services only, no song names. Where output isn't a terminal, only what is marked log is printed,
each on its own line.
"""
from __future__ import annotations

import contextlib
import shutil
import sys


class Progress:
    def __init__(self):
        self.text = ""          # the task at hand; during() adds to it and puts it back
        self.shown = ""         # what is on the line now

    def show(self, text: str, log: bool = False) -> None:
        self.text = text
        self._write(text, log)

    def clear(self) -> None:
        self.show("")

    @contextlib.contextmanager
    def during(self, note: str, log: bool = False):
        """Add a note, such as a wait, until the block ends."""
        before = self.shown
        self._write(f"{self.text}: {note}" if self.text else note, log)
        try:
            yield
        finally:
            if sys.stdout.isatty():
                self._write(before, log=False)

    def _write(self, text: str, log: bool) -> None:
        if not text and not self.shown:
            return
        if sys.stdout.isatty():
            text = text[:shutil.get_terminal_size().columns - 1]        # a wrapped line can't be rewritten
            print("\r" + text.ljust(len(self.shown)) + ("" if text else "\r"), end="", flush=True)
            self.shown = text
        elif log and text:
            print(text, flush=True)


progress = Progress()
