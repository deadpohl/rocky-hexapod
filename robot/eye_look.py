# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
eye_look.py -- "Manual look active" signal (L2 held on the gamepad),
INDEPENDENT from the robot's actual movement. The right stick does not
drive the eye during L2 (it drives the body yaw instead, see
control_modes.py::set_look()), so this channel only carries an "active"
boolean, no gx/gy. The eye goes autonomous while active (look stays almost
straight with small erratic glances, see
display/behaviors.py::HalBehavior._manual_look).

Separate channel from robot_activity.py (which reflects the robot's ACTUAL
movement, read by display/behaviors.py for normal walk/idle/etc. behavior)
-- this one is an explicit override, taking priority over that behavior
while active. Written by gamepad_bridge.py, read by display/skins.py on
every frame.
"""
import json
import os
import time

EYE_LOOK_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".eye_look.json")


def write_eye_look(active: bool):
    with open(EYE_LOOK_PATH, "w") as f:
        json.dump({"active": bool(active), "ts": time.time()}, f)


def read_eye_look():
    # Same absent/truncated file fallback as robot_activity.py::read_activity()
    # (concurrent 30fps reader in a separate process).
    if not os.path.exists(EYE_LOOK_PATH):
        return {"active": False, "ts": None}
    try:
        with open(EYE_LOOK_PATH) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"active": False, "ts": None}
