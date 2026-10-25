#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
center_tibias.py -- Sends the RAW electrical center (0.0°, no REST_TIBIA_DEG
or SERVO_TRIM_DEG) to the 6 tibias, to mount the horn on the new DS3218MG
servos at a known reference. Coxas and femurs of ALL legs stay RELAXED
(SENTINEL_DEG, no torque): only the 6 tibia channels get an active command.

The real center will be found again with a new trim (trim_servo.py) once
remounted.

Usage:
    python3 center_tibias.py
"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from serial_driver import SerialServoDriver

LEGS = ["L1", "L2", "L3", "R1", "R2", "R3"]


def main():
    print("=" * 55)
    print("  HEXAPOD -- RAW CENTERING OF THE 6 TIBIAS (DS3218MG)")
    print("=" * 55)
    print("\nCoxas and femurs will stay relaxed (no torque).")
    print("Only the 6 tibias will move to their raw electrical center (0.0°,")
    print("no REST_TIBIA_DEG or trim: skipped on purpose here).")
    input("\nPress Enter to send...")

    drv = SerialServoDriver()
    for leg in LEGS:
        drv.relax_leg(leg)          # coxa + femur -> SENTINEL (relaxed)
    for leg in LEGS:
        drv.angles[drv.idx[f"{leg}_tibia"]] = 0.0
    drv.commit()
    print("\nSent. The 6 tibias are at their raw electrical center.")

    input("\nPress Enter once mounting is done, to relax everything...")
    drv.relax()
    print("Relaxed. Done.")


if __name__ == "__main__":
    main()
