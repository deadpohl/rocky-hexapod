#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
controller_walk.py -- Real-time gamepad control, simple V1:

  - One button (TRIGGER_BUTTON, BTN_EAST): 1st press = stand up
    (boot_sequence), 2nd press = gentle sit down (sit_down), alternating.
  - Left stick: Y = forward/back (vx), X = strafe (vz).
  - Right stick: X = rotation (omega).
  - Walks only while the robot is "standing" (internal state, updated by
    the button: no robot_state.py safeguard here, THIS script does the
    stand up / sit down itself).

NOT YET TESTED ON THE REAL ROBOT. Check first on the next run:
  - The right stick axis code (AXIS_RX = ABS_RX by default, the standard
    evdev convention but never confirmed on THIS 8BitDo gamepad; the script
    prints all available ABS axes at startup).
  - The lx/ly/rx -> vx/vz/omega directions (signs set by analogy with
    control_modes.py::update(), never checked here).
  - TRIGGER_BUTTON: should be right, but check again if the gamepad changed.
The script prints the code of each pressed button to help any remapping.

V1 simplifications:
  - FIXED step rate (GAIT_FREQUENCIES[gait]), not the dynamic
    rate/amplitude mix of control_modes.py.
  - No deadman/watchdog (control_modes.py has one): walking just stops when
    the sticks return to center.
  - No anti-jerk smoothing (CommandFilter) on stick commands.

Requires: paired gamepad (Bluetooth) + `pip install evdev` + ESP32 connected.
Run: python3 controller_walk.py
"""
import sys
import threading
import time

from config import (
    DEFAULT_GAIT, GAIT_FREQUENCIES, WALK_SPEED_MAX_MMS, WALK_OMEGA_MAX_RADS,
    WALK_STEP_MAX_MM, STEP_HEIGHT_DEFAULT, BODY_HEIGHT_DEFAULT,
)
from serial_driver import SerialServoDriver
from startup import boot_sequence, sit_down
from gait import compute_all_foot_positions_velocity
from ik import solve_leg
from robot_activity import write_activity
from robot_state import is_standing

try:
    from evdev import InputDevice, ecodes, list_devices
except ImportError:
    print("⚠️  evdev missing -> pip install evdev")
    sys.exit(1)

TRIGGER_BUTTON = ecodes.BTN_EAST    # stand up / sit down, confirmed on the gamepad
GAIT_BUTTON = 308                   # cycles tripod/metachronal (Y button), CONFIRMED from the printed code (= BTN_Y, alias BTN_WEST on this gamepad)
AXIS_LX = ecodes.ABS_X     # left stick horizontal -> strafe (vz)
AXIS_LY = ecodes.ABS_Y     # left stick vertical   -> forward/back (vx)
AXIS_RX = ecodes.ABS_RX    # right stick horizontal -> rotation (omega), NOT CHECKED

DEADZONE = 0.15
HZ = 50
GAITS = ["tripod", "metachronal"]   # only these two gaits on the Y button (metachronal works again since the rubber pads were removed)
GAIT = DEFAULT_GAIT if DEFAULT_GAIT in GAITS else GAITS[0]
ALL_LEGS = ["L1", "L2", "L3", "R1", "R2", "R3"]

state = {"lx": 0.0, "ly": 0.0, "rx": 0.0, "run": True}
# Initialized from robot_state.json (best effort, see its doc) rather than a
# hard-coded False: otherwise a first button press while the robot is ALREADY
# standing would rerun boot_sequence() (which starts with an abrupt relax())
# instead of recognizing the real state.
standing = {"value": is_standing()}
busy = threading.Lock()   # mutual exclusion between walk_loop and toggle_stand


def find_pad():
    pads = []
    for path in list_devices():
        d = InputDevice(path)
        caps = d.capabilities()
        abs_codes = [c for c, _ in caps.get(ecodes.EV_ABS, [])]
        n_btn = len(caps.get(ecodes.EV_KEY, []))
        has_stick = ecodes.ABS_X in abs_codes and ecodes.ABS_Y in abs_codes
        if has_stick and n_btn > 0 and "imu" not in d.name.lower():
            pads.append(d)
    if not pads:
        return None
    for d in pads:
        if any(k in d.name.lower() for k in ("8bitdo", "ultimate", "pro controller", "controller")):
            return d
    return pads[0]


def norm(absinfo, value):
    mid = (absinfo.max + absinfo.min) / 2.0
    half = (absinfo.max - absinfo.min) / 2.0
    if half == 0:
        return 0.0
    v = (value - mid) / half
    v = max(-1.0, min(1.0, v))
    return 0.0 if abs(v) < DEADZONE else v


def toggle_gait():
    global GAIT
    GAIT = GAITS[(GAITS.index(GAIT) + 1) % len(GAITS)]
    print(f">>> Gait : {GAIT}")


def toggle_stand(drv):
    if not busy.acquire(blocking=False):
        print("Already moving, ignored.")
        return
    try:
        if not standing["value"]:
            print(">>> Standing up...")
            boot_sequence(drv, relax_wait=0.0)
            standing["value"] = True
            print(">>> Standing.")
        else:
            print(">>> Sitting down...")
            sit_down(drv)
            standing["value"] = False
            print(">>> Lying down.")
    finally:
        busy.release()


def reader(pad, ax_info, drv):
    for ev in pad.read_loop():
        if not state["run"]:
            break
        if ev.type == ecodes.EV_ABS:
            if ev.code == AXIS_LX and AXIS_LX in ax_info:
                state["lx"] = norm(ax_info[AXIS_LX], ev.value)
            elif ev.code == AXIS_LY and AXIS_LY in ax_info:
                state["ly"] = norm(ax_info[AXIS_LY], ev.value)
            elif ev.code == AXIS_RX and AXIS_RX in ax_info:
                state["rx"] = norm(ax_info[AXIS_RX], ev.value)
        elif ev.type == ecodes.EV_KEY and ev.value == 1:   # key down
            print(f"  button pressed: code={ev.code}")
            if ev.code == TRIGGER_BUTTON:
                threading.Thread(target=toggle_stand, args=(drv,), daemon=True).start()
            elif ev.code == GAIT_BUTTON:
                toggle_gait()


def walk_loop(drv):
    dt = 1.0 / HZ
    gait_time = 0.0
    next_deadline = time.perf_counter() + dt
    activity_tick = 0
    while state["run"]:
        if standing["value"]:
            # evdev convention: stick "up" = low value -> negative ly for
            # "forward" (same as control_modes.py, not yet checked here).
            # Quadratic (expo) curve on forward/strafe: v*|v|, same max, gentler
            # at small stick amplitudes.
            ly_shaped = state["ly"] * abs(state["ly"])
            lx_shaped = state["lx"] * abs(state["lx"])
            vx = -ly_shaped * WALK_SPEED_MAX_MMS
            vz = -lx_shaped * WALK_SPEED_MAX_MMS
            omega = state["rx"] * WALK_OMEGA_MAX_RADS
            # Left/right direction for the HAL 9000 eye (see robot_activity.py):
            # left stick X + right stick X, NOT vx (the eye must never move up or
            # down with forward/back). Throttled to ~10Hz (HZ/5) so as not to
            # wear the SD card with 50 writes/s.
            activity_tick += 1
            if activity_tick >= 5:
                activity_tick = 0
                lr = max(-1.0, min(1.0, state["lx"] + state["rx"]))
                write_activity(bool(vx or vz or omega), lr)
            if vx or vz or omega:
                freq = GAIT_FREQUENCIES.get(GAIT, 1.5)   # read every tick (GAIT may change via toggle_gait())
                if busy.acquire(blocking=False):
                    try:
                        gait_time = (gait_time + dt * freq) % 1.0
                        feet = compute_all_foot_positions_velocity(
                            GAIT, gait_time, vx, vz, omega, STEP_HEIGHT_DEFAULT,
                            body_height=BODY_HEIGHT_DEFAULT, freq=freq, step_max=WALK_STEP_MAX_MM)
                        for i, label in enumerate(ALL_LEGS):
                            r = solve_leg(i, feet[i], BODY_HEIGHT_DEFAULT)
                            drv.set_leg_angles(label, r["coxa_deg"], r["femur_deg"], r["tibia_deg"], smooth=False)
                        drv.commit()
                    finally:
                        busy.release()
        now = time.perf_counter()
        if next_deadline - now > 0:
            time.sleep(next_deadline - now)
        next_deadline += dt


def main():
    pad = find_pad()
    if pad is None:
        from bluetooth_pad import ensure_bluetooth_connected
        ensure_bluetooth_connected()
        pad = find_pad()
    if pad is None:
        print("No gamepad detected (paired? evdev?)")
        sys.exit(1)   # non-zero code so that systemd (Restart=on-failure) retries
    print(f"[PAD] {pad.name}")
    abs_caps = dict(pad.capabilities().get(ecodes.EV_ABS, []))
    print(f"Available ABS axes: {list(abs_caps.keys())}")
    if AXIS_RX not in abs_caps:
        print(f"⚠️  AXIS_RX (code {AXIS_RX}) missing -- set AXIS_RX in the "
              f"script to one of the codes above (right stick horizontal).")
    ax_info = dict(abs_caps)

    drv = SerialServoDriver()
    print(f"Stand up / sit down button: {ecodes.BTN[TRIGGER_BUTTON]} (code {TRIGGER_BUTTON})")
    print("Left stick: forward/back + strafe. Right stick: rotation.")
    print("Ctrl+C to quit (relax).\n")

    threading.Thread(target=walk_loop, args=(drv,), daemon=True).start()
    try:
        reader(pad, ax_info, drv)
    except KeyboardInterrupt:
        pass
    finally:
        state["run"] = False
        drv.relax()
        print("\nRelax. Bye.")


if __name__ == "__main__":
    main()
