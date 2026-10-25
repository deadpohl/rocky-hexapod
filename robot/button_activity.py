# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""button_activity.py -- timestamp of the last gamepad button press, kept
across processes (same idea as robot_activity.py/eye_look.py: a JSON file,
no shared memory). Written by gamepad_bridge.py on ANY button press, read by
the HAL 9000 eye display (a separate process) to leave the "idle" state
immediately on any button press.

Deliberately just a timestamp (no detail on WHICH button): the only need is
"something just happened", not identifying the action.
"""
import json
import os
import time

BUTTON_ACTIVITY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".button_activity.json")


def write_button_activity():
    with open(BUTTON_ACTIVITY_PATH, "w") as f:
        json.dump({"ts": time.time()}, f)


def read_button_activity():
    # Same fallback for a missing/truncated file as
    # robot_activity.py::read_activity() (a concurrent 30fps reader in a
    # separate process).
    if not os.path.exists(BUTTON_ACTIVITY_PATH):
        return {"ts": None}
    try:
        with open(BUTTON_ACTIVITY_PATH) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"ts": None}
