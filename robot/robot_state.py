# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
robot_state.py -- tracks whether the robot is currently standing, kept
across separate Python scripts (each script starts a fresh process, so
there is no shared memory without a file).

Warning: BEST EFFORT, no real sensor (no IMU, no position feedback). It is
just the last value written by stand_up()/sit_down(). If the robot is moved
by hand, power cycled, or a script is interrupted mid-way, this state can be
wrong. It is a basic guard against the most common mistake (starting a walk
on a robot still relaxed on the ground), not a physical guarantee.
"""
import json
import os
import time

STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".robot_state.json")


def write_state(standing: bool):
    with open(STATE_PATH, "w") as f:
        json.dump({"standing": standing, "ts": time.time()}, f)


def read_state():
    # write_state() opens in "w" mode (truncates before writing) -- a
    # concurrent reader (e.g. the display, which reads is_standing() at
    # 60fps in a separate process) can hit an empty/truncated file while it
    # is being written. Same fallback as "file missing" rather than letting
    # the caller crash.
    if not os.path.exists(STATE_PATH):
        return {"standing": False, "ts": None}
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"standing": False, "ts": None}


def is_standing():
    return read_state().get("standing", False)


def require_standing():
    """Raises a clear error if the recorded state is not STANDING. Call this
    at the start of any script that assumes the robot is already standing
    (e.g. walk scripts that do not call stand_up() themselves)."""
    st = read_state()
    if not st.get("standing", False):
        raise RuntimeError(
            f"Robot not marked STANDING (last known state: {st}). "
            "Run boot_sequence()/stand_up() first. If you are sure it is "
            "really standing (e.g. state lost after a power cut), force it "
            "with: python3 -c \"from robot_state import write_state; write_state(True)\""
        )
