# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""The name Rocky was given in the extended simulator.

Kept in brain/settings.conf, where the brain reads its local settings when it
starts. No such line: he is called Rocky.
"""
import os
import re
import unicodedata

DEFAULT_NAME = "Rocky"
# One word of 2 to 20 letters, a hyphen or an apostrophe inside. The brain checks the same
NAME = re.compile(r"[^\W\d_](?:[^\W\d_]|['-](?=[^\W\d_])){1,19}")
PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "brain", "settings.conf")


def _lines():
    try:
        with open(PATH, encoding="utf-8") as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []


def _is(key, line):
    return "=" in line and line.split("=", 1)[0].strip() == key


def _read(key):
    values = [line.split("=", 1)[1].strip().strip("\"'") for line in _lines() if _is(key, line)]
    return values[-1] if values else ""


def _write(key, value):
    """Keeps every other line of the file. value None: removes the line."""
    lines = [line for line in _lines() if not _is(key, line)]
    if value is not None:
        lines.append(f"{key}={value}")
    with open(PATH + ".tmp", "w", encoding="utf-8") as f:
        f.write("".join(line + "\n" for line in lines))
    os.replace(PATH + ".tmp", PATH)


def _tidy(name):
    name = unicodedata.normalize("NFC", name.strip().replace("\u2019", "'"))
    return name[:1].upper() + name[1:] if NAME.fullmatch(name) else None


def name():
    return _tidy(_read("ROCKY_NAME")) or DEFAULT_NAME


def set_name(value):
    """Empty: Rocky again."""
    if not isinstance(value, str):
        raise ValueError("a name is expected")
    new = _tidy(value or DEFAULT_NAME)
    if new is None:
        raise ValueError(f"not a name: {value!r}")
    _write("ROCKY_NAME", None if new == DEFAULT_NAME else new)
