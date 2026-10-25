# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
display_state.py -- Wanted on/off state for the GC9A01 screen, persistent
across processes (same approach as robot_state.py/robot_activity.py: a JSON
file, no shared memory). Written by the gamepad scripts (dedicated button,
useful for videos where the glowing eye should not be in frame), read by
display/skins.py::HalSkin on every frame to drive the screen backlight
(gc9a01.py::GC9A01.backlight()) -- a separate system process, independent
from servo control.

Default (file absent): on -- matches current behavior if no one has ever
turned the screen off.
"""
import json
import os
import time

STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".display_state.json")


def write_display_on(on: bool):
    with open(STATE_PATH, "w") as f:
        json.dump({"on": bool(on), "ts": time.time()}, f)


def read_display_on():
    # Same precaution as robot_state.py/robot_activity.py: write_display_on()
    # truncates before writing, a concurrent reader (60fps) can hit an empty
    # file while it is being written -- fall back to "on" instead of crashing.
    if not os.path.exists(STATE_PATH):
        return True
    try:
        with open(STATE_PATH) as f:
            return bool(json.load(f).get("on", True))
    except (json.JSONDecodeError, OSError):
        return True
