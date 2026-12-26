# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Local settings of the brain: brain/settings.conf, never committed.

Copy settings.example.conf to settings.conf and fill it in (KEY=value lines).
Light on purpose: tools that must not load torch read the robot address here.
"""
import os
import re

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


DEFAULT_NAME = "Rocky"
# One word of 2 to 20 letters, a hyphen or an apostrophe allowed inside (same rule in the extended simulator)
_NAME_RE = re.compile(r"^[^\W\d_](?:[^\W\d_]|['-](?=[^\W\d_])){1,19}$")


def valid_name(name):
    """The name with a capital, or None if it cannot be one."""
    name = (name or "").strip().replace("’", "'")
    return name[0].upper() + name[1:] if _NAME_RE.match(name) else None


def robot_name():
    """ROCKY_NAME (written by the extended simulator, or by Rocky when you
    rename him out loud), else Rocky."""
    chosen = get("ROCKY_NAME")
    if chosen and not valid_name(chosen):
        print(f"[settings] ROCKY_NAME={chosen}: one word of 2 to 20 letters expected, ignored")
    return valid_name(chosen) or DEFAULT_NAME


def save(key, value, path=PATH):
    """Writes one KEY=value line, or removes it (value None). The other lines
    and the comments stay as they are."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        lines = []
    new = [] if value is None else [f"{key}={value}"]
    out, done = [], False
    for line in lines:
        if not line.lstrip().startswith("#") and "=" in line and line.split("=", 1)[0].strip() == key:
            out += [] if done else new
            done = True
        else:
            out.append(line)
    if not done:
        out += new
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("".join(line + "\n" for line in out))
    os.replace(tmp, path)


ROBOT_HOST = get("ROBOT_HOST", "raspberrypi.local")
ROBOT_WS = f"ws://{ROBOT_HOST}:8000/ws"
ROBOT_CAMERA = f"http://{ROBOT_HOST}:8080/stream"
VIDEOS_DIR = get("VIDEOS_DIR", os.path.join(os.path.expanduser("~"), "Videos", "Rocky"))
