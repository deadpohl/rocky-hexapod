#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
OBSOLETE: the rest pose is computed in config.py from BODY_HEIGHT_DEFAULT and
REST_REACH. Change these two values instead; this script no longer runs.

set_rest_offset.py -- Manual adjustment of REST_FEMUR_DEG / REST_TIBIA_DEG
(GLOBAL constants, shared by all 6 legs): the real "rest pose" with feet on
the ground.

Different from trim_servo.py (which sets the PER-SERVO trim, a small
spline-play offset): here the rest INCLINATION ITSELF is set (femur raised,
tibia lowered) so the body holds at BODY_HEIGHT_DEFAULT with the feet flat
on the ground.

Moves all 6 legs SIMULTANEOUSLY on every adjustment (unlike trim_servo.py,
which isolates one servo): watch the WHOLE ROBOT, not a single leg. Aim for
a COMFORTABLE posture with margin on both sides (NOT the mechanical bound:
a REST at the edge of the joint limits blocks the gait).

Theoretical starting point (pure geometric calculation): femur ~= 54 deg. The tibia has no directly usable equivalent as-is (it is
the knee's inner angle, not "vs horizontal"): starts from the current value
(0.0), adjusted by eye.

Usage:
    python3 set_rest_offset.py
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import os
import re

from serial_driver import SerialServoDriver
from config import (
    LEG_MOUNTS, SERVO_TRIM_DEG, REST_COXA_DEG, REST_FEMUR_DEG, REST_TIBIA_DEG,
    SERVO_LIMITS_DEG,
)

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT   = os.path.dirname(SCRIPT_DIR)
CONFIG_PATH = os.path.join(REPO_ROOT, 'config.py')
LEGS = [m[4] for m in LEG_MOUNTS]


def rest_safe_range(joint):
    """Indicative range for the shared REST_*_DEG (same value for all 6
    legs): intersection, across the 6 legs, of (absolute SERVO_LIMITS_DEG
    bound - this leg's own trim). Shown for information only: this script is
    manual/by eye like trim_servo.py and measure_joint_limits.py, so there
    is NO software clamp here either (same reason as the other two: safety
    comes from watching it live, not from a computed number). The
    SERVO_LIMITS_DEG bounds themselves are still fully applied at runtime
    (ik.py) for autonomous gaits/movements."""
    los, his = [], []
    for label in LEGS:
        lo, hi = SERVO_LIMITS_DEG[f"{label}_{joint}"]
        trim = SERVO_TRIM_DEG[f"{label}_{joint}"]
        los.append(lo - trim)
        his.append(hi - trim)
    return max(los), min(his)


def save_const(name, value):
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        content = f.read()
    pattern = re.compile(rf'^{name}\s*=\s*[-+]?\d+\.?\d*', re.MULTILINE)
    new_content, n = pattern.subn(f'{name} = {value:.2f}', content, count=1)
    if n == 0:
        print(f"[WARN] {name} not found in config.py, nothing written.")
        return
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        f.write(new_content)
    print(f"[OK] config.py: {name} = {value:.2f}")


def main():
    print("=" * 60)
    print("  REST POSE ADJUSTMENT -- REST_FEMUR_DEG / REST_TIBIA_DEG")
    print("=" * 60)
    FEMUR_SAFE = rest_safe_range("femur")
    TIBIA_SAFE = rest_safe_range("tibia")
    print(f"Indicative range (worst case of the 6 legs, NOT a ceiling, free adjustment): "
          f"FEMUR {FEMUR_SAFE}  TIBIA {TIBIA_SAFE}")
    print("Goal: body held at BODY_HEIGHT_DEFAULT, feet flat, WITH MARGIN")
    print("on both sides (do not push to the mechanical bound).")
    print("No software ceiling: stop yourself at the first sign of forcing/grinding.")
    input("\nPress Enter: all 6 legs will move TOGETHER. Check that no "
          "leg is stuck before continuing...")

    femur = REST_FEMUR_DEG
    tibia = REST_TIBIA_DEG
    drv = SerialServoDriver()

    def send():
        for label in LEGS:
            tc = SERVO_TRIM_DEG[f"{label}_coxa"]
            tf = SERVO_TRIM_DEG[f"{label}_femur"]
            tt = SERVO_TRIM_DEG[f"{label}_tibia"]
            drv.set_leg_angles(label, REST_COXA_DEG + tc, femur + tf, tibia + tt)
        drv.commit()

    send()
    print("\nCommands: 'f+'/'f-' (femur +/-2 deg), 'f++'/'f--' (+/-10 deg),")
    print("            't+'/'t-' (tibia +/-2 deg), 't++'/'t--' (+/-10 deg),")
    print("            'f=<val>' / 't=<val>' (absolute value), 'ok' (confirm), 'q' (cancel)")

    while True:
        cmd = input(f"\n> femur={femur:+.1f} tibia={tibia:+.1f} : ").strip().lower()
        if cmd in ('ok', 'o', ''):
            break
        if cmd in ('q', 'n'):
            print("Cancelled, nothing written.")
            drv.relax()
            return
        changed = False
        if cmd == 'f+':    femur = femur + 2; changed = True
        elif cmd == 'f-':  femur = femur - 2; changed = True
        elif cmd == 'f++': femur = femur + 10; changed = True
        elif cmd == 'f--': femur = femur - 10; changed = True
        elif cmd == 't+':  tibia = tibia + 2; changed = True
        elif cmd == 't-':  tibia = tibia - 2; changed = True
        elif cmd == 't++': tibia = tibia + 10; changed = True
        elif cmd == 't--': tibia = tibia - 10; changed = True
        elif cmd.startswith('f='):
            try: femur = float(cmd[2:]); changed = True
            except ValueError: print("invalid value")
        elif cmd.startswith('t='):
            try: tibia = float(cmd[2:]); changed = True
            except ValueError: print("invalid value")
        else:
            print("Unknown command")
            continue
        if changed:
            send()

    save_const("REST_FEMUR_DEG", femur)
    save_const("REST_TIBIA_DEG", tibia)
    print("\nRelaxing...")
    drv.relax()
    print("Done.")


if __name__ == "__main__":
    raise SystemExit("Obsolete: change BODY_HEIGHT_DEFAULT or REST_REACH in config.py, "
                     "REST_FEMUR_DEG and REST_TIBIA_DEG follow.")
