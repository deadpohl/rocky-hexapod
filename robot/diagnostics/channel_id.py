#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
channel_id.py -- Identifies, one by one, which REAL leg/joint moves for each
of the 18 indexes sent to the firmware (order L1,L2,L3,R1,R2,R3 x
coxa,femur,tibia). Used to check the real wiring against SERVO_MAP / the
firmware's PCA/CH mapping, without assuming either one is correct.

Usage:
    python3 channel_id.py
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time

from serial_driver import SerialServoDriver, ORDER, JOINTS
from startup import rest_pose, _send

NUDGE_DEG = 15.0
CYCLES = 4          # back-and-forth moves before asking what moved
HALF_PERIOD_S = 0.4  # time between each move out and back


def main():
    drv = SerialServoDriver()
    rest = rest_pose()
    cur = dict(rest)
    _send(drv, cur)
    print("Rest pose sent.")
    input("Press Enter to start the channel-by-channel test...")

    results = {}
    try:
        for label in ORDER:
            for j, joint in enumerate(JOINTS):
                name = f"{label}_{joint}"
                base = list(cur[label])
                nudged = list(base)
                nudged[j] = base[j] + NUDGE_DEG

                print(f"[{name}] oscillation...")
                for _ in range(CYCLES):
                    cur[label] = tuple(nudged)
                    _send(drv, cur)
                    time.sleep(HALF_PERIOD_S)
                    cur[label] = tuple(base)
                    _send(drv, cur)
                    time.sleep(HALF_PERIOD_S)
                # hold still at the base position while asking
                seen = input(f"[{name}] what just moved? "
                              f"(real name, e.g. R1_tibia; Enter if correct): ").strip()
                results[name] = seen if seen else name
    finally:
        input("Press Enter to relax...")
        drv.relax()

    print("\n=== Summary ===")
    for expected, seen in results.items():
        flag = "" if seen == expected else "  <-- MISMATCH"
        print(f"  {expected:12s} -> {seen}{flag}")


if __name__ == "__main__":
    main()
