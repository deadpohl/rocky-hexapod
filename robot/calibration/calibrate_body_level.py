#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
calibrate_body_level.py -- Calibrates the chassis' permanent trim
(BODY_ROLL_TRIM_DEG / BODY_PITCH_TRIM_DEG, config.py), robot STANDING ON THE
GROUND.

Replaces the previous method (stick in "posture" mode, visual judgment): not
reliable, and adjusting with legs in the air (hanging under their own weight,
not the real chassis load) skews the measurement. Here the robot really
stands, real weight on all 6 legs: put a bubble level on the chassis and
adjust until horizontal.

Usage:
    python3 calibrate_body_level.py
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from serial_driver import SerialServoDriver
from startup import boot_sequence, sit_down
from ik import solve_leg, get_rest_foot_position, solve_body_pose
from config import BODY_HEIGHT_DEFAULT, LEG_MOUNTS, BODY_ROLL_TRIM_DEG, BODY_PITCH_TRIM_DEG

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT   = os.path.dirname(SCRIPT_DIR)
CONFIG_PATH = os.path.join(REPO_ROOT, "config.py")


def save_trim(name, value):
    """Same pattern as trim_servo.py::save_trim: replaces the `NAME = value`
    line in config.py (a simple constant here, not a dict)."""
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        content = f.read()
    pattern = re.compile(rf'^{re.escape(name)}\s*=\s*[-+]?\d+\.?\d*', re.MULTILINE)
    new_content, n = pattern.subn(f"{name} = {value:.2f}", content, count=1)
    if n == 0:
        print(f"Warning: {name} not found in config.py (nothing written).")
        return
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        f.write(new_content)
    print(f"config.py updated: {name} = {value:.2f}")


def send_pose(drv, roll_deg, pitch_deg):
    feet = [get_rest_foot_position(i, BODY_HEIGHT_DEFAULT) for i in range(6)]
    results = solve_body_pose(0, 0, 0, roll_deg, pitch_deg, 0,
                               body_height=BODY_HEIGHT_DEFAULT, feet_world=feet)
    for i, r in enumerate(results):
        label = LEG_MOUNTS[i][4]
        drv.set_leg_angles(label, r["coxa_deg"], r["femur_deg"], r["tibia_deg"])
    drv.commit()


def main():
    print("=" * 60)
    print("  HEXAPOD -- CHASSIS LEVEL CALIBRATION (roll/pitch)")
    print("=" * 60)
    print("\nRobot on the ground, put a real bubble level on the chassis once it is standing.")
    input("Press Enter to start the STAND UP sequence...")

    drv = SerialServoDriver()
    boot_sequence(drv, relax_wait=0.0)

    roll = BODY_ROLL_TRIM_DEG
    pitch = BODY_PITCH_TRIM_DEG
    send_pose(drv, roll, pitch)

    print(f"\nStart: roll={roll:+.2f}°  pitch={pitch:+.2f}°")
    print("Commands:")
    print("  'g'/'d'  (+0.5°/-0.5° roll)   'G'/'D'  (+2°/-2° roll)")
    print("  'h'/'b'  (+0.5°/-0.5° pitch)  'H'/'B'  (+2°/-2° pitch)")
    print("     g/d = tilt Left/Right   h/b = nose Up/Down")
    print("  'ok' (confirm and save)   'q' (cancel)\n")

    try:
        while True:
            cmd = input(f"  > roll={roll:+.2f}° pitch={pitch:+.2f}° : ").strip()
            if cmd.lower() in ("ok", "o"):
                save_trim("BODY_ROLL_TRIM_DEG", roll)
                save_trim("BODY_PITCH_TRIM_DEG", pitch)
                break
            if cmd.lower() in ("q", "n"):
                print("Cancelled, config.py unchanged.")
                break
            changed = True
            if cmd == "g":   roll += 0.5
            elif cmd == "d": roll -= 0.5
            elif cmd == "G": roll += 2.0
            elif cmd == "D": roll -= 2.0
            elif cmd == "h": pitch += 0.5
            elif cmd == "b": pitch -= 0.5
            elif cmd == "H": pitch += 2.0
            elif cmd == "B": pitch -= 2.0
            else:
                print("  Unknown command")
                changed = False
            if changed:
                send_pose(drv, roll, pitch)
    finally:
        input("\nPress Enter to start the SIT DOWN sequence...")
        sit_down(drv)
        print("Done.")


if __name__ == "__main__":
    main()
