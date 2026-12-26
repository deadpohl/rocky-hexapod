# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
studio.py -- what the leg and gait studio (page /sim/studio) needs to know.

Pure computation, with the robot's own ik.py, fk.py, gait.py and config.py: the
simulated robot does not move, and nothing is written.

A pose is 18 wire angles in degrees (S-frame order: L1, L2, L3, R1, R2, R3 x
coxa, femur, tibia) and the height of the hips above the ground in mm; the body
is level. Feet are the lowest points of the foot balls, in the frame of the 3D
page: X = front, Y = left, Z = up, here in mm.
"""
from math import cos, isfinite, radians, sin

import numpy as np

import config
from control_modes import gait_radial_amplitude
from fk import neutral_wire_angles
from gait import compute_all_foot_positions_velocity
from ik import solve_leg

from . import tuning
from .world import LABELS, legs_state

JOINTS = ("coxa", "femur", "tibia")
LIMITS = [config.joint_limits(label, j) for label in LABELS for j in JOINTS]
NEUTRAL_HEIGHT = config.TIBIA_LENGTH + config.FOOT_RADIUS_MM     # tibias vertical, feet on the ground
REST = [round({"coxa": config.REST_COXA_DEG, "femur": config.REST_FEMUR_DEG, "tibia": config.REST_TIBIA_DEG}[j]
              + config.SERVO_TRIM_DEG[f"{label}_{j}"], 2) for label in LABELS for j in JOINTS]
HEIGHT_RANGE = (20.0, 320.0)
ANGLE_MAX = 180.0
CONTACT_MM = 4.0             # a foot this close to the ground carries weight
MAX_FRAMES = 600


def meta():
    """What does not change: limits, starting poses, gaits and what the robot allows itself."""
    return {
        "labels": LABELS, "limits": LIMITS, "height_range": HEIGHT_RANGE, "max_frames": MAX_FRAMES,
        "rest": {"angles": REST, "height": config.BODY_HEIGHT_DEFAULT},
        "neutral": {"angles": [round(a, 2) for a in neutral_wire_angles(NEUTRAL_HEIGHT)],
                    "height": round(NEUTRAL_HEIGHT, 2)},
        "gait_names": list(config.GAIT_FREQUENCIES),
    }


# ------------------------------------------------------------ checks

def number(value, lo, hi, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{what}: a number is expected")
    return max(lo, min(hi, float(value)))


def _angles(values):
    if not isinstance(values, list) or len(values) != 18:
        raise ValueError("18 angles are expected")
    return [number(v, -ANGLE_MAX, ANGLE_MAX, "angle") for v in values]


def _height(value):
    return number(value, *HEIGHT_RANGE, "height")


# ------------------------------------------------------------ one pose

def hull(points):
    """Convex hull of 2D points, counterclockwise (Andrew's monotone chain)."""
    pts = sorted(set(map(tuple, points)))
    if len(pts) < 3:
        return pts

    def half(seq):
        out = []
        for p in seq:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    return half(pts) + half(reversed(pts))


def margin(polygon, point):
    """Distance from the point to the nearest side: how far the center of mass can
    move before he tips over. Negative outside, None without a polygon."""
    if len(polygon) < 3:
        return None
    worst = np.inf
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        worst = min(worst, (dx * (point[1] - a[1]) - dy * (point[0] - a[0])) / np.hypot(dx, dy))
    return float(worst)


def describe(angles, height, short=()):
    """Everything the page draws for this pose. short: legs that could not reach
    the place they were asked to."""
    feet, com, joints = legs_state(angles)
    feet = feet * 1000.0
    feet[:, 2] += height - config.FOOT_RADIUS_MM
    down = [i for i in range(6) if feet[i][2] < CONTACT_MM]
    support = hull([feet[i][:2] for i in down])
    com = com[:2] * 1000.0
    m = margin(support, com)
    return {
        "angles": [round(float(a), 2) for a in angles], "height": round(float(height), 2),
        "joints": [round(q, 5) for q in joints],
        "feet": [[round(float(v), 2) for v in f] for f in feet],
        "over": [k for k, a in enumerate(angles) if not LIMITS[k][0] - 0.01 <= a <= LIMITS[k][1] + 0.01],
        "short": list(short), "down": down,
        "support": [[round(float(v), 2) for v in p] for p in support],
        "com": [round(float(v), 2) for v in com], "margin": None if m is None else round(m, 1),
    }


def ground_height(angles):
    """Hip height that puts the lowest foot on the ground."""
    return config.FOOT_RADIUS_MM - 1000.0 * float(legs_state(angles)[0][:, 2].min())


def _solve(leg, foot, height):
    """Angles that bring the foot there, and whether it gets there."""
    r = solve_leg(leg, (foot[0], foot[2], foot[1]), height)
    return [r["coxa_deg"], r["femur_deg"], r["tibia_deg"]], r["valid"] and not r["clamped"]


def stance(feet, height):
    """The six feet on the ground at these places [x, y]."""
    angles, short = [], []
    for leg, (x, y) in enumerate(feet):
        found, ok = _solve(leg, (x, y, 0.0), height)
        angles += found
        if not ok:
            short.append(leg)
    return describe(angles, height, short)


def pose(d):
    """One pose, changed by at most one of:
        foot    {"leg": 0..5, "to": [x, y, z]}: this foot goes there;
        lift_to hip height, the feet stay where they are;
        ground  true: down or up until the lowest foot touches the ground."""
    angles, height, short = _angles(d.get("angles")), _height(d.get("height")), []
    if d.get("foot") is not None:
        foot = d["foot"] if isinstance(d["foot"], dict) else {}
        leg, to = foot.get("leg"), foot.get("to")
        if leg not in range(6) or not isinstance(to, list) or len(to) != 3:
            raise ValueError("foot: a leg (0 to 5) and 3 numbers are expected")
        found, ok = _solve(leg, [number(v, -1000, 1000, "foot") for v in to], height)
        angles[leg * 3:leg * 3 + 3] = found
        short = [] if ok else [leg]
    elif d.get("lift_to") is not None:
        feet, height = describe(angles, height)["feet"], _height(d["lift_to"])
        for leg in range(6):
            found, ok = _solve(leg, feet[leg], height)
            angles[leg * 3:leg * 3 + 3] = found
            if not ok:
                short.append(leg)
    elif d.get("ground"):
        height = _height(ground_height(angles))
    return describe(angles, height, short)


def poses(d):
    """A pasted sequence: each pose stands on its lowest foot."""
    frames = d.get("frames")
    if not isinstance(frames, list) or not 1 <= len(frames) <= MAX_FRAMES:
        raise ValueError(f"1 to {MAX_FRAMES} poses are expected")
    return {"frames": [describe(a, _height(ground_height(a))) for a in map(_angles, frames)]}


# ------------------------------------------------------------ a gait

def gait(d):
    """One full cycle, with the robot's own foot trajectories, around the feet
    of a standing pose: feet, six [x, y], and height.

    step: mm travelled by a foot on the ground; direction: 0 = forward, 90 = right;
    turn: degrees the body turns meanwhile, positive = right; lift: mm. The robot's
    own caps are not applied, so that the page can show what lies beyond them."""
    name = d.get("name")
    if name not in config.GAIT_FREQUENCIES:
        raise ValueError("unknown gait")
    step = number(d.get("step"), 0, 400, "step")
    direction = radians(number(d.get("direction"), -360, 360, "direction"))
    turn = radians(number(d.get("turn"), -90, 90, "turn"))
    lift, height = number(d.get("lift"), 0, 200, "lift"), _height(d.get("height"))
    feet = d.get("feet")
    if not isinstance(feet, list) or len(feet) != 6 or not all(isinstance(f, list) and len(f) == 2 for f in feet):
        raise ValueError("six feet are expected")
    feet = [[number(v, -1000, 1000, "foot") for v in f] for f in feet]
    n = round(number(d.get("frames"), 10, 240, "frames"))
    freq = config.GAIT_FREQUENCIES[name]
    per_s = freq / (1.0 - config.GAIT_SWING_RATIOS[name])        # 1 / time a foot stays on the ground
    frames = []
    with tuning.preview(feet):
        path = [compute_all_foot_positions_velocity(
            name, k / n, step * per_s * cos(direction), -step * per_s * sin(direction), turn * per_s, lift,
            body_height=height, freq=freq, radial_amplitude=gait_radial_amplitude(name)) for k in range(n)]
    for targets in path:
        angles, short = [], []
        for leg, f in enumerate(targets):
            found, ok = _solve(leg, (f[0], f[2], f[1]), height)
            angles += found
            if not ok:
                short.append(leg)
        frames.append(describe(angles, height, short))
    return {"frames": frames, "cycle_s": 1.0 / freq}
