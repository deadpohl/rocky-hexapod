# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
world.py -- where the body is in the room, from the angles of its 18 servos.

This is not a physics engine (see sim/physics/ for PyBullet): no inertia, no
servo torque. At each step the body rests on the ground on the points that
really carry it, and moves so that the feet on the ground stay where they are:

- rest: lower convex hull of the 6 feet and of the underside of the body, under
  the center of mass. A pose that is out of balance therefore tips over;
- travel: the rigid move that best keeps the feet on the ground in place. What
  is left over is how much they slide (slip_mm_s);
- a leg without torque carries nothing: after an emergency stop the body falls.

Frame: X = front, Y = left, Z = up, meters, right-handed (same as the URDF).
"""
from itertools import combinations
from math import atan2, cos, exp, hypot, pi, radians, sin

import numpy as np

import config
from fk import fk_leg

M = 1e-3
LABELS = [m[4] for m in config.LEG_MOUNTS]
BASE_DEG = [m[2] for m in config.LEG_MOUNTS]
CONTACT_M = 0.004            # a foot this close to the ground carries weight
SETTLE_S = 0.04              # smoothing of height and tilt
BODY_RADIUS_M = 0.20
# Underside of the body: the hip servos, 18.4 mm below the hip axes (body_cad.obj)
BELLY = np.array([(m[0] * M, m[1] * M, -0.0184) for m in config.LEG_MOUNTS])
# Estimated masses, sim/physics/meshes/cad_info.json
MASS_BODY, MASS_COXA, MASS_FEMUR, MASS_TIBIA = 1.3067, 0.0853, 0.1043, 0.0588
FRONT_M = 0.10               # camera and distance sensor: front wall of the body...
FRONT_Z_M = 0.026            # ... at this height above the hip axes
LIMP_UP_DEG, LIMP_DOWN_DEG = 6.0, 2.5   # per step: a leg without torque pushed up, or falling
TOF_MAX_M = 1.3

_TRIPLES = {n: np.array(list(combinations(range(n), 3))) for n in range(3, 13)}

# The room: 5 x 5 m. cyl = (x, y, radius, height), box = (x, y, half x, half y, height)
ROOM_HALF_M = 2.5
OBSTACLES = [
    {"kind": "box", "x": 1.75, "y": 1.45, "hx": 0.35, "hy": 0.25, "h": 0.42, "color": "#3d6fb4", "name": "chest"},
    {"kind": "cyl", "x": 1.30, "y": -1.10, "r": 0.12, "h": 0.34, "color": "#c8503c", "name": "vase"},
    {"kind": "box", "x": -1.70, "y": -1.40, "hx": 0.25, "hy": 0.45, "h": 0.60, "color": "#8a6b4a", "name": "shelf"},
    {"kind": "cyl", "x": -1.20, "y": 1.30, "r": 0.16, "h": 0.32, "color": "#d9a62e", "name": "ball"},
]


def rest_plane(points, com):
    """Plane z = a x + b y + c that carries the points under com: lower convex
    hull of the points at that place. None if nothing is under com."""
    tri = points[_TRIPLES[len(points)]]
    p0, p1, p2 = tri[:, 0], tri[:, 1], tri[:, 2]
    e1, e2, d = p1 - p0, p2 - p0, com[:2] - p0[:, :2]
    det = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
    ok = np.abs(det) > 1e-7
    det = np.where(ok, det, 1.0)
    u = (d[:, 0] * e2[:, 1] - d[:, 1] * e2[:, 0]) / det
    v = (e1[:, 0] * d[:, 1] - e1[:, 1] * d[:, 0]) / det
    ok &= (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9)
    if not ok.any():
        return None
    k = int(np.argmin(np.where(ok, p0[:, 2] + u * e1[:, 2] + v * e2[:, 2], np.inf)))
    a = (e1[k, 2] * e2[k, 1] - e2[k, 2] * e1[k, 1]) / det[k]
    b = (e2[k, 2] * e1[k, 0] - e1[k, 2] * e2[k, 0]) / det[k]
    return np.array([a, b, p0[k, 2] - a * p0[k, 0] - b * p0[k, 1]])


def settle_plane(points, com, plane):
    """Where the body goes from `plane`: the ground is under the center of mass along
    the vertical, which is not the axis of a body that is already tilted."""
    tilt, _ = tilt_matrix(plane)
    level = rest_plane(points @ tilt.T, tilt @ com)
    if level is None:
        return None
    turn, height = tilt_matrix(level)
    n = tilt.T @ turn[2]
    return None if n[2] < 0.1 else np.array([-n[0] / n[2], -n[1] / n[2], -height / n[2]])


def tilt_matrix(plane):
    """Rotation that brings the normal of the plane to the vertical (no yaw), and
    the height of the body origin above that plane."""
    a, b, c = plane
    norm = (a * a + b * b + 1.0) ** 0.5
    nx, ny, nz = -a / norm, -b / norm, 1.0 / norm
    k = 1.0 / (1.0 + nz)
    r = np.array([[1 - k * nx * nx, -k * nx * ny, -nx],
                  [-k * nx * ny, 1 - k * ny * ny, -ny],
                  [nx, ny, nz]])
    return r, -c / norm


def rot2(a):
    return np.array([[cos(a), -sin(a)], [sin(a), cos(a)]])


def wrap(a):
    return (a + pi) % (2 * pi) - pi


def legs_state(wire18):
    """Feet (centers of the balls, 6x3) and center of mass in the frame of the body
    (m), and the joint angles of the meshes (rad), from the 18 wire angles."""
    feet, moment, mass = np.zeros((6, 3)), np.array([0.0024, 0.0, 0.025]), MASS_BODY
    joints = [0.0] * 18
    for i in range(6):
        leg = fk_leg(i, *wire18[i * 3:i * 3 + 3], 0.0)          # height 0: the hip axes are the origin
        pts = {k: np.array([leg[k][0], leg[k][2], leg[k][1]]) * M for k in ("shoulder", "coxa_end", "knee", "ball")}
        feet[i] = pts["ball"]
        for m, p, q in ((MASS_COXA, "shoulder", "coxa_end"), (MASS_FEMUR, "coxa_end", "knee"),
                        (MASS_TIBIA, "knee", "ball")):
            moment = moment + m * (pts[p] + pts[q]) / 2
            mass += m
        joints[i * 3:i * 3 + 3] = [radians(leg["coxa_abs_deg"] - BASE_DEG[i]), radians(leg["femur_abs_deg"]),
                                   radians(leg["tibia_abs_deg"] - leg["femur_abs_deg"])]
    return feet, moment / mass, joints


class World:
    def __init__(self, esp32, servo_dir):
        self.esp32, self.dir = esp32, servo_dir
        self.person = {"x": 1.4, "y": 0.0, "on": False}
        self.pos, self.yaw = np.zeros(2), 0.0
        self.plane = np.array([0.0, 0.0, BELLY[0, 2]])
        self.contacts = [False] * 6
        self.slip_mm_s = 0.0
        self.travel_m = 0.0
        self.bumped = False
        self._level = None
        self._prev = {}          # contact -> its place in the room at the previous step
        self.joints = [0.0] * 18
        self.step(0.01)

    def reset(self):
        self.pos, self.yaw, self._prev = np.zeros(2), 0.0, {}
        self.travel_m = 0.0

    # ------------------------------------------------------------ one step

    def _legs(self):
        """legs_state() of the angles the servos are at now."""
        feet, com, self.joints = legs_state([a * d for a, d in zip(self.esp32.shaft, self.dir)])
        return feet, com

    def step(self, dt):
        feet, com = self._legs()
        radius = config.FOOT_RADIUS_MM * M
        holds = [self.esp32.powered(i * 3 + 1) and self.esp32.powered(i * 3 + 2) for i in range(6)]
        # The foot is a ball: its lowest point is `radius` under its center along the vertical
        down = tilt_matrix(self.plane)[0][2] * radius
        soles = feet - down
        points = np.vstack([soles[holds], BELLY])
        plane = settle_plane(points, com, self.plane)
        if plane is None:            # center of mass outside every support: keep the last plane
            plane = self.plane
        k = 1.0 - exp(-dt / SETTLE_S)
        self.plane = self.plane + (plane - self.plane) * k

        # Travel: contacts found on the exact plane, positions levelled
        tilt, height = tilt_matrix(plane)
        level = (np.vstack([soles, BELLY]) @ tilt.T)
        touch = level[:, 2] + height < CONTACT_M
        touch[:6] &= holds
        self.contacts = [bool(t) for t in touch[:6]]
        self._travel(level[:, :2], touch, dt)
        self._limp_legs(feet, holds)

    def _travel(self, level, touch, dt):
        keep = [i for i in np.flatnonzero(touch) if i in self._prev]
        if keep:
            a, b = level[keep], np.array([self._prev[i] for i in keep])
            ca, cb = a.mean(axis=0), b.mean(axis=0)
            da, db = a - ca, b - cb
            yaw = self.yaw
            if len(keep) > 1:
                yaw = atan2(float((da[:, 0] * db[:, 1] - da[:, 1] * db[:, 0]).sum()), float((da * db).sum()))
            pos = cb - rot2(yaw) @ ca
            free = self._push_out(pos)
            self.bumped = bool(np.hypot(*(free - pos)) > 1e-6)
            left = np.hypot(*((a @ rot2(yaw).T + pos) - b).T)
            self.slip_mm_s += (float(left.max()) / dt * 1000.0 - self.slip_mm_s) * 0.1
            self.travel_m += float(np.hypot(*(free - self.pos)))
            self.pos, self.yaw = free, wrap(yaw)
        world = level @ rot2(self.yaw).T + self.pos
        self._prev = {int(i): world[i] for i in np.flatnonzero(touch)}

    def _limp_legs(self, feet, holds):
        """A leg without torque lies on the ground: pushed up by it, or falling to it."""
        tilt, height = tilt_matrix(self.plane)
        for i in range(6):
            if holds[i]:
                continue
            n = i * 3 + 1
            z = float(tilt[2] @ feet[i]) + height - config.FOOT_RADIUS_MM * M
            if self.esp32.powered(n) or abs(z) < 0.003:
                continue
            lo, hi = config.joint_limits(LABELS[i], "femur")
            move = LIMP_UP_DEG if z < 0 else -LIMP_DOWN_DEG
            move *= min(1.0, abs(z) / 0.02)
            wire = self.esp32.shaft[n] * self.dir[n] + move
            self.esp32.shaft[n] = max(lo, min(hi, wire)) * self.dir[n]

    # ------------------------------------------------------------ the room

    def obstacles(self):
        person = [{"kind": "cyl", "x": self.person["x"], "y": self.person["y"], "r": 0.18, "h": 1.7}]
        return OBSTACLES + (person if self.person["on"] else [])

    def _push_out(self, pos):
        """The body stops against walls and obstacles (its legs go through them)."""
        lim = ROOM_HALF_M - BODY_RADIUS_M
        x, y = max(-lim, min(lim, pos[0])), max(-lim, min(lim, pos[1]))
        for o in self.obstacles():
            if o["kind"] == "cyl":
                cx, cy, r = o["x"], o["y"], o["r"]
            else:
                cx = max(o["x"] - o["hx"], min(o["x"] + o["hx"], x))
                cy = max(o["y"] - o["hy"], min(o["y"] + o["hy"], y))
                r = 0.0
            d, need = hypot(x - cx, y - cy), r + BODY_RADIUS_M
            if 1e-6 < d < need:
                x, y = cx + (x - cx) * need / d, cy + (y - cy) * need / d
        return np.array([x, y])

    def rotation(self):
        """Body to room."""
        tilt, _ = tilt_matrix(self.plane)
        r = np.eye(3)
        r[:2, :2] = rot2(self.yaw)
        return r @ tilt

    def height(self):
        return tilt_matrix(self.plane)[1]

    def tof_mm(self):
        """Distance seen by a sensor at the front of the body, None if out of range."""
        r = self.rotation()
        o = r @ np.array([FRONT_M, 0.0, FRONT_Z_M]) + np.array([*self.pos, self.height()])
        d = r[:, 0]
        best = TOF_MAX_M
        if d[2] < -1e-6:
            best = min(best, -o[2] / d[2])
        for axis in (0, 1):
            if abs(d[axis]) > 1e-6:
                t = ((ROOM_HALF_M if d[axis] > 0 else -ROOM_HALF_M) - o[axis]) / d[axis]
                if t > 0:
                    best = min(best, t)
        for ob in self.obstacles():
            t = self._hit(ob, o, d)
            if t is not None and o[2] + d[2] * t < ob["h"]:
                best = min(best, t)
        return None if best >= TOF_MAX_M else round(best * 1000.0)

    @staticmethod
    def _hit(ob, o, d):
        if ob["kind"] == "cyl":
            fx, fy = o[0] - ob["x"], o[1] - ob["y"]
            a, b, c = d[0] ** 2 + d[1] ** 2, fx * d[0] + fy * d[1], fx * fx + fy * fy - ob["r"] ** 2
            disc = b * b - a * c
            if a < 1e-9 or disc < 0:
                return None
            t = (-b - disc ** 0.5) / a
            return t if t > 0 else None
        t0, t1 = 0.0, 1e9
        for axis, half in ((0, ob["hx"]), (1, ob["hy"])):
            center = ob["x"] if axis == 0 else ob["y"]
            if abs(d[axis]) < 1e-9:
                if abs(o[axis] - center) > half:
                    return None
                continue
            a, b = sorted(((center - half - o[axis]) / d[axis], (center + half - o[axis]) / d[axis]))
            t0, t1 = max(t0, a), min(t1, b)
        return t0 if t0 <= t1 and t0 > 0 else None

    def state(self):
        r = self.rotation()
        return {"pos": [round(float(self.pos[0]), 5), round(float(self.pos[1]), 5), round(float(self.height()), 5)],
                "rot": [round(float(v), 5) for v in r.flatten()],
                "joints": [round(v, 4) for v in self.joints], "contacts": self.contacts,
                "slip": round(self.slip_mm_s, 1), "travel": round(self.travel_m, 2), "bumped": self.bumped,
                "person": self.person}
