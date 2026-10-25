#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
calibrate_ground_level.py -- Per-leg calibration against the GROUND (not the
servo horn), to correct a leg-to-leg offset that is invisible once the robot
is standing.

Different from trim_servo.py (centers the horn with no load, no common
physical reference) and set_rest_offset.py (adjusts REST_FEMUR/TIBIA_DEG
GLOBALLY, all 6 legs together): here the GROUND is used as an ABSOLUTE
reference, leg by leg, while the robot is SUSPENDED (not standing). On the
ground, the body weight mechanically forces every leg to the same height
and HIDES any calibration offset between them; suspended, the height offset
commanded by REST+trim becomes directly visible and measurable.

Finding that motivated this script: with the robot suspended and the rest
pose sent, R2, L1 and L2 were visibly higher than L3, R1 and R3. An
independent test (raising a leg by +30/60mm from standing) already showed
R1 lagging well behind L1; this script checks whether the cause is a rest
calibration offset rather than a per-leg torque/mechanical issue.

An initial version adjusted femur AND tibia by hand directly: rejected
because that is underconstrained (infinitely many femur/tibia pairs give the
same foot height, so "it touches the ground" does not guarantee a coherent
posture). Rewritten so the adjustment is in HEIGHT (mm) ONLY: femur/tibia
are derived through the IK (solve_leg), which gives exactly ONE geometric
solution per target height, so there is no ambiguity. The height delta found
is then converted to a femur/tibia delta (via solve_leg at height=0 vs. the
found height) and added to the existing trim: a geometrically coherent
correction, not a blind joint-by-joint adjustment.

Usage:
    python3 calibrate_ground_level.py

Flow: robot SUSPENDED above a flat surface (table, floor) within reach of
all 6 legs in rest pose. Sends the current REST+trim (common starting point,
height 0mm = current rest position), then leg by leg: adjusts the HEIGHT of
THIS foot (+/- mm) until it just barely touches the surface. 'ok' converts
that height offset into a femur+tibia delta (geometrically coherent, via the
IK) and adds it to that leg's existing trim. The other 5 legs stay at their
current REST+trim the whole time (not isolated like in trim_servo.py):
this calibrates the REAL behavior of the rest pose, not an unloaded servo.

Like trim_servo.py/set_rest_offset.py: there is no software ceiling, safety
comes from watching the robot live (stop at the first sign of forcing). If a
trim changes here, the SERVO_LIMITS_DEG measured for that leg may become
slightly out of date: re-measure with diag_find_limit.py if odd behavior
shows up afterwards.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import re

from serial_driver import SerialServoDriver
from ik import solve_leg, get_rest_foot_position
from config import LEG_MOUNTS, SERVO_TRIM_DEG, BODY_HEIGHT_DEFAULT

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT   = os.path.dirname(SCRIPT_DIR)
CONFIG_PATH = os.path.join(REPO_ROOT, 'config.py')
LEGS = [m[4] for m in LEG_MOUNTS]
LEG_INDEX = {m[4]: i for i, m in enumerate(LEG_MOUNTS)}
BH = BODY_HEIGHT_DEFAULT


def save_trim(name, value):
    """Same mechanism as trim_servo.py::save_trim: updates ONE entry of
    SERVO_TRIM_DEG in config.py."""
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        content = f.read()
    pattern = re.compile(rf'"{re.escape(name)}":\s*[-+]?\d+\.?\d*')
    new_content, n = pattern.subn(f'"{name}": {value:.2f}', content, count=1)
    if n == 0:
        print(f"Warning: entry not found in config.py for {name} (nothing written).")
        return
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        f.write(new_content)
    print(f"config.py updated: SERVO_TRIM_DEG[\"{name}\"] = {value:.2f}")


def calibrate_leg(drv, leg):
    li = LEG_INDEX[leg]
    rx, ry, rz = get_rest_foot_position(li, BH)
    femur_name = f"{leg}_femur"
    tibia_name = f"{leg}_tibia"
    y_offset = 0.0

    print(f"\n--- {leg}: touch the ground ---")
    print("  Goal: adjust the HEIGHT of THIS foot (+/- mm) until it JUST BARELY")
    print("  touches the surface, neither in the air nor forcing against it.")
    print("  '+'/'-' 1mm   '++'/'--' 5mm   '<number>' absolute value in mm")
    print("  'ok' (confirm)  'q' (cancel, back to the current rest height)")

    def solve(y):
        return solve_leg(li, (rx, ry + y, rz), BH)

    def push(y):
        r = solve(y)
        drv.set_leg_angles(leg, r["coxa_deg"], r["femur_deg"], r["tibia_deg"])
        drv.commit()
        if not r["valid"] or r["clamped"]:
            print(f"  Warning: {'out of reach' if not r['valid'] else 'clamped'} at this offset, be careful")

    push(y_offset)
    while True:
        cmd = input(f"  > {leg} height={y_offset:+.1f}mm : ").strip().lower()
        if cmd in ('ok', 'o', ''):
            if abs(y_offset) > 0.01:
                r0 = solve(0.0)
                r1 = solve(y_offset)
                new_femur = SERVO_TRIM_DEG[femur_name] + (r1["femur_deg"] - r0["femur_deg"])
                new_tibia = SERVO_TRIM_DEG[tibia_name] + (r1["tibia_deg"] - r0["tibia_deg"])
                save_trim(femur_name, new_femur)
                save_trim(tibia_name, new_tibia)
                print(f"Warning: {leg} trim changed, re-measure with diag_find_limit.py for this leg "
                      "if odd behavior shows up afterwards (limits may be slightly off now).")
            else:
                print("  Height unchanged (0mm), nothing to save.")
            return
        if cmd in ('q', 'n'):
            y_offset = 0.0
            push(y_offset)
            print("  Cancelled, nothing changed.")
            return
        if cmd == '+':   y_offset += 1; push(y_offset); continue
        if cmd == '-':   y_offset -= 1; push(y_offset); continue
        if cmd == '++':  y_offset += 5; push(y_offset); continue
        if cmd == '--':  y_offset -= 5; push(y_offset); continue
        try:
            y_offset = float(cmd)
        except ValueError:
            print("  Unknown command")
            continue
        push(y_offset)


def main():
    print("=" * 60)
    print("  GROUND LEVEL CALIBRATION, PER LEG (robot SUSPENDED)")
    print("=" * 60)
    print("\nWarning: hold/rest the robot SUSPENDED (not standing) above a flat")
    print("   surface (table, floor) within reach of all 6 legs in rest pose.")
    print("   The body weight must NOT rest on the legs during this calibration,")
    print("   or it will exactly hide the offset this script is meant to correct.")
    input("\nPress Enter: all 6 legs will move to their current REST+trim...")

    drv = SerialServoDriver()
    for leg in LEGS:
        i = LEG_INDEX[leg]
        rx, ry, rz = get_rest_foot_position(i, BH)
        r = solve_leg(i, (rx, ry, rz), BH)
        drv.set_leg_angles(leg, r["coxa_deg"], r["femur_deg"], r["tibia_deg"])
    drv.commit()

    print(f"\nOrder: {', '.join(LEGS)} (Enter between each leg)")
    for leg in LEGS:
        input(f"\nPress Enter to calibrate {leg}...")
        calibrate_leg(drv, leg)

    print("\nAll legs calibrated. Relaxing...")
    drv.relax()
    print("Done. Restart main_serial.py to apply the new trims while running.")


if __name__ == "__main__":
    main()
