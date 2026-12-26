# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
emotes.py -- the emote studio of the 3D page (/sim/emote-studio): computation,
and the files of robot/emotes/. The format is the one of robot/emote_core.py,
which also samples the motion here: the studio shows what the robot plays.

Two things differ from the original Emote Studio:

- an emote starts from the standing pose. The robot always shifts an emote so
  that its first keyframe falls on the pose he is in (main.py,
  _freeze_static_legs); the studio does the same on opening, so that the angles
  on the screen are the ones the servos get;
- the body rests on the ground under its center of mass, as in the simulation
  (world.py): tilt, height and falls come out of the angles alone.

A pose here is 18 wire angles and "at" = [x, y, turn, roll, pitch], where the
body is (mm, degrees: right, left side down, nose up). Only x, y and turn are
free: roll and pitch say how he was tilted just before, because the same angles
can rest on the ground in two ways. Frame: X = front, Y = left, Z = up, mm.
"""
import contextlib
import json
import os
import re
from math import asin, atan2, cos, degrees, radians, sin

import numpy as np

import config
import emote_core
from main import _freeze_static_legs

from . import studio
from .configurations import Refused
from .esp32 import SERVO_SPEED_DEG_S
from .studio import number
from .world import BELLY, LABELS, legs_state, rot2, settle_plane, tilt_matrix

DIR = os.path.join(os.path.dirname(os.path.abspath(config.__file__)), "emotes")
# The emotes that come with Rocky: read only here. Buttons, the brain and the
# "curious" gesture count on them.
ORIGINALS = ("aggressive_stance", "curious_touch", "defensive_aggressive", "foot_stomp", "pee", "wave")
NAME = re.compile(r"[A-Za-z0-9_-]{1,60}")
FPS = 30
MAX_KEYFRAMES, MAX_FRAMES = 100, 1800
MAX_MOVE_MS, MAX_HOLD_MS, MAX_LIFT_MM = 10000, 30000, 120
CONTACT_MM = 4.0
RADIUS = config.FOOT_RADIUS_MM
LEVEL = 130.0                # any height: solve_leg() wants one, the angles do not depend on it
LOOSE_MM = 8.0
FALL_DEG = 2.5               # tilt that changes at once, whatever the time step: he tips over


# ------------------------------------------------------------ one pose

def _rotation(roll, pitch, turn):
    """Body to ground (degrees)."""
    cr, sr, cp, sp = cos(-radians(roll)), sin(-radians(roll)), cos(-radians(pitch)), sin(-radians(pitch))
    turned = np.eye(3)
    turned[:2, :2] = rot2(-radians(turn))
    return turned @ np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]]) @ np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])


def _settle(angles, roll=0.0, pitch=0.0):
    """How the body rests on the ground, from this tilt: feet and center of mass in its
    frame (mm), angles of the meshes, rotation (no heading) and height above the ground."""
    feet, com, joints = legs_state(angles)
    feet, com, belly = feet * 1000.0, com * 1000.0, BELLY * 1000.0
    n = _rotation(roll, pitch, 0.0)[2]
    plane = np.array([-n[0] / n[2], -n[1] / n[2], -LEVEL])
    for _ in range(12):      # he may roll over several edges; and the foot is a ball: its lowest point moves with the tilt
        new = settle_plane(np.vstack([feet - tilt_matrix(plane)[0][2] * RADIUS, belly]), com, plane)
        if new is None:
            break
        done, plane = np.abs(new[:2] - plane[:2]).max() < 1e-6, new
        if done:
            break
    tilt, height = tilt_matrix(plane)
    return feet, com, joints, tilt, float(height)


def _placed(tilt, at):
    """Body to ground, turned by at[2] degrees to the right."""
    r = np.eye(3)
    r[:2, :2] = rot2(-radians(at[2]) - atan2(tilt[1, 0], tilt[0, 0]))
    return r @ tilt


def describe(angles, at, short=()):
    """Everything the page draws for this pose."""
    feet, com, joints, tilt, height = _settle(angles, *at[3:])
    rot, pos = _placed(tilt, at), np.array([at[0], at[1], height])
    feet = feet @ rot.T + pos
    feet[:, 2] -= RADIUS
    belly = (BELLY * 1000.0) @ rot.T + pos
    down = [i for i in range(6) if feet[i][2] < CONTACT_MM]
    lies = [p[:2] for p in belly if p[2] < CONTACT_MM]
    support = studio.hull([tuple(feet[i][:2]) for i in down] + [tuple(p) for p in lies])
    com = (rot @ com + pos)[:2]
    margin = studio.margin(support, com)
    roll, pitch = degrees(atan2(-tilt[2, 1], tilt[2, 2])), degrees(asin(tilt[2, 0]))
    return {
        "angles": [round(float(a), 2) for a in angles], "at": [round(float(v), 2) for v in (*at[:3], roll, pitch)],
        "joints": [round(q, 4) for q in joints], "rot": [round(float(v), 5) for v in rot.flatten()],
        "pos": [round(float(v), 2) for v in pos],
        "roll": round(roll, 2) + 0.0, "pitch": round(pitch, 2) + 0.0,
        "feet": [[round(float(v), 1) for v in f] for f in feet],
        "over": [k for k, a in enumerate(angles) if not studio.LIMITS[k][0] - 0.01 <= a <= studio.LIMITS[k][1] + 0.01],
        "short": list(short), "down": down, "belly": bool(lies),
        "support": [[round(float(v), 1) for v in p] for p in support],
        "com": [round(float(v), 1) for v in com], "margin": 0.0 if margin is None else round(max(0.0, margin), 1),
    }


def _follow(before, angles, short=()):
    """The next pose: the body goes where the feet that stay on the ground keep it."""
    new = describe(angles, before["at"], short)
    keep = [i for i in new["down"] if i in before["down"]]
    if not keep:
        return new
    a, b = np.array([new["feet"][i][:2] for i in keep]), np.array([before["feet"][i][:2] for i in keep])
    da, db = a - a.mean(axis=0), b - b.mean(axis=0)
    turn = 0.0
    if len(keep) > 1:
        turn = atan2(float((da[:, 0] * db[:, 1] - da[:, 1] * db[:, 0]).sum()), float((da * db).sum()))
    pos = b.mean(axis=0) + rot2(turn) @ (np.array(before["at"][:2]) - a.mean(axis=0))
    return describe(angles, [pos[0], pos[1], before["at"][2] - degrees(turn), *new["at"][3:]], short)


def _to_foot(leg, center):
    """Angles that bring the ball of this foot to `center`, in the frame of the body."""
    return studio._solve(leg, (center[0], center[1], center[2] + LEVEL - RADIUS), LEVEL)


def _numbers(values, n, what):
    if not isinstance(values, list) or len(values) != n:
        raise ValueError(f"{what}: {n} numbers are expected")
    return [number(v, -1000, 1000, what) for v in values]


def _move_foot(was, d):
    leg, to = d.get("leg"), _numbers(d.get("to"), 3, "foot")
    if leg not in range(6):
        raise ValueError("foot: a leg (0 to 5) is expected")
    rot = np.array(was["rot"]).reshape(3, 3)
    angles = list(was["angles"])
    angles[leg * 3:leg * 3 + 3], ok = _to_foot(leg, rot.T @ (np.array(to) + [0, 0, RADIUS] - was["pos"]))
    return _follow(was, angles, [] if ok else [leg])


def _move_body(was, d):
    """The feet on the ground stay in place, the raised ones move with the body."""
    x, y, z = _numbers(d.get("to"), 3, "body")
    roll, pitch, turn = (number(d.get(k), -60, 60, k) for k in ("roll", "pitch", "turn"))
    rot = _rotation(roll, pitch, turn)
    feet = _settle(was["angles"])[0] @ np.array(was["rot"]).reshape(3, 3).T + was["pos"]
    angles, short = list(was["angles"]), []
    for leg in was["down"]:
        angles[leg * 3:leg * 3 + 3], ok = _to_foot(leg, rot.T @ (feet[leg] - [x, y, z]))
        if not ok:
            short.append(leg)
    return describe(angles, [x, y, turn, roll, pitch], short)


def _mirror(was, d):
    """Left/right, on the places of the feet. mode: l2r, r2l or swap; pairs: 0 front, 1 middle, 2 rear."""
    mode, pairs = d.get("mode"), d.get("pairs") or [0, 1, 2]
    if mode not in ("l2r", "r2l", "swap") or not isinstance(pairs, list) or any(p not in (0, 1, 2) for p in pairs):
        raise ValueError("mirror: l2r, r2l or swap, and pairs 0 to 2, are expected")
    feet = _settle(was["angles"])[0]
    angles, short = list(was["angles"]), []
    for p in pairs:
        for source, leg in ((p, p + 3), (p + 3, p)):
            if mode == ("r2l" if source < 3 else "l2r"):
                continue
            angles[leg * 3:leg * 3 + 3], ok = _to_foot(leg, feet[source] * [1, -1, 1])
            if not ok:
                short.append(leg)
    return _follow(was, angles, short)


def pose(d):
    """A pose, changed by at most one of:
        foot   {"leg": 0..5, "to": [x, y, z]}: this foot goes there (its lowest point);
        body   {"to": [x, y, z], "roll", "pitch", "turn"}: the body goes there;
        mirror {"mode", "pairs"};
        angles "set": the 18 new angles."""
    at = _numbers(d.get("at"), 5, "at")
    was = describe(studio._angles(d.get("angles")), at[:3] + [max(-60.0, min(60.0, v)) for v in at[3:]])
    for what, change in (("foot", _move_foot), ("body", _move_body), ("mirror", _mirror)):
        if d.get(what) is not None:
            return change(was, d[what] if isinstance(d[what], dict) else {})
    return was if d.get("set") is None else _follow(was, studio._angles(d["set"]))


# ------------------------------------------------------------ an emote

def check(emote):
    """The emote with its own values only where they are right. ValueError otherwise."""
    if not isinstance(emote, dict):
        raise ValueError("an emote is expected")
    keyframes = emote.get("keyframes")
    if not isinstance(keyframes, list) or not 1 <= len(keyframes) <= MAX_KEYFRAMES:
        raise ValueError(f"1 to {MAX_KEYFRAMES} keyframes are expected")
    out = {**emote, "description": str(emote.get("description") or "")[:1000], "loop": bool(emote.get("loop")), "keyframes": []}
    out["body_height"] = number(emote.get("body_height", config.BODY_HEIGHT_DEFAULT), *studio.HEIGHT_RANGE, "body_height")
    for key in ("ramp_in_s", "ramp_out_s"):
        if key in emote:
            out[key] = number(emote[key], 0.1, 10, key)
    for k in keyframes:
        if not isinstance(k, dict):
            raise ValueError("a keyframe is expected")
        easing = k.get("easing", "ease_in_out")
        if easing not in emote_core.EASING_NAMES:
            raise ValueError("unknown easing")
        out["keyframes"].append({
            **k, "angles": studio._angles(k.get("angles")), "easing": easing,
            "duration_ms": number(k.get("duration_ms", 300), 0, MAX_MOVE_MS, "duration_ms"),
            "hold_ms": number(k.get("hold_ms", 0), 0, MAX_HOLD_MS, "hold_ms"),
            "lift": bool(k.get("lift", emote.get("lift", False))),
            "lift_height": number(k.get("lift_height", emote.get("lift_height", emote_core.LIFT_HEIGHT_DEFAULT_MM)), 0, MAX_LIFT_MM, "lift_height")})
    return out


def from_standing(emote):
    """The emote as the robot plays it from his standing pose."""
    rest = {label: tuple(studio.REST[i * 3:i * 3 + 3]) for i, label in enumerate(LABELS)}
    out = _freeze_static_legs(emote, rest)
    for k in out["keyframes"]:
        k["angles"] = [round(a, 2) for a in k["angles"]]
    return out


def _tilt_change(a, b):
    """Degrees between two poses, heading aside."""
    za, zb = np.array(a["rot"][6:]), np.array(b["rot"][6:])
    return degrees(2 * asin(min(1.0, float(np.linalg.norm(za - zb)) / 2)))


def _falls(emote, t0, t1, a, b):
    """A tilt that changes between two frames: a quick move, or a fall? In a
    fall, half the time step keeps all of the change in one of the halves."""
    whole = jump = _tilt_change(a, b)
    for _ in range(4):
        if jump < FALL_DEG:
            return False
        t = (t0 + t1) / 2
        m = describe(emote_core.sample_auto(emote, t), a["at"])
        first, second = _tilt_change(a, m), _tilt_change(m, b)
        if first > second:
            t1, b, jump = t, m, first
        else:
            t0, a, jump = t, m, second
    return jump > 0.6 * whole


def _loose(before, after):
    """A leg that keeps its angles, but whose foot leaves the ground: he leans over,
    or another leg pushes him up."""
    return any(i in before["down"] and after["feet"][i][2] > LOOSE_MM
               and max(abs(a - b) for a, b in zip(before["angles"][i * 3:i * 3 + 3], after["angles"][i * 3:i * 3 + 3])) < 1.0
               for i in range(6))


def film(d):
    """The whole emote, played once: frames, when and how each keyframe is
    reached, and what goes wrong on the way."""
    emote = check(d.get("emote"))
    keyframes, total = emote["keyframes"], emote_core.total_duration_ms(emote)
    n = max(1, min(MAX_FRAMES, round(total / 1000.0 * FPS)))
    starts, t = [], 0.0                       # when the move to each keyframe starts, and ends
    for i, k in enumerate(keyframes):
        move = k["duration_ms"] if i else 0.0
        starts.append((t, t + move))
        t += move + k["hold_ms"]
    times = sorted([(k * total / n, -1) for k in range(n + 1)] + [(arrival, i) for i, (_, arrival) in enumerate(starts)])
    frames, keys, falls, fast, last = [], [None] * len(keyframes), [], [], None
    for t, key in times:
        # A loop comes back to 0 at the very end
        angles = keyframes[key]["angles"] if key >= 0 else emote_core.sample_auto(emote, t if t < total or not emote["loop"] else 0)
        now = describe(angles, [0.0] * 5) if last is None else _follow(last[1], angles)
        if last and _falls(emote, last[0], t, last[1], now):
            falls.append(len(frames))
        if last and t - last[0] > 1.0:
            speed = max(abs(a - b) for a, b in zip(now["angles"], last[1]["angles"])) / (t - last[0]) * 1000.0
            if speed > SERVO_SPEED_DEG_S:
                fast.append(len(frames))
        if key >= 0:
            keys[key] = now
        else:
            frames.append(now)
        last = (t, now)
    return {"frames": frames, "keys": keys, "times": starts, "total": total, "falls": falls, "fast": fast,
            "loose": [i for i in range(1, len(keys)) if _loose(keys[i - 1], keys[i])]}


def meta():
    return {"labels": LABELS, "limits": studio.LIMITS, "rest": studio.REST, "height": config.BODY_HEIGHT_DEFAULT,
            "lift_height": emote_core.LIFT_HEIGHT_DEFAULT_MM, "max_keyframes": MAX_KEYFRAMES,
            "max_move": MAX_MOVE_MS, "max_hold": MAX_HOLD_MS, "max_lift": MAX_LIFT_MM}


# ------------------------------------------------------------ files

def _path(name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise Refused("emote_name")
    return os.path.join(DIR, name + ".json")


def names():
    """Read again each time: the original Emote Studio and the pose builder write there too."""
    return sorted(f[:-5] for f in os.listdir(DIR) if f.endswith(".json"))


def listing():
    return {"names": names(), "originals": list(ORIGINALS)}


def read(name):
    path = _path(name)
    try:
        with open(path, encoding="utf-8") as f:
            return from_standing(check(json.load(f)))
    except FileNotFoundError:
        raise Refused("emote_gone") from None
    except ValueError:                        # also what json raises
        raise Refused("emote_broken") from None


def _mine(name):
    path = _path(name)
    if name.lower() in ORIGINALS:
        raise Refused("emote_original")
    return path


def _taken(name):
    """macOS and Windows do not tell Wave from wave."""
    return name.lower() in [n.lower() for n in names()]


def _write(path, emote):
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(emote, f, indent=2, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.remove(path + ".tmp")


def change(d):
    """op: save (name, emote, new: true refuses a name already taken), rename
    (name, to) or delete (name). Returns the new listing. Refused or ValueError otherwise."""
    op, name = d.get("op"), d.get("name")
    path = _mine(name)
    if op == "save":
        if d.get("new") and _taken(name):
            raise Refused("emote_exists")
        emote = from_standing(check(d.get("emote")))
        emote["name"] = name
        # Only for the display in the original Emote Studio: servos get the angles
        for k, seen in zip(emote["keyframes"], film({"emote": emote})["keys"]):
            k["body_height"] = round(max(studio.HEIGHT_RANGE[0], seen["pos"][2]), 1)
            k["pose_vals"] = {"dx": 0, "dy": 0, "dz": 0, "roll": seen["roll"], "pitch": seen["pitch"], "yaw": 0}
        _write(path, emote)
    elif op == "rename":
        to = d.get("to")
        target = _mine(to)
        if to.lower() != name.lower() and _taken(to):
            raise Refused("emote_exists")
        try:
            with open(path, encoding="utf-8") as f:
                emote = json.load(f)
        except FileNotFoundError:
            raise Refused("emote_gone") from None
        _write(path, {**emote, "name": to})
        os.replace(path, target)
    elif op == "delete":
        try:
            os.remove(path)
        except FileNotFoundError:
            raise Refused("emote_gone") from None
    else:
        raise ValueError("unknown operation")
    return listing()
