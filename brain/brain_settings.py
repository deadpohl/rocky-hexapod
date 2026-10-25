# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Local settings of the brain: brain/settings.conf, never committed.

Copy settings.example.conf to settings.conf and fill it in (KEY=value lines).
Light on purpose: tools that must not load torch read the robot address here.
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


ROBOT_HOST = get("ROBOT_HOST", "raspberrypi.local")
ROBOT_WS = f"ws://{ROBOT_HOST}:8000/ws"
ROBOT_CAMERA = f"http://{ROBOT_HOST}:8080/stream"
VIDEOS_DIR = get("VIDEOS_DIR", os.path.join(os.path.expanduser("~"), "Videos", "Rocky"))
