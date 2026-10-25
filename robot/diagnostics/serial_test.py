# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
serial_test.py -- Bring-up of the Pi -> ESP32 serial link, Pi side. NO gait:
checks the link and one simple move on L1 before trying to walk.

1) center (C)              2) sweep coxa L1 +/-25 deg (smoothed by the ESP32)   3) relax (R)
The 17 other angles stay at 0. Angle order = serial_driver.ORDER.
"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time
from math import sin, pi
from serial_driver import SerialServoDriver, ORDER, JOINTS

HZ = 50
DT = 1.0 / HZ


def main():
    drv = SerialServoDriver()       # auto-detects /dev/ttyUSB* or ttyACM*
    idx_coxa = drv.idx["L1_coxa"]

    print(">>> center 1.5s"); drv.center(); time.sleep(1.5)

    print(">>> sweep coxa L1 +/-25 deg, 3 cycles of 3 s")
    steps = int(3 * 3 * HZ)
    nd = time.perf_counter() + DT
    for k in range(steps + 1):
        drv.angles = [0.0] * 18
        drv.angles[idx_coxa] = 25.0 * sin(2 * pi * (k * DT) / 3.0)
        drv.commit()
        now = time.perf_counter()
        if nd - now > 0:
            time.sleep(nd - now)
        nd += DT

    print(">>> center 1s"); drv.center(); time.sleep(1.0)
    print(">>> relax"); drv.relax()
    print("Done.")


if __name__ == "__main__":
    main()
