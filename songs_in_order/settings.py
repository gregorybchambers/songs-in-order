# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Settings from .env."""
from __future__ import annotations

import os
import pathlib

ENV = pathlib.Path(".env")


def setting(name: str) -> str:
    """A setting from .env in the current folder, else from the environment ("" when unset)."""
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            value = value.strip().strip('"')
            if sep and key.strip() == name and value:
                return value
    return os.environ.get(name, "")


def save_setting(name: str, value: str) -> None:
    before = ENV.read_text(encoding="utf-8") if ENV.exists() else ""
    if before and not before.endswith("\n"):
        before += "\n"
    ENV.write_text(f"{before}{name}={value}\n", encoding="utf-8")
