#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
calibrate_pwm_range.py -- Full per-joint calibration, ONE LEG AT A TIME:
TRIM (visual center, reuses trim_servo.py::save_trim) then HIGH bound then
LOW bound (CMAX/CMIN of the ESP32 firmware, PWM), for each joint (coxa,
femur, tibia), before moving to the next one.

Bound principle: SERVO_LIMITS_DEG already holds the real mechanical bound
measured per servo (measure_joint_limits.py, by feel, "to the bound, without
forcing"). This exact value is sent as the target wire angle, and CMAX
(high bound) / CMIN (low bound) are adjusted until the servo stops EXACTLY
at the real bound. Same feel as the original measurement, one servo at a
time.

If the trim changes significantly, SERVO_LIMITS_DEG (measured under the OLD
trim) may drift slightly: a warning is shown if the difference exceeds 3
degrees, to be re-measured later with measure_joint_limits.py if needed.

Do NOT touch REST_*_DEG / SERVO_LIMITS_DEG / SERVO_MAP (already set). This
touches SERVO_TRIM_DEG (persisted immediately into config.py, like
trim_servo.py) AND CMIN/CMAX (live in RAM on the ESP32: a final reflash is
required to make it permanent, see the instructions at the end).

Do this with the ROBOT SUSPENDED / LEGS IN THE AIR (not on the ground, no
load).

Usage:
    python3 calibrate_pwm_range.py               (all 18 servos)
    python3 calibrate_pwm_range.py L2 R1          (just these legs)
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sys

from serial_driver import SerialServoDriver, SENTINEL_DEG
from trim_servo import save_trim
from config import (
    SERVO_TRIM_DEG, SERVO_LIMITS_DEG,
    REST_COXA_DEG, REST_FEMUR_DEG, REST_TIBIA_DEG,
)

ORDER = ["L1", "L2", "L3", "R1", "R2", "R3"]
JOINTS = ("coxa", "femur", "tibia")
REST_BY_JOINT = {"coxa": REST_COXA_DEG, "femur": REST_FEMUR_DEG, "tibia": REST_TIBIA_DEG}

# Values currently in esp32_hexapod.ino, used as the starting point.
# index : 0..2 L1 | 3..5 L2 | 6..8 L3 | 9..11 R1 | 12..14 R2 | 15..17 R3
CMIN0 = [250,145,100, 150,150,150, 150,150,150, 150,150,150, 150,150,150, 150,150,150]
CMID0 = [375,375,375, 375,375,375, 375,375,375, 375,375,375, 375,375,375, 375,375,375]
CMAX0 = [570,580,495, 600,600,600, 600,600,600, 600,600,600, 600,600,600, 600,600,600]
# CINV[18] from the firmware: the right femurs and tibias are inverted (mirrored
# right legs). angleToCount() does `if CINV: a = -a` BEFORE picking the
# CMIN/CMAX branch based on sign, so for these servos a POSITIVE wire angle
# (high bound) internally triggers the CMIN branch, not CMAX. Accounted for in
# active_field().
CINV0 = [False,False,False, False,False,False, False,False,False,
         False,True,True,   False,True,True,   False,True,True]


def idx(leg, joint):
    return ORDER.index(leg) * 3 + JOINTS.index(joint)


def send_k(drv, leg, joint, cal):
    i = idx(leg, joint)
    cmin, cmid, cmax = cal[i]
    drv.raw(f"K {i} {cmin} {cmid} {cmax}")


def rest_targets(leg, trims, isolate_joint=None, isolate_angle=None, relax_joints=None):
    """(coxa, femur, tibia) wire-deg: normal rest pose (REST + CURRENT trim)
    for every joint, EXCEPT isolate_joint which takes isolate_angle as-is (no
    REST added: used for the trim step AND the bound tests, which already
    send an absolute wire angle), and EXCEPT the joints in `relax_joints` (a
    set) which get SENTINEL_DEG: an INDIVIDUAL relax of that one channel
    (the others move normally in the same frame), used to get a
    mechanically blocking neighbor out of the way (e.g. a folded tibia
    blocking the femur's low bound, same issue as in measure_joint_limits.py)."""
    out = []
    for j in JOINTS:
        if relax_joints and j in relax_joints:
            out.append(SENTINEL_DEG)
        elif j == isolate_joint:
            out.append(isolate_angle)
        else:
            out.append(REST_BY_JOINT[j] + trims[f"{leg}_{j}"])
    return tuple(out)


def active_field(leg, joint, wire_angle):
    """2 (CMAX) or 0 (CMIN): the field actually used by angleToCount() for
    this wire angle, once the CINV inversion is applied."""
    i = idx(leg, joint)
    effective = -wire_angle if CINV0[i] else wire_angle
    return 2 if effective >= 0 else 0


def trim_step(drv, trims, leg, joint, relax_joints=None):
    """Reuses trim_servo.py::trim_one, isolated to THIS leg (the other 2
    joints of the leg stay at the current REST+trim, untouched; the other 5
    legs are never moved here)."""
    name = f"{leg}_{joint}"
    current = trims[name]

    print(f"\n--- TRIM {name} ---")
    print("  Goal: adjust until it is visually CENTERED (neutral position).")
    print("  Isolated from REST_*_DEG during this step: trim=0 = real electrical center.")
    print("  '+'/'++' (+1°/+5°)  '-'/'--' (-1°/-5°)  '<number>' (absolute trim)  'ok' (confirm)  's' (skip)")

    def push():
        drv.set_leg_angles(leg, *rest_targets(leg, trims, joint, trims[name], relax_joints))
        drv.commit()

    push()
    while True:
        cmd = input(f"  > trim={trims[name]:+.1f}° : ").strip().lower()
        if cmd in ('ok', 'o', ''):
            if abs(trims[name] - current) > 0.01:
                save_trim(name, trims[name])
            if abs(trims[name] - current) > 3.0:
                print(f"  Warning: trim moved by {trims[name] - current:+.1f}°, "
                      f"SERVO_LIMITS_DEG[\"{name}\"] was measured under the old trim "
                      "and may be slightly off now. Re-measure with measure_joint_limits.py if needed.")
            break
        if cmd == 's':
            break
        if cmd == '+':   trims[name] += 1; push(); continue
        if cmd == '++':  trims[name] += 5; push(); continue
        if cmd == '-':   trims[name] -= 1; push(); continue
        if cmd == '--':  trims[name] -= 5; push(); continue
        try:
            trims[name] = float(cmd)
            push()
        except ValueError:
            print("  Unknown command")

    # Back to the normal rest position (REST + final trim, blocking neighbor
    # still relaxed if relax_joints was given) before the bound tests that follow.
    drv.set_leg_angles(leg, *rest_targets(leg, trims, relax_joints=relax_joints))
    drv.commit()
    print(f"  Confirmed: {name} trim = {trims[name]:+.1f}°")


def calibrate_bound(drv, cal, trims, leg, joint, bound, relax_joints=None):
    """bound = 'hi' (measured high bound) or 'lo' (measured low bound)."""
    lo, hi = SERVO_LIMITS_DEG[f"{leg}_{joint}"]
    wire_angle = hi if bound == "hi" else lo
    i = idx(leg, joint)
    field = active_field(leg, joint, wire_angle)
    field_name = {2: "CMAX", 0: "CMIN"}[field]

    print(f"\n--- {leg}_{joint}: {'HIGH' if bound == 'hi' else 'LOW'} bound "
          f"(measured wire angle = {wire_angle:.1f}°, field = {field_name}) ---")
    print(f"  Goal: {leg}_{joint} must stop EXACTLY at the mechanical bound")
    print("  (same feel as measure_joint_limits.py): neither short nor forcing against it.")
    print("  '+'/'++' (+5/+25 counts)  '-'/'--' (-5/-25 counts)  'ok' (confirm)  's' (skip)")

    def push():
        drv.set_leg_angles(leg, *rest_targets(leg, trims, joint, wire_angle, relax_joints))
        drv.commit()

    send_k(drv, leg, joint, cal)
    push()

    while True:
        cur = cal[i][field]
        cmd = input(f"  > {leg}_{joint}({field_name})={cur} : ").strip().lower()
        if cmd in ('ok', 'o', ''):
            break
        if cmd == 's':
            break
        if cmd in ('+', '-', '++', '--'):
            amount = 25 if cmd in ('++', '--') else 5
            if cmd.startswith('-'):
                amount = -amount
            vals = list(cal[i])
            vals[field] += amount
            cal[i] = tuple(vals)
            send_k(drv, leg, joint, cal)
            push()
        else:
            print("  Unknown command")

    print(f"  Confirmed: {leg}_{joint} {field_name} = {cal[i][field]}")


def print_result(cal):
    print("\n" + "=" * 70)
    print("RESULT: paste into esp32_hexapod.ino (CMIN/CMID/CMAX):")
    print("=" * 70)
    cmin = [c[0] for c in cal]
    cmid = [c[1] for c in cal]
    cmax = [c[2] for c in cal]

    def fmt(vals):
        groups = [",".join(str(v) for v in vals[i:i + 3]) for i in range(0, 18, 3)]
        return ", ".join(groups)

    print(f"int16_t  CMIN[18]= {{{fmt(cmin)}}};")
    print(f"int16_t  CMID[18]= {{{fmt(cmid)}}};")
    print(f"int16_t  CMAX[18]= {{{fmt(cmax)}}};")
    print("\nWarning: these values are IN RAM ONLY on the ESP32. Cut the power and")
    print("   they revert to the old ones. Send this result to make a permanent")
    print("   reflash. (The trim is already persisted into config.py as you go,")
    print("   nothing more to do for that.)")


def main():
    requested = sys.argv[1:] or ORDER
    unknown = [l for l in requested if l not in ORDER]
    if unknown:
        print(f"Warning: unknown leg(s): {unknown}. Valid choices: {ORDER}")
        return

    print("=" * 70)
    print("  PER-JOINT CALIBRATION: TRIM -> HIGH BOUND -> LOW BOUND")
    print("=" * 70)
    print(f"  Legs to calibrate this time: {', '.join(requested)}")
    print("\nWarning: ROBOT MUST BE SUSPENDED / LEGS IN THE AIR (not on the ground, no load).")
    print("Warning: do NOT touch REST/LIMITS/SERVO_MAP, only TRIM and CMIN/CMAX.")
    input("\nPress Enter once the robot is suspended and ready...")

    cal = list(zip(CMIN0, CMID0, CMAX0))   # mutable list of 18 tuples (cmin,cmid,cmax)
    trims = dict(SERVO_TRIM_DEG)            # local copy, updated as we go

    drv = SerialServoDriver()
    for label in ORDER:
        drv.relax_leg(label)   # the legs not involved stay without torque the whole time
    drv.commit()
    try:
        for leg in requested:
            print(f"\n{'#' * 70}\n  LEG {leg}\n{'#' * 70}")
            for joint in JOINTS:
                # The tibia folded at its rest position can mechanically block
                # the femur's low bound (same issue as measure_joint_limits.py):
                # relaxed (not just moved) for the whole femur step, back to
                # its normal position as soon as we move on to the tibia.
                relax_joints = {"tibia"} if joint == "femur" else None
                trim_step(drv, trims, leg, joint, relax_joints)
                calibrate_bound(drv, cal, trims, leg, joint, "hi", relax_joints)
                calibrate_bound(drv, cal, trims, leg, joint, "lo", relax_joints)
            drv.relax_leg(leg)
            drv.commit()
    finally:
        print_result(cal)
        print("\nRelaxing...")
        drv.relax()
        print("Done.")


if __name__ == "__main__":
    main()
