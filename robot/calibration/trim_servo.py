#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
trim_servo.py -- Mechanical per-servo trim adjustment (degrees), leg by leg.

Replaces calibrate_servo.py for this: that older script talks directly to
the PCA9685 over I2C from the Pi, which is no longer the
right path since the move to the ESP32 (only it drives the PCA9685 boards;
the Pi now only does the serial link). This script goes through the real
current path (SerialServoDriver -> ESP32) and sets a trim in DEGREES (the
SERVO_TRIM_DEG table in config.py, applied in ik.py after REST_*_DEG): no
reflash needed.

Why a per-servo trim: the horn clips onto a SPLINED shaft, so it can never
be seated exactly at the electrical center (PWM mid); each spline position
lands slightly differently. This small offset is measured once per servo.

Usage:
    python3 trim_servo.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from serial_driver import SerialServoDriver, SENTINEL_DEG
from config_edit import set_entry, NUMBER
from config import (
    SERVO_MAP, SERVO_TRIM_DEG,
    REST_COXA_DEG, REST_FEMUR_DEG, REST_TIBIA_DEG,
)

REST_BY_JOINT = {"coxa": REST_COXA_DEG, "femur": REST_FEMUR_DEG, "tibia": REST_TIBIA_DEG}
LEGS = ["L1", "L2", "L3", "R1", "R2", "R3"]
# No numeric safeguard (TRIM_MAX_ABS) anymore: it was blocking legitimate
# recalibrations (e.g. trim already at -25 deg, only 5 deg of margin left
# downward). The real safety is watching the servo live: stop at the first
# sign of forcing/grinding, not an arbitrary ceiling.

# No direction prediction ("+ = forward" etc.): it depends on the per-servo
# inverted flag (and the left/right mirroring for the coxa), so a
# prediction computed from geometry alone can be wrong in practice. Simpler
# and more reliable: state the GOAL, watch the real movement, pick +/-
# yourself.


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def leg_targets(leg, trims, isolate=None):
    """(coxa, femur, tibia) = REST_*_DEG + current trim, for one leg.

    isolate: full name ("L1_femur") of the servo currently being trimmed.
    For THIS servo only, the trim alone is sent (without REST_*_DEG):
    otherwise "trim=0" is never visually centered (REST_FEMUR_DEG=52 deg
    for example always gets added), which would make the script's goal
    impossible to reach. The other 5 legs stay at their normal REST+trim
    (robot stability)."""
    out = []
    for j in ("coxa", "femur", "tibia"):
        key = f"{leg}_{j}"
        out.append(trims[key] if key == isolate else REST_BY_JOINT[j] + trims[key])
    return tuple(out)


def send_all(drv, trims, isolate=None, relax=None, reference=False):
    """reference: the 18 servos at their trim ALONE (reference pose: femurs
    horizontal, tibias square) instead of REST+trim. Used by this script: the
    femur just trimmed stays horizontal while you adjust the tibia.
    relax: full name ("L1_tibia") of a channel to send as SENTINEL_DEG
    (no torque) instead of its REST+trim value: used to move a neighboring
    joint out of the way BY HAND while another is being measured (see
    measure_joint_limits.py::relax_neighbor_for_sweep), without having to
    drive it electrically to clear the path."""
    for leg in LEGS:
        drv.set_leg_angles(leg, *([trims[f"{leg}_{j}"] for j in ("coxa", "femur", "tibia")]
                                  if reference else leg_targets(leg, trims, isolate)))
    if relax:
        drv.angles[drv.idx[relax]] = SENTINEL_DEG
    drv.commit()


def save_trim(name, value):
    """Updates the value of `name` in the SERVO_TRIM_DEG dict of config.py."""
    set_entry("SERVO_TRIM_DEG", name, NUMBER, f"{value:.2f}")


def trim_one(drv, trims, name):
    current = trims[name]

    print(f"\n--- Trim {name} ---")
    print("  Goal: adjust until "
          + {"coxa": "the coxa is in line with its hip.",
             "femur": "the femur is HORIZONTAL.",
             "tibia": "the blade of the tibia is SQUARE (90 deg) to the femur."}[name.split("_")[1]])
    print("  The 18 servos stay at their center + trim: trim=0 = real electrical center.")
    print("  '+'/'++' (+1°/+5°)  '-'/'--' (-1°/-5°): watch the real movement, use whichever works.")
    print("  '<number>' (absolute trim in degrees)  'ok' (confirm)  'q' (cancel)")
    print("  No software ceiling: stop yourself at the first sign of forcing/grinding.")

    def push(t):
        trims[name] = t
        send_all(drv, trims, reference=True)

    push(current)
    while True:
        cmd = input(f"  > trim={trims[name]:+.1f}° : ").strip().lower()
        if cmd in ('ok', 'o', ''):
            save_trim(name, trims[name])
            if abs(trims[name] - current) > 0.01:
                print(f"Warning: trim changed for {name}: run 'bringup.py limits' again, SERVO_LIMITS_DEG "
                      "includes the trim.")
            return
        if cmd in ('q', 'n'):
            trims[name] = current
            send_all(drv, trims, reference=True)
            print("  Cancelled, trim unchanged.")
            return
        if cmd == '+':   push(trims[name] + 1); continue
        if cmd == '++':  push(trims[name] + 5); continue
        if cmd == '-':   push(trims[name] - 1); continue
        if cmd == '--':  push(trims[name] - 5); continue
        try:
            v = float(cmd)
        except ValueError:
            print("  Unknown command")
            continue
        push(v)


def main():
    print("=" * 55)
    print("  HEXAPOD -- MECHANICAL TRIM PER SERVO (degrees)")
    print("=" * 55)
    print("\nWarning: at startup, the 18 servos go to the reference pose (center + saved trim):")
    print("   femurs horizontal, tibias square.")
    print("   Check that every mounted leg can move without hitting anything.")
    input("\nPress Enter to continue...")

    trims = dict(SERVO_TRIM_DEG)
    drv = SerialServoDriver()
    send_all(drv, trims, reference=True)
    time.sleep(0.3)

    names = sorted(SERVO_MAP.keys())
    try:
        while True:
            print("\nAvailable servos:")
            for i, n in enumerate(names):
                print(f"  {i:2d}. {n:12s}  (current trim = {trims[n]:+.1f}°)")
            choice = input("\nNumber (or name) of the servo to adjust (empty = quit) : ").strip()
            if not choice:
                break
            if choice.isdigit() and 0 <= int(choice) < len(names):
                name = names[int(choice)]
            elif choice in SERVO_MAP:
                name = choice
            else:
                print(f"Unknown servo: {choice}")
                continue
            trim_one(drv, trims, name)
    finally:
        print("\nRelaxing...")
        drv.relax()
        print("Done.")


if __name__ == "__main__":
    main()
