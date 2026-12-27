# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
tuning.py -- gives the robot program another standing pose and other gait limits.

robot/ keeps them as constants (config.py). Here they are replaced in memory, for
the simulated robot only: no file of robot/ changes, and without a configuration
everything is exactly the original.

A configuration (see configurations.py): where the six feet stand, the height of
the hips, the gait he starts with, and the longest step, the lift and the turn of
each gait.
"""
import contextlib
import copy
import threading

import config
import gait as gait_module
import ik
import main
import startup
from control_modes import gait_rot_max_cap, gait_step_height_cap, gait_step_max_cap
from robot_state import write_state

LABELS = [m[4] for m in config.LEG_MOUNTS]
_CAPS = {"step": config.GAIT_STEP_MAX_MM, "lift": config.GAIT_STEP_HEIGHT_MM, "turn": config.GAIT_ROT_MAX_DEG}
_ORIGINAL_CAPS = copy.deepcopy(_CAPS)
_rest_foot, _rest_pose = ik.get_rest_foot_position, startup.rest_pose
_active = None                    # {"feet", "height", ...} of the robot, None = original
_preview = threading.local()      # feet of a preview of the studio, for its thread only

DEFAULT = {
    "feet": [[round(p[0], 2), round(p[2], 2)] for p in (_rest_foot(i) for i in range(6))],
    "height": float(config.BODY_HEIGHT_DEFAULT),
    "gait": config.DEFAULT_GAIT,
    "gaits": {g: {"step": gait_step_max_cap(g), "lift": gait_step_height_cap(g), "turn": gait_rot_max_cap(g)}
              for g in config.GAIT_FREQUENCIES},
}
# The IK measures its angles from the original pose: computed before anything changes
for _i in range(6):
    ik._neutral_offsets(_i)


def rest_foot(leg, body_height=None, reach=None):
    """ik.get_rest_foot_position, around the feet of the configuration."""
    x, y, z = _rest_foot(leg, body_height, reach)
    feet = getattr(_preview, "feet", None) or (_active and _active["feet"])
    if feet:
        x0, _, z0 = _rest_foot(leg)
        x, z = x + feet[leg][0] - x0, z + feet[leg][1] - z0
    return x, y, z


def rest_pose(legs=None):
    """startup.rest_pose, for the configuration."""
    if _active is None:
        return _rest_pose(legs)
    out = {}
    for label in (legs if legs is not None else LABELS):
        i = config.LEG_INDEX[label]
        r = ik.solve_leg(i, (_active["feet"][i][0], 0.0, _active["feet"][i][1]), _active["height"])
        out[label] = (r["coxa_deg"], r["femur_deg"], r["tibia_deg"])
    return out


gait_module.get_rest_foot_position = main.get_rest_foot_position = rest_foot
startup.rest_pose = main.rest_pose = rest_pose


@contextlib.contextmanager
def preview(feet):
    """In this thread, gait.py walks around these feet."""
    _preview.feet = feet
    try:
        yield
    finally:
        _preview.feet = None


class _Stopped(Exception):
    pass


class _Driver:
    """The driver of the robot, until an emergency stop."""

    def __init__(self, robot):
        self._robot = robot

    def __getattr__(self, name):
        if not self._robot.modes.armed:
            raise _Stopped
        return getattr(self._robot.driver, name)


def _set(robot, configuration):
    global _active
    _active = configuration
    for key, caps in _CAPS.items():
        caps.clear()
        caps.update(_ORIGINAL_CAPS[key] if configuration is None else {g: v[key] for g, v in configuration["gaits"].items()})
    c = configuration or DEFAULT
    robot.body_height = c["height"]
    robot.step_height = max([config.STEP_HEIGHT_DEFAULT] + [v["lift"] for v in c["gaits"].values()])
    # "High steps" ignores the lift of each gait: on by default, off to see the lifts that were chosen
    robot.set_high_step_test(configuration is None)
    robot.set_gait(c["gait"])


def apply(robot, configuration, hz=startup.BOOT_HZ):
    """None = original. Standing, he steps into the new pose: body first, then the
    feet three by three. False: he is moving, nothing changed."""
    if robot.walking or not robot._driver_busy.acquire(timeout=0.5):
        return False
    try:
        now = robot._current_wires() if robot.standing else None
        _set(robot, configuration)
        if now is not None:
            driver, target = _Driver(robot), rest_pose()
            n = max(1, round(0.8 * hz))
            current = now
            for step in range(1, n + 1):
                current = startup._lift_wires_foot_fixed(now, target, step / n)
                startup._send(driver, current)
                startup.time.sleep(1.0 / hz)
            startup._reposition_reach(driver, LABELS, current, target, hz)
            startup._send(driver, target)
        robot._reset_foot_state()
        robot._last_target_feet = None
    except _Stopped:                  # servos relaxed: he is on the floor
        robot.standing = False
        write_state(False)
        robot._reset_foot_state()
    finally:
        robot._driver_busy.release()
    return True
