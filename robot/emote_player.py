#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
emote_player.py -- Plays an emote (JSON made by sim/emote.html) on the real
robot through SerialServoDriver. Uses the emote_core sampler to sample the
trajectory in real time, exactly like the browser preview (same Python
function, so what you see in the editor is what the robot does).

Safety: every frame goes through emote_core.clamp_to_limits() before sending
(SERVO_LIMITS_DEG, the same absolute limits as the rest of the IK pipeline):
even if the editor already warned about an overshoot, the driver must never
receive an angle beyond a measured limit.

Usage:
    python emote_player.py emotes/wave.json
    python emote_player.py emotes/wave.json --repeat 3
    python emote_player.py emotes/wave.json --mock        (no servo, only tests the timing)
    python emote_player.py emotes/wave.json --fps 30
"""
import argparse
import json
import os
import sys
import time

import emote_core
from config import LEG_MOUNTS, BODY_HEIGHT_DEFAULT
from robot_state import is_standing
from serial_driver import SerialServoDriver

JOINTS = ("coxa", "femur", "tibia")
ALL_LEGS = [m[4] for m in LEG_MOUNTS]


def load_emote(path):
    with open(path, "r", encoding="utf-8") as f:
        emote = json.load(f)
    kfs = emote.get("keyframes", [])
    if not kfs:
        raise ValueError(f"'{path}' has no keyframe")
    for i, k in enumerate(kfs):
        if len(k.get("angles", [])) != 18:
            raise ValueError(f"'{path}' keyframe {i}: needs 18 angles")
    return emote


def send_angles(driver, angles18):
    """Clamps (safety) then sends the 18 wire angles to the driver, order L1..R3."""
    safe, clamped_idx = emote_core.clamp_to_limits(angles18)
    for i, label in enumerate(ALL_LEGS):
        c, f, t = safe[i*3], safe[i*3+1], safe[i*3+2]
        driver.set_leg_angles(label, c, f, t, smooth=False)
    driver.commit()
    return clamped_idx


def _ramp_with_lift(driver, from18, to18, duration_s, hz, legs, body_height,
                    lift_height=40.0, lift_frac=0.4, eps_deg=0.5):
    """Interpolates from18 -> to18 in 2 SEQUENTIAL PHASES per leg, NOT a plain
    Cartesian arc (tried first, not enough: emote_core._foot_space_interp
    mixes horizontal sweep AND lift from s=0, so the coxa starts moving
    before the foot is actually lifted and the foot drags).

    Phase A (lift_frac of duration_s): lifts the foot STRAIGHT UP, X/Z frozen
    at the start value (so the COXA DOES NOT MOVE, same idea as
    startup.py::_lift_wires_foot_fixed) to a safe height (above both start
    AND target + lift_height).
    Phase B (the rest): sweeps the coxa / extends the leg to the target,
    ALWAYS IN THE AIR at that height.
    A leg whose from==to (within eps_deg, typically a leg frozen by
    _freeze_static_legs) is NEVER touched, not even a small bump:
    lift_pose = from as is, no movement at all."""
    from ik import solve_leg
    from fk import fk_leg
    from config import LEG_MOUNTS

    idx = {m[4]: i for i, m in enumerate(LEG_MOUNTS)}
    lift_pose = {}
    for lab in ALL_LEGS:
        i = idx[lab]
        a = from18[i*3:i*3+3]
        b = to18[i*3:i*3+3]
        if all(abs(x - y) < eps_deg for x, y in zip(a, b)):
            lift_pose[lab] = tuple(a)
            continue
        fx, fy0, fz = fk_leg(i, *a, body_height)["foot"]
        _, fy1, _ = fk_leg(i, *b, body_height)["foot"]
        fy_lift = max(fy0, fy1) + lift_height
        r = solve_leg(i, (fx, fy_lift, fz), body_height)
        lift_pose[lab] = (r["coxa_deg"], r["femur_deg"], r["tibia_deg"])

    dt = 1.0 / hz

    def send(angles18):
        for i, lab in enumerate(ALL_LEGS):
            if lab in legs:
                driver.set_leg_angles(lab, angles18[i*3], angles18[i*3+1], angles18[i*3+2], smooth=False)
        driver.commit()
        time.sleep(dt)

    n_a = max(1, int(duration_s * lift_frac * hz))
    for step in range(1, n_a + 1):
        t = step / n_a
        angles = []
        for lab in ALL_LEGS:
            i = idx[lab]
            a, b = from18[i*3:i*3+3], lift_pose[lab]
            angles += [av + (bv - av) * t for av, bv in zip(a, b)]
        send(angles)

    n_b = max(1, int(duration_s * (1.0 - lift_frac) * hz))
    for step in range(1, n_b + 1):
        t = step / n_b
        angles = []
        for lab in ALL_LEGS:
            i = idx[lab]
            a, b = lift_pose[lab], to18[i*3:i*3+3]
            angles += [av + (bv - av) * t for av, bv in zip(a, b)]
        send(angles)


def play_on_driver(emote, driver, hz=50, legs=None, ramp_from=None, ramp_in_s=0.4,
                    ramp_to=None, ramp_s=0.4, body_height=None):
    """Plays an emote on an ALREADY created driver (creates/closes nothing),
    meant to be called FROM another script that owns the driver (e.g. the
    gamepad controller, which triggers an emote on a button press while
    walking). Every frame is clamped to the limits. Blocking (run it in a
    thread on the caller side if needed).

    ramp_from: ACTUAL start pose {label:(coxa,femur,tibia)} to interpolate
    from toward the emote's frame 0 over ramp_in_s seconds, BEFORE playing
    the emote. Without it the very first frame sent is the raw frame 0 (an
    instant jump: an emote recorded with another calibration can have a
    frame 0 far from the current pose). Interpolated by _ramp_with_lift
    (Cartesian space + lift), NOT a straight line in degrees, see its
    docstring. None = jump straight to frame 0.

    ramp_to: return pose {label:(coxa,femur,tibia)} to interpolate toward at
    the end over ramp_s seconds, typically the standing rest pose, so walking
    resumes cleanly whatever the emote's final state. Same lifted
    interpolation as ramp_from. None = stay on the last frame.

    body_height: reference height (mm) for the lift arc geometry of both
    ramps. None = BODY_HEIGHT_DEFAULT (normal case: ramp_from/ramp_to come
    from rest_pose(), which matches that height)."""
    legs = legs or ALL_LEGS
    bh = body_height if body_height is not None else BODY_HEIGHT_DEFAULT
    total = emote_core.total_duration_ms(emote)
    dt = 1.0 / hz
    if ramp_from is not None:
        first = emote_core.sample_auto(emote, 0) or [0.0] * 18
        from18 = []
        for lab in ALL_LEGS:
            from18 += list(ramp_from[lab])
        _ramp_with_lift(driver, from18, first, ramp_in_s, hz, legs, bh)
    if total <= 0:
        send_angles(driver, emote_core.sample_auto(emote, 0) or [0.0] * 18)
    else:
        t0 = time.perf_counter()
        nxt = t0 + dt
        while True:
            el = (time.perf_counter() - t0) * 1000.0
            if el > total:
                break
            send_angles(driver, emote_core.sample_auto(emote, el) or [0.0] * 18)
            now = time.perf_counter()
            if nxt - now > 0:
                time.sleep(nxt - now)
            nxt += dt
    if ramp_to is not None:
        last = emote_core.sample_auto(emote, total) or [0.0] * 18
        to18 = []
        for lab in ALL_LEGS:
            to18 += list(ramp_to[lab])
        _ramp_with_lift(driver, last, to18, ramp_s, hz, legs, bh)


def play(emote, driver, fps=50, repeat=1):
    total_ms = emote_core.total_duration_ms(emote)
    loop = bool(emote.get("loop", False))
    name = emote.get("name", "?")
    dt = 1.0 / fps

    if total_ms <= 0:
        angles = emote_core.sample_auto(emote, 0)
        print(f"[{name}] static pose (no animation).")
        clamped = send_angles(driver, angles)
        if clamped:
            print(f"  ⚠ {len(clamped)} angle(s) out of limits, clamped before sending.")
        return

    n_cycles = 1 if loop else max(1, repeat)
    print(f"[{name}] {total_ms/1000:.2f}s/cycle, loop={loop}, {n_cycles if not loop else '∞ (Ctrl+C to stop)'} cycle(s), {fps} fps")

    cycle = 0
    t0 = time.perf_counter()
    next_deadline = t0 + dt
    n_clamped_frames = 0
    try:
        while True:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if not loop and elapsed_ms > total_ms:
                cycle += 1
                if cycle >= n_cycles:
                    break
                t0 = time.perf_counter()
                elapsed_ms = 0.0
            angles = emote_core.sample_auto(emote, elapsed_ms)
            clamped = send_angles(driver, angles)
            if clamped:
                n_clamped_frames += 1
            now = time.perf_counter()
            if next_deadline - now > 0:
                time.sleep(next_deadline - now)
            next_deadline += dt
    except KeyboardInterrupt:
        print("\nInterrupted (Ctrl+C).")

    if n_clamped_frames:
        print(f"  ⚠ {n_clamped_frames} frame(s) had at least one angle clamped for safety.")
    print(f"[{name}] done.")


def main():
    ap = argparse.ArgumentParser(description="Plays an emote on the robot (or in mock mode).")
    ap.add_argument("path", help="path of the emote JSON file (e.g. emotes/wave.json)")
    ap.add_argument("--mock", action="store_true", help="sends nothing to the servos (timing/logic test)")
    ap.add_argument("--fps", type=int, default=50, help="sampling rate (default 50)")
    ap.add_argument("--repeat", type=int, default=1, help="number of repeats if the emote does not loop (default 1)")
    ap.add_argument("--port", default=None, help="serial port (default: auto-detect)")
    args = ap.parse_args()

    if not os.path.isfile(args.path):
        print(f"File not found: {args.path}")
        sys.exit(1)

    # Safeguard: unlike play_on_driver() (whose callers already check that the
    # robot is standing), this CLI entry point is also run remotely from the
    # web editor (SSH, see sim/server.py::play_on_robot), where nobody
    # necessarily looks at the robot. Playing a "standing" pose on a robot
    # lying down could make an abrupt, unexpected move.
    if not args.mock and not is_standing():
        print("⚠️  Robot not marked STANDING (robot_state.json) -- refusing to play "
              "the emote to avoid an abrupt move from a lying pose. "
              "Run boot_sequence()/stand_up() first, or --mock to test "
              "the timing without touching the servos.")
        sys.exit(1)

    emote = load_emote(args.path)
    driver = SerialServoDriver(port=args.port, mock=args.mock)
    play(emote, driver, fps=args.fps, repeat=args.repeat)

    if not args.mock:
        print("Legs are not relaxed here -- the next emote or walking takes over.")


if __name__ == "__main__":
    main()
