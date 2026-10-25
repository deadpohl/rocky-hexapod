# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
tof_diag.py -- Tuning of the VL53L1X ToF sensor (see tof.py): live readings,
to choose the tilt of the sensor housing, the ROI and the obstacle threshold.

Run it on the Pi with the main program (main_serial.py) STOPPED: two
programs reading the same sensor get in each other's way.

Usage (from robot/):
    python diagnostics/tof_diag.py                      # settings from config.py
    python diagnostics/tof_diag.py --roi 4 4 --center 167
    python diagnostics/tof_diag.py --roi 16 16          # wide beam, for comparison

Method:
1. Robot standing, nothing in front: the distance must be "nothing" or far
   (floor seen beyond ~300 mm). If the floor is seen too close, tilt the
   housing up, or move the ROI up (--center: SPADs 0 to 255, 199 = center;
   which way is up depends on the mounting, try both sides).
2. Put a low obstacle (box, chair leg) at 30, 20, 10 cm: it must be seen.
   The lowest one that matters: an obstacle that would catch the legs.
3. Copy the chosen values into config.py (TOF_*).
"""
import argparse
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C   # noqa: E402
import tof           # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--roi", nargs=2, type=int, default=None, metavar=("W", "H"))
    ap.add_argument("--center", type=int, default=None)
    ap.add_argument("--budget", type=int, default=None, help="timing budget in ms (20, 33, 50, 100...)")
    args = ap.parse_args()
    if args.roi:
        C.TOF_ROI = tuple(args.roi)
    if args.center is not None:
        C.TOF_ROI_CENTER = args.center
    if args.budget:
        C.TOF_TIMING_BUDGET_MS = args.budget

    sensor = tof._open_sensor()
    print(f"ROI {C.TOF_ROI} center {C.TOF_ROI_CENTER or 'default'} budget {C.TOF_TIMING_BUDGET_MS} ms "
          f"-- config threshold {C.TOF_OBSTACLE_MM} mm -- Ctrl+C to stop")
    window = []
    t_print = time.time()
    n = 0
    try:
        while True:
            if not sensor.data_ready:
                time.sleep(0.005)
                continue
            cm = sensor.distance
            sensor.clear_interrupt()
            mm = None if cm is None else cm * 10.0
            window.append(mm)
            n += 1
            if time.time() - t_print >= 0.5:
                seen = [v for v in window if v is not None]
                rate = n / (time.time() - t_print)
                if seen:
                    med = statistics.median(seen)
                    flag = "  <<< OBSTACLE" if med < C.TOF_OBSTACLE_MM else ""
                    print(f"{med:6.0f} mm (min {min(seen):5.0f}, max {max(seen):5.0f}) "
                          f"{len(seen)}/{len(window)} valid readings, {rate:4.1f}/s{flag}")
                else:
                    print(f"   nothing in range ({len(window)} readings, {rate:4.1f}/s)")
                window, n, t_print = [], 0, time.time()
    except KeyboardInterrupt:
        sensor.stop_ranging()


if __name__ == "__main__":
    main()
