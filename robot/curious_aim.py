# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
curious_aim.py -- left/right orientation of the "curious" gesture.

The curious gesture extends R1 towards the "touch" pose from
curious_touche.json (see main.py::set_curious_hold). So that Rocky (the PC
brain) can POINT at what it is talking about, the coxa of that target is
shifted left or right. The direction of the shift is derived from the
kinematics (foot towards Z+ = left, fk.py conventions) rather than assumed,
so it stays correct even if an angle convention changes later.

Pure module (no hardware): tested on PC, see tests/test_rocky_robot.py.
"""

import config
from fk import fk_leg

MAX_AMOUNT_DEG = 40.0
# Elevation: femur raised by elevation_deg on top of the "touch" pose, to
# point higher (direction chosen by FK: foot goes higher). 40 measured
# regularly (~2.6 px/deg in the image); 70 to aim at faces, femur then at
# ~101 deg (limit 118).
MAX_ELEVATION_DEG = 70.0
# Legs that can point: R1 (the curious_touch.json pose) and L1, its left
# twin, to point towards the side of the thing seen.
POINT_LEGS = ("R1", "L1")


def mirror_r1_to_l1(target_r1, body_height):
    """R1 pose (raw angles) -> the same pose on L1, mirrored left/right.
    Computed in cartesian space like the pose builder's symmetry
    (sim/server.py::mirror_angles): R1's foot via FK, reflected across the
    sagittal plane (Z -> -Z), then IK on L1. Mirroring the angles directly
    would be wrong (base_ang and servo inversions differ between the two
    sides)."""
    from ik import solve_leg
    fx, fy, fz = fk_leg(config.LEG_INDEX["R1"], *target_r1, body_height)["foot"]
    r = solve_leg(config.LEG_INDEX["L1"], (fx, fy, -fz), body_height)
    return (r["coxa_deg"], r["femur_deg"], r["tibia_deg"])


def aim_target(target, leg_label, body_height, direction, amount_deg, elevation_deg=0.0):
    """Target (coxa, femur, tibia) in raw angles, oriented towards 'left' or
    'right' by amount_deg on the coxa (clamped to the measured servo
    limits), and raised by elevation_deg on the femur. Without direction or
    elevation (gamepad), the target is unchanged."""
    target = _raise(tuple(target), leg_label, body_height, elevation_deg)
    amount = min(max(float(amount_deg or 0.0), 0.0), MAX_AMOUNT_DEG)
    if direction not in ("left", "right") or amount == 0.0:
        return tuple(target)
    leg_index = config.LEG_INDEX[leg_label]
    lo, hi = config.SERVO_LIMITS_DEG[f"{leg_label}_coxa"]
    candidates = []
    for sign in (1.0, -1.0):
        coxa = min(max(target[0] + sign * amount, lo), hi)
        cand = (coxa,) + tuple(target[1:])
        foot_z = fk_leg(leg_index, *cand, body_height)["foot"][2]
        candidates.append((foot_z, cand))
    candidates.sort(key=lambda c: c[0])
    return candidates[-1][1] if direction == "left" else candidates[0][1]


def _raise(target, leg_label, body_height, elevation_deg):
    """Femur raised by elevation_deg (clamped): of the two directions, the
    one that raises the foot (Y = height, see fk.py: shoulder at
    body_height)."""
    elev = min(max(float(elevation_deg or 0.0), 0.0), MAX_ELEVATION_DEG)
    if elev == 0.0:
        return target
    leg_index = config.LEG_INDEX[leg_label]
    lo, hi = config.SERVO_LIMITS_DEG[f"{leg_label}_femur"]
    candidates = []
    for sign in (1.0, -1.0):
        femur = min(max(target[1] + sign * elev, lo), hi)
        cand = (target[0], femur, target[2])
        candidates.append((fk_leg(leg_index, *cand, body_height)["foot"][1], cand))
    return max(candidates, key=lambda c: c[0])[1]
