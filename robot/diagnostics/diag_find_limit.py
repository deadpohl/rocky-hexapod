#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
diag_find_limit.py -- Finds the REAL mechanical stop of ONE joint
(coxa/femur/tibia) of ONE leg, in small steps confirmed one by one, starting
from the current position (SAFE, already clamped by the current
SERVO_LIMITS_DEG) towards the requested direction.

Why: a rest position (REST_*_DEG + trim) can end up beyond its limit in
SERVO_LIMITS_DEG, and the joint is then clamped all the time, even standing
still. Seen on L1_tibia (rest 15.76 deg, upper limit 11.00 deg): its trim had
been re-measured on the real robot (+10 deg) but the upper limit had not been
re-adjusted. This script measures the real limit of any joint.

Safety:
  - starts from the CURRENT position (already inside the limits in force, so
    safe), NOT from an arbitrary angle;
  - SMALL steps (2 deg by default), since we deliberately explore BEYOND the
    known limit;
  - EVERY step waits for a manual confirmation: watch/listen for resistance,
    grinding, or the leg touching another part of the robot BEFORE
    confirming the next step;
  - all the OTHER legs stay relaxed (none carries weight);
  - at any time, Ctrl+C relaxes everything at once (see finally).

Usage (from robot/):
    python3 diagnostics/diag_find_limit.py <leg> <joint> <direction> [step_deg]
    e.g.: python3 diagnostics/diag_find_limit.py L1 tibia + 2
        (looks for the UPPER limit of L1_tibia, 2 deg steps)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from serial_driver import SerialServoDriver
from config import REST_COXA_DEG, REST_FEMUR_DEG, REST_TIBIA_DEG, SERVO_TRIM_DEG, SERVO_LIMITS_DEG

LEGS = ["L1", "L2", "L3", "R1", "R2", "R3"]
JOINTS = ["coxa", "femur", "tibia"]
REST_DEG = {"coxa": REST_COXA_DEG, "femur": REST_FEMUR_DEG, "tibia": REST_TIBIA_DEG}


def main():
    if len(sys.argv) < 4 or sys.argv[1] not in LEGS or sys.argv[2] not in JOINTS \
            or sys.argv[3] not in ("+", "-"):
        print(f"Usage: python3 {sys.argv[0]} <leg> <joint> <+|-> [step_deg]")
        print(f"  leg    : {', '.join(LEGS)}")
        print(f"  joint  : {', '.join(JOINTS)}")
        print(f"  +/-    : direction to explore (+ = towards the upper limit, - = towards the lower one)")
        sys.exit(1)
    leg = sys.argv[1]
    joint = sys.argv[2]
    direction = 1.0 if sys.argv[3] == "+" else -1.0
    step_deg = float(sys.argv[4]) if len(sys.argv) > 4 else 2.0
    name = f"{leg}_{joint}"

    center = REST_DEG[joint] + SERVO_TRIM_DEG[name]
    lo, hi = SERVO_LIMITS_DEG[name]
    # Start position = current CLAMPED value (already safe: it is what the
    # robot really sends for this joint today).
    start = max(lo, min(hi, center))

    print("=" * 70)
    print(f"  Searching for the REAL {'UPPER' if direction > 0 else 'LOWER'} limit "
          f"of {name}")
    print("=" * 70)
    print(f"  Rest target (REST+trim, not clamped) = {center:+.2f}°")
    print(f"  Limit IN FORCE in config.py           = ({lo:+.2f}, {hi:+.2f}°)")
    print(f"  Start (current value, clamped)        = {start:+.2f}°")
    print(f"  Step = {step_deg:+.1f}° per confirmation, direction "
          f"{'increasing (+)' if direction > 0 else 'decreasing (-)'}")
    print()
    print("  At EVERY step: watch/listen BEFORE confirming the next one.")
    print("  At the slightest resistance, grinding or collision, STOP")
    print("  (Ctrl+C, or answer 'n' instead of Enter) and note the LAST angle")
    print("  confirmed as safe: that is the real limit to put in config.py.")
    print()
    input("Press Enter to start (all the other legs will relax)...")

    drv = SerialServoDriver()
    for l in LEGS:
        drv.relax_leg(l)
    drv.commit()

    def send(angle_deg):
        drv.angles[drv.idx[name]] = angle_deg
        drv.commit()

    current = start
    try:
        print(f"\nSending start position {name} = {current:+.2f}°")
        send(current)
        input("Press Enter for the first step (or Ctrl+C to stop here)...")
        while True:
            current += direction * step_deg
            print(f"  -> {name} = {current:+.2f}°  "
                  f"({abs(current - (hi if direction>0 else lo)):.1f}° beyond "
                  f"the old limit)")
            send(current)
            ans = input("  Resistance/grinding at THIS angle? "
                        "[Enter=no, continue / r=YES resistance HERE / "
                        "n=no but stop here] ").strip().lower()
            if ans == "r":
                last_safe = current - direction * step_deg
                stop_reason = f"resistance reported AT {current:+.2f}° -- last angle WITHOUT resistance = {last_safe:+.2f}°"
                break
            if ans == "n":
                last_safe = current
                stop_reason = f"stopped on request, {current:+.2f}° sent WITHOUT reported resistance"
                break
    except KeyboardInterrupt:
        last_safe = current if 'current' in dir() else start
        stop_reason = f"Ctrl+C AT {last_safe:+.2f}° -- if it was because the joint resisted, the real safe limit is {last_safe - direction*step_deg:+.2f}°, NOT {last_safe:+.2f}°"
        print("\n[Ctrl+C] Immediate stop.")
    finally:
        if 'stop_reason' in dir():
            print(f"\n{stop_reason}")
        print("Only update SERVO_LIMITS_DEG if you are sure of the last angle WITHOUT resistance.")
        print("Relaxing all legs...")
        drv.relax()
        print("Done.")


if __name__ == "__main__":
    main()
