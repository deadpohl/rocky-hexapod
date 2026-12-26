# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
physics.py -- "with his real weight": a pose, a gait or an emote of the studios,
with gravity, contacts and servo torque (physics_process.py, in PyBullet).

The studios place the body on its feet and let the servos do anything. Here he
can sag, slip, lag behind or fall. PyBullet is optional (requirements-physics.txt).

Same frame as the pages: X = front, Y = left, Z = up, mm.
"""
import json
import os
import subprocess
import sys
from math import acos, atan2, cos, degrees, radians, sin

import numpy as np

import config
import emote_core
from control_modes import min_swing_duration

from . import emotes, studio
from .configurations import Refused
from .physics_process import FRAME_EVERY, RATE
from .world import LABELS, legs_state

HERE = os.path.dirname(os.path.abspath(__file__))
FPS = RATE // FRAME_EVERY
MAX_S = 60.0
TIMEOUT_S = 120
HOLD_S, WALK_S, AFTER_S = 4.0, 4.0, 1.0      # a pose is held, a gait goes on (after its first cycle), the end of an emote is held
SETTLE_S = 0.4               # standing, before a motion starts
LOAD_S = 0.25                # a servo at its limit for less than this only catches up
FALLEN_DEG = 55.0            # as in run_pybullet.py
TIPPED_DEG, SAGGED_MM, SLIPPED_MM = 8.0, 10.0, 10.0
TIRED, STUCK = 0.6, 0.95     # share of the torque limit


# ------------------------------------------------------------ what is asked

def _between(path, at):
    """path at this place, between two of its entries."""
    i = min(int(at), len(path) - 1)
    a, b = np.array(path[i]), np.array(path[min(i + 1, len(path) - 1)])
    return a + (b - a) * (at - i)


def _held(d):
    angles, height = studio._angles(d.get("angles")), studio._height(d.get("height"))
    n = round(HOLD_S * RATE)
    return [angles] * (n + 1), [height] * (n + 1), None


def _sequence(d):
    """Poses pasted in the leg studio, once, in cycle_s seconds."""
    poses = studio.poses(d)["frames"]
    n = round(studio.number(d.get("cycle_s"), 0.1, MAX_S - AFTER_S, "cycle_s") * RATE)
    at = [min(k / n, 1.0) * (len(poses) - 1) for k in range(n + round(AFTER_S * RATE) + 1)]
    return [_between([p["angles"] for p in poses], a) for a in at], [float(_between([p["height"] for p in poses], a)) for a in at], None


def _walk(d):
    """From the standing pose, the first cycle grows into the gait. The pace is the
    one the robot takes at full stick (cadence_hz in control_modes.py), often slower
    than the cycle shown in the studio."""
    film = studio.gait({**d, "frames": 120})
    pace = min(config.WALK_CADENCE_MAX_HZ, config.GAIT_SWING_RATIOS[d["name"]] / min_swing_duration(d["name"]))
    cycle, n, height = 1.0 / pace, len(film["frames"]), film["frames"][0]["height"]
    path = [f["angles"] for f in film["frames"]] + [film["frames"][0]["angles"]]
    start = np.array(studio.stance([[float(v) for v in f] for f in d["feet"]], height)["angles"])
    total = round((cycle + max(WALK_S, 2 * cycle)) * RATE)
    targets = []
    for k in range(total + 1):
        t = k / RATE / cycle
        targets.append(start + (_between(path, t % 1 * n) - start) * min(1.0, t))
    on_ground = 1.0 - config.GAIT_SWING_RATIOS[d["name"]]
    direction = radians(studio.number(d.get("direction"), -360, 360, "direction"))
    step = studio.number(d.get("step"), 0, 400, "step") / on_ground / cycle          # mm/s
    turn = -studio.number(d.get("turn"), -90, 90, "turn") / on_ground / cycle        # degrees/s, to the left
    return targets, [height] * (total + 1), {
        "from": round(cycle * FPS), "speed": step, "way": (cos(direction), -sin(direction)), "turn": turn}


def _emote(d):
    emote = emotes.from_standing(emotes.check(d.get("emote")))
    total = min(emote_core.total_duration_ms(emote), (MAX_S - AFTER_S) * 1000.0)
    n = round((total / 1000.0 + AFTER_S) * RATE)
    last = 0.0 if emote["loop"] else total
    return [emote_core.sample_auto(emote, min(t, total) if t < total else last) for t in (k * 1000.0 / RATE for k in range(n + 1))], None, None


KINDS = {"pose": _held, "poses": _sequence, "gait": _walk, "emote": _emote}


def _expected(targets, heights):
    """Up vector of the body and height, for each frame, when he follows exactly."""
    if heights is not None:                  # leg studio: the body is level
        return [(np.array([0.0, 0.0, 1.0]), h) for h in heights[::FRAME_EVERY]]
    out, now = [], None
    for angles in targets[::FRAME_EVERY]:
        now = emotes.describe(angles, [0.0] * 5 if now is None else [0.0, 0.0, 0.0, *now["at"][3:]])
        out.append((np.array(now["rot"][6:]), now["pos"][2]))
    return out


# ------------------------------------------------------------ the test

def _run(targets, height, settle):
    joints = [[float(q) for q in legs_state(a)[2]] for a in targets]
    try:
        done = subprocess.run([sys.executable, os.path.join(HERE, "physics_process.py")],
                              input=json.dumps({"targets": joints, "height": height / 1000.0, "settle": settle}),
                              stdout=subprocess.PIPE, text=True, encoding="utf-8", timeout=TIMEOUT_S)
        return json.loads(done.stdout)
    except (subprocess.TimeoutExpired, ValueError):          # ValueError: it stopped before the end
        raise Refused("weight_failed") from None


def _smooth(values, n):
    """Mean of each value and the n - 1 before it."""
    total = np.cumsum(np.vstack([np.zeros((1, values.shape[1])), values]), axis=0)
    k = np.arange(1, len(values) + 1)
    first = np.maximum(0, k - n)
    return (total[k] - total[first]) / (k - first)[:, None]


def _walked(frames, asked):
    """Share of the way and of the turn that he really did, once the gait is established."""
    pos = np.array([f["pos"][:2] for f in frames])[asked["from"]:] * 1000.0
    yaw = np.unwrap([atan2(f["rot"][3], f["rot"][0]) for f in frames])[asked["from"]:]
    seconds = (len(pos) - 1) / FPS
    middle, step = (yaw[1:] + yaw[:-1]) / 2, np.diff(pos, axis=0)
    front = (step[:, 0] * np.cos(middle) + step[:, 1] * np.sin(middle)).sum()
    left = (-step[:, 0] * np.sin(middle) + step[:, 1] * np.cos(middle)).sum()
    out = {}
    if asked["speed"] > 1:
        out["way"] = round(float(front * asked["way"][0] + left * asked["way"][1]) / seconds / asked["speed"], 3)
    if abs(asked["turn"]) > 1:
        out["turn"] = round(degrees(float(yaw[-1] - yaw[0])) / seconds / asked["turn"], 3)
    return out


def film(d):
    """What happens: frames for the page, and the verdict. {"missing": the command
    that installs PyBullet} if it is not there."""
    if d.get("kind") not in KINDS:
        raise ValueError("kind: pose, poses, gait or emote is expected")
    targets, heights, asked = KINDS[d["kind"]](d)
    expected = _expected(targets, heights)
    raw = _run(targets, expected[0][1], 0.0 if d["kind"] == "pose" else SETTLE_S)
    if raw.get("missing"):
        return {"missing": f'"{sys.executable}" -m pip install -r sim/extended/requirements-physics.txt'}
    raw = raw["frames"]
    load = _smooth(np.array([f["load"] for f in raw]), round(LOAD_S * FPS))
    up = np.array([f["rot"][6:] for f in raw])
    tilts = [degrees(acos(min(1.0, u[2]))) for u in up]
    off = [degrees(acos(min(1.0, float(u @ e)))) for u, (e, _) in zip(up, expected)]
    drop = _smooth(np.array([[h - f["pos"][2] * 1000.0] for f, (_, h) in zip(raw, expected)]), round(LOAD_S * FPS))[:, 0]
    frames = []
    for f, l in zip(raw, load):
        support = studio.hull([(x * 1000.0, y * 1000.0) for x, y in f["points"]])
        com = [v * 1000.0 for v in f["com"]]
        margin = studio.margin(support, com)
        frames.append({
            "pos": [round(v * 1000.0, 1) for v in f["pos"]], "rot": [round(v, 5) for v in f["rot"]],
            "joints": [round(q, 4) for q in f["joints"]], "load": [round(float(v), 2) for v in l],
            "down": f["down"], "support": [[round(v, 1) for v in p] for p in support],
            "com": [round(v, 1) for v in com], "margin": 0.0 if margin is None else round(max(0.0, margin), 1)})
    worst = int(load.max(axis=0).argmax())
    slip = [v * 1000.0 for v in raw[-1]["slip"]]
    fell, tipped = max(tilts) >= FALLEN_DEG, max(off) >= TIPPED_DEG
    sagged = float(drop.max()) >= SAGGED_MM
    return {
        "frames": frames, "fps": FPS,
        "verdict": "fell" if fell else "tipped" if tipped else "sagged" if sagged else "holds",
        # The moment to look at, when something goes wrong
        "when": next((k / FPS for k in range(len(raw)) if (tilts[k] >= FALLEN_DEG if fell else off[k] >= TIPPED_DEG if tipped else drop[k] >= SAGGED_MM)), None),
        "tilt": round(max(off), 1), "drop": round(max(0.0, float(drop.max())), 1),
        "slip": round(max(slip), 1), "slipping": LABELS[int(np.argmax(slip))],
        "load": round(float(load[:, worst].max()), 2), "loaded": [LABELS[worst // 3], studio.JOINTS[worst % 3]],
        "walked": _walked(raw, asked) if asked else None}
