# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
safe_start.py -- Gently straightens the robot up from any position.

Run it before any test if the robot is slumped (after a sudden relax).
Ramps the femurs first (lifts the body), then the tibias and coxas.

Usage:
    python3 safe_start.py
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time
from serial_driver import SerialServoDriver

LEGS = ["L1", "L2", "L3", "R1", "R2", "R3"]
STEPS = 30
DELAY = 0.05   # 30 steps x 50 ms = 1.5 s ramp


def lerp(a, b, t):
    return a + (b - a) * t


def main():
    drv = SerialServoDriver()
    print("Gently straightening up, keep your hands ready...")
    time.sleep(0.5)

    # Step 1: femurs to 0 (lifts the body)
    print("Step 1: femurs...")
    for step in range(STEPS + 1):
        t = step / STEPS
        for leg in LEGS:
            drv.set_leg_angles(leg, 0, lerp(-30, 0, t), 0)
        drv.commit()
        time.sleep(DELAY)

    # Step 2: tibias and coxas to 0
    print("Step 2: tibias + coxas...")
    for step in range(STEPS + 1):
        t = step / STEPS
        for leg in LEGS:
            drv.set_leg_angles(leg, lerp(0, 0, t), 0, lerp(-20, 0, t))
        drv.commit()
        time.sleep(DELAY)

    print("Ready. Robot in rest position.")


if __name__ == "__main__":
    main()
