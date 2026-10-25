# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
robot_activity.py -- current left/right direction of motion, kept across
processes (same idea as robot_state.py: a JSON file, no shared memory).
Written by the walk scripts (e.g. controller_walk.py, throttled to spare the
SD card), read by the HAL 9000 eye display (a separate system python3
process) to orient the gaze without depending on the servo protocol (see
display/skins.py::HalSkin, which reads this file plus robot_state.py every
frame).

lr: -1.0 (left) .. +1.0 (right). COMBINED left/right component (strafe +
rotation), never forward/backward: the eye must not move up/down on this
axis (follow left/right only).

omega: -1.0 .. +1.0, PURE ROTATION command (raw stick with dead zone, before
scaling to rad/s), distinct from lr. Used by display/behaviors.py::_st_walk
to give the right stick (rotation) priority over strafe (lr) when both are
pushed at the same time (replaces an earlier counter-rotating "turret"
effect that felt unnatural in practice, see behaviors.py).

ry: -1.0 (down) .. +1.0 (up), raw VERTICAL right stick with dead zone, added
to drive the gaze up/down while walking. Unused by the walk itself (the
"walk" mode in control_modes.py does not read it), so it is reusable as-is
without touching the robot's actual control, purely cosmetic for the eye.
"""
import json
import os
import time

ACTIVITY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".robot_activity.json")


def write_activity(moving: bool, lr: float, omega: float = 0.0, ry: float = 0.0):
    lr = max(-1.0, min(1.0, lr))
    omega = max(-1.0, min(1.0, omega))
    ry = max(-1.0, min(1.0, ry))
    with open(ACTIVITY_PATH, "w") as f:
        json.dump({"moving": moving, "lr": lr, "omega": omega, "ry": ry, "ts": time.time()}, f)


def read_activity():
    # write_activity() opens in "w" mode (truncates before writing) -- a
    # concurrent reader (the display, 60fps in a separate process) can hit
    # an empty/truncated file while it is being written. Same fallback as
    # "file missing" rather than letting the caller crash (a JSONDecodeError
    # here used to crash-loop hexapod-display.service).
    if not os.path.exists(ACTIVITY_PATH):
        return {"moving": False, "lr": 0.0, "omega": 0.0, "ry": 0.0, "ts": None}
    try:
        with open(ACTIVITY_PATH) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"moving": False, "lr": 0.0, "omega": 0.0, "ry": 0.0, "ts": None}
