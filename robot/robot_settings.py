# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Local settings of this robot: robot/settings.conf, never committed.

Copy settings.example.conf to settings.conf and fill it in. KEY=value lines,
like a shell file: the bash scripts source it, Python reads it here.
"""
import os

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.conf")


def load(path=PATH):
    """{KEY: value} from the file, {} without it."""
    values = {}
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("\"'")
    return values


def get(key, default=None):
    return load().get(key) or default
