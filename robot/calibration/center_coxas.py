#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
center_coxas.py -- Sends the RAW electrical center (0.0°, no SERVO_TRIM_DEG)
to the 6 coxas, to remove/remount them on the new base at a known reference.
Femurs and tibias of ALL legs stay RELAXED (SENTINEL_DEG, no torque): only
the 6 coxa channels get an active command.

The real center will be found again with a new trim (trim_servo.py) once
remounted on the new base.

Usage:
    python3 center_coxas.py
"""

import os
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from serial_driver import SerialServoDriver

LEGS = ["L1", "L2", "L3", "R1", "R2", "R3"]
CONFIRM_DELAY_S = 15   # gives time to walk over to the robot after confirming


def main():
    print("=" * 55)
    print("  HEXAPOD -- RAW CENTERING OF THE 6 COXAS")
    print("=" * 55)
    print("\nFemurs and tibias will stay relaxed (no torque).")
    print("Only the 6 coxas will move to their raw electrical center (0.0°,")
    print("no trim: skipped on purpose here, to redo once remounted).")
    input(f"\nPress Enter to send (starts in {CONFIRM_DELAY_S}s, "
          "time to walk over to the robot)...")

    for remaining in range(CONFIRM_DELAY_S, 0, -1):
        print(f"  sending in {remaining}s...", end="\r")
        time.sleep(1)
    print(" " * 30, end="\r")

    drv = SerialServoDriver()
    for leg in LEGS:
        drv.relax_leg(leg)          # femur + tibia -> SENTINEL (relaxed)
    for leg in LEGS:
        drv.angles[drv.idx[f"{leg}_coxa"]] = 0.0
    drv.commit()
    print("\nSent. The 6 coxas are at their raw electrical center.")

    input("\nPress Enter once removing/remounting is done, to relax everything...")
    drv.relax()
    print("Relaxed. Done.")


if __name__ == "__main__":
    main()
