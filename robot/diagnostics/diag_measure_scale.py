#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
diag_measure_scale.py -- Measures the REAL degree->signal scale of ANY
joint (coxa, femur or tibia) of ONE leg. This is how the factor of 2 of the
SER0066 femurs was found.

Why: the firmware converts an angle into a signal with
    pulse = CMID + (angle/90) * (CMAX - CMID)
so (CMAX - CMID) IS the scale. calibrate_pwm_range.py measures, for each
servo, the signal at its MECHANICAL STOP, which the firmware takes as "the
signal at +90 deg". These are two different things: if one stop is at a real
60 deg and another at 90 deg, both are saved as "90 deg" and the scales
diverge. Measured result: 62% difference between the coxas (R1 turned 62%
more than L1 for the same commanded angle), 88% between the tibias. No trim
can fix that (a trim moves the zero, it does not change the slope): the legs
lift unevenly and slip while walking.

For servos of the SAME MODEL, the scale is a property of the MODEL: one
measurement is enough for all 6. Spline mounting differences are still
absorbed by SERVO_TRIM_DEG.

The measured joint starts from its ELECTRICAL CENTER (raw 0 deg, NOT the
rest position) and moves in small confirmed steps until YOU judge it has
turned a real quarter turn. All the other channels (the 2 other joints of
that leg + the 5 other legs) stay RELAXED.

CHANGES NOTHING by itself: prints the corrected CMAX to apply.

Works in BOTH DIRECTIONS: towards positive angles the firmware uses
(CMAX-CMID), towards negative ones (CMID-CMIN); the calculation follows the
right branch (always using CMAX gave a wrong result for a measurement made
backwards).

Usage (from robot/):
    python3 diagnostics/diag_measure_scale.py L1 coxa
    python3 diagnostics/diag_measure_scale.py L1 tibia

Custom real angle: some joints (the coxas especially) do not have the
mechanical room for a real quarter turn (neighboring leg, chassis). Pass a
3rd argument = the REAL angle (degrees) you will actually aim for and confirm
by eye (e.g. 45 instead of 90); the scale calculation adapts, it does not
need to be exactly 90:
    python3 diagnostics/diag_measure_scale.py L1 coxa 45
"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from serial_driver import SerialServoDriver

LEGS = ["L1", "L2", "L3", "R1", "R2", "R3"]
JOINTS = ["coxa", "femur", "tibia"]

# CURRENT values of esp32_hexapod.ino (CMIN[18]/CMID[18]/CMAX[18], order
# L1,L2,L3,R1,R2,R3 x coxa,femur,tibia). Copied here FOR THE CALCULATION ONLY:
# this script never changes the firmware. They MUST match the flashed
# firmware, otherwise "counts_sent" and the corrected CMAX/CMIN are wrong.
CMIN = [146, 268, 146,  146, 268, 146,  146, 268, 146,  146, 268, 146,  146, 268, 146,  146, 268, 146]
CMID = [375] * 18
CMAX = [604, 482, 604,  604, 482, 604,  604, 482, 604,  604, 482, 604,  604, 482, 604,  604, 482, 604]

US_PER_COUNT = 20000.0 / 4096.0     # 50 Hz, 4096 steps -> 4.883 us per count


def main():
    if len(sys.argv) not in (3, 4) or sys.argv[1] not in LEGS or sys.argv[2] not in JOINTS:
        print(f"Usage: python3 {sys.argv[0]} <leg> <joint> [real_target_angle]")
        print(f"  leg   : {LEGS}")
        print(f"  joint : {JOINTS}")
        print(f"  real_target_angle : optional, default 90 -- useful when room is short (e.g. coxa)")
        sys.exit(1)
    leg, joint = sys.argv[1], sys.argv[2]
    target_deg = float(sys.argv[3]) if len(sys.argv) == 4 else 90.0
    if target_deg <= 0:
        print("The target angle must be positive (the +/- direction is chosen with the steps, not with this parameter).")
        sys.exit(1)
    name = f"{leg}_{joint}"
    idx = LEGS.index(leg) * 3 + JOINTS.index(joint)
    cmid, cmax_old, cmin_old = CMID[idx], CMAX[idx], CMIN[idx]
    span_old = cmax_old - cmid

    print("=" * 64)
    print(f"  {name} -- measuring the real degree->signal scale")
    print("=" * 64)
    print(f"  Current scale: {span_old} counts per 90° "
          f"({span_old / 90.0:.3f} counts/degree)")
    print(f"  Start = 0° (electrical center, NOT the rest position).")
    print(f"  ONLY {name} moves -- the rest of the robot is relaxed.")
    print("  '+'/'++' (+1°/+5°)  '-'/'--' (-1°/-5°, to correct an overshoot).")
    if target_deg == 90.0:
        print("  When the joint has turned a real QUARTER TURN (real 90°): type 'ok'.")
    else:
        print(f"  When the joint has turned a real {target_deg:.0f}° "
              f"(checked by eye or with a square): type 'ok'.")
    input("\nPress Enter to send the start position (0°)...")

    drv = SerialServoDriver()
    value = 0.0

    def send():
        for other in LEGS:
            drv.relax_leg(other)          # the 3 channels of every leg -> relax
        drv.angles[drv.idx[name]] = value  # then re-arm ONLY this one
        drv.commit()

    send()
    while True:
        cmd = input(f"  > {name}={value:+.1f}° (from center): ").strip().lower()
        if cmd in ('ok', 'o'):
            break
        if cmd == '+':
            value += 1
        elif cmd == '++':
            value += 5
        elif cmd == '-':
            value -= 1
        elif cmd == '--':
            value -= 5
        else:
            print("  Unknown command ('+', '++', '-', '--', 'ok').")
            continue
        send()

    if abs(value) < 1e-6:
        print("\n  No movement -- nothing to calculate.")
    else:
        # Signal actually sent when YOU saw a real target_deg. The firmware
        # uses (CMAX-CMID) upwards and (CMID-CMIN) downwards: follow the SAME
        # branch, otherwise a measurement made backwards is wrong.
        span_used = span_old if value >= 0 else (cmid - cmin_old)
        counts_sent = abs(value) / 90.0 * span_used
        # This signal delta matches a REAL target_deg (not always 90, see the
        # real_target_angle argument) -> scaled to what a real 90 deg gives.
        span_new = counts_sent * (90.0 / target_deg)
        sens = "UPWARDS (CMAX)" if value >= 0 else "DOWNWARDS (CMIN)"
        print(f"\n  Measurement direction: {sens}, scale used = {span_used} counts/90°")
        cmax_new = cmid + span_new
        cmin_new = cmid - span_new          # symmetric: same scale on both sides
        ratio = span_new / span_used if span_used else 0.0

        print("\n" + "-" * 64)
        print(f"  Software value at the real {target_deg:.0f}°: {value:+.1f}°")
        print(f"  -> measured scale = {span_new:.0f} counts per 90° "
              f"({span_new / 90.0:.3f} counts/degree)")
        print(f"  -> ratio vs the current scale in this direction = {ratio:.3f}")
        print(f"\n  TO APPLY TO ALL JOINTS WITH THE SAME SERVO MODEL")
        print(f"  (coxas AND tibias are DS3218MG -> all 12; the femurs are")
        print(f"   SER0066/FT6325M, measured separately -> leave them alone):")
        print(f"    CMAX = {cmax_new:.0f}   (instead of {cmax_old} for {name})")
        print(f"    CMIN = {cmin_new:.0f}   (instead of {cmin_old} for {name})")
        print(f"\n  Signal at 90°: {(cmid + span_new) * US_PER_COUNT:.0f}µs "
              f"(a hobby servo accepts ~500-2500µs)")
        if (cmid + span_new) * US_PER_COUNT > 2600:
            print("    Warning: beyond the servo range, the joint will saturate before 90°")
        print("-" * 64)
        print("\n  NOTHING was changed -- check these values before applying them.")

    input("\nPress Enter to relax...")
    drv.relax()
    print("Relaxed. Done.")


if __name__ == "__main__":
    main()
