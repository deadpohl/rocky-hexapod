# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
skin_state.py -- Wanted GC9A01 screen skin, persistent across processes
(same approach as display_state.py/robot_activity.py: a JSON file, no
shared memory). Written by the gamepad bridge (MODE, short press, see
gamepad_bridge.py), read by display/display_main.py on every frame to swap
the active skin LIVE without restarting the display process.

Default (file absent): "eye" (same default as display_main.py::main()).
"""
import json
import os
import time

STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".skin_state.json")

# "rocky": two white eyes with rounded corners, chosen on mockup;
# first in the list = default skin.
ORDER = ["rocky", "eye", "hal", "scanner", "custom"]


def write_skin_name(name: str):
    with open(STATE_PATH, "w") as f:
        json.dump({"name": name, "ts": time.time()}, f)


def read_skin_name():
    # Same precaution as display_state.py::read_display_on(): a concurrent
    # reader (60fps) can hit an empty file while it is being written --
    # fall back to ORDER[0] instead of crashing.
    if not os.path.exists(STATE_PATH):
        return ORDER[0]
    try:
        with open(STATE_PATH) as f:
            name = json.load(f).get("name", ORDER[0])
            return name if name in ORDER else ORDER[0]
    except (json.JSONDecodeError, OSError):
        return ORDER[0]


def next_skin_name(current):
    """Name of the next skin in ORDER (loops around) -- current absent or
    unknown to ORDER restarts at ORDER[0]."""
    try:
        i = ORDER.index(current)
    except ValueError:
        return ORDER[0]
    return ORDER[(i + 1) % len(ORDER)]
