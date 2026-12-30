# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Gregory B. Chambers
"""Settings from .env."""
from __future__ import annotations

import os
import pathlib


def setting(name: str) -> str:
    """A setting from .env in the current folder, else from the environment ("" when unset)."""
    env = pathlib.Path(".env")
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            value = value.strip().strip('"')
            if sep and key.strip() == name and value:
                return value
    return os.environ.get(name, "")
