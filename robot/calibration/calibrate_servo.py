#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
Obsolete since the move to the ESP32: this script talks to the PCA9685 over
I2C DIRECTLY from the Pi, but now only the ESP32 drives the PCA9685 boards
(the Pi only does the serial link, see serial_driver.py / esp32_hexapod.ino).
Only reuse this if the Pi gets direct I2C bus access again (pre-offload
architecture). For the mechanical per-servo trim (horn play on the splines),
see trim_servo.py instead.

calibrate_servo.py -- Calibrates the real physical limits of each servo.

Simplified principle:
  1. The servo starts at neutral (375 PWM)
  2. Move in one direction to the useful physical limit -> Enter
  3. Move to the other side, to the limit -> Enter
  4. The script automatically deduces min/max from the values found
  5. The calibration is written to config.py

No need to know which direction you are moving: the script figures it out
on its own.

Usage:
    python3 calibrate_servo.py
"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sys
import os
import re
import time

# Flat layout (everything lives in /home/pi/hexapod/)
SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT   = os.path.dirname(SCRIPT_DIR)
CONFIG_PATH = os.path.join(REPO_ROOT, 'config.py')

try:
    import board
    import busio
    from adafruit_pca9685 import PCA9685
except ImportError:
    print("Missing libraries. Activate the venv:")
    print("   source /home/pi/hexapod/venv/bin/activate")
    sys.exit(1)

from config import SERVO_MAP, PCA9685_ADDRESSES

PWM_NEUTRAL = 375
PWM_ABS_MIN = 100
PWM_ABS_MAX = 650


def init_pcas():
    i2c = busio.I2C(board.SCL, board.SDA)
    pcas = []
    for addr in PCA9685_ADDRESSES:
        try:
            pca = PCA9685(i2c, address=addr)
            pca.frequency = 50
            pcas.append(pca)
            print(f"[OK] PCA9685 0x{addr:02X}")
        except Exception as e:
            print(f"[!]  PCA9685 0x{addr:02X} : {e}")
            pcas.append(None)
    return pcas


def set_pwm(pcas, pca_index, channel, pwm):
    pca = pcas[pca_index]
    if pca is None:
        print(f"[!] PCA #{pca_index} not available")
        return
    pwm = max(PWM_ABS_MIN, min(PWM_ABS_MAX, pwm))
    pca.channels[channel].duty_cycle = pwm * 16


def interactive_adjust(pcas, pca_index, channel, label, start=PWM_NEUTRAL):
    """
    Interactive adjustment of the PWM position.
    Commands: + (5)  ++ (20)  - (-5)  -- (-20)
              +1 / -1  or an absolute value  or OK
    Returns the final PWM value.
    """
    current = start
    set_pwm(pcas, pca_index, channel, current)
    print(f"\n  [{label}] current position: PWM = {current}")
    print(f"  Commands: '+' (+5)  '++' (+20)  '-' (-5)  '--' (-20)")
    print(f"              '+1'/'-1' (+/-1)  '<number>' (absolute)  'ok' (confirm)")

    while True:
        cmd = input(f"  > [{current}] : ").strip().lower()
        if cmd in ('ok', 'o', ''):
            return current
        elif cmd == '+':   current = min(PWM_ABS_MAX, current + 5)
        elif cmd == '++':  current = min(PWM_ABS_MAX, current + 20)
        elif cmd == '-':   current = max(PWM_ABS_MIN, current - 5)
        elif cmd == '--':  current = max(PWM_ABS_MIN, current - 20)
        elif cmd == '+1':  current = min(PWM_ABS_MAX, current + 1)
        elif cmd == '-1':  current = max(PWM_ABS_MIN, current - 1)
        else:
            try:
                v = int(cmd)
                if PWM_ABS_MIN <= v <= PWM_ABS_MAX:
                    current = v
                else:
                    print(f"  Warning: value out of range ({PWM_ABS_MIN}-{PWM_ABS_MAX})")
                    continue
            except ValueError:
                print("  Unknown command")
                continue
        set_pwm(pcas, pca_index, channel, current)
        time.sleep(0.05)


def calibrate_one(pcas):
    """Calibrates one servo: neutral -> limit A -> limit B -> deduces min/max."""

    print("\n" + "=" * 55)
    print("  SINGLE SERVO CALIBRATION")
    print("=" * 55)

    # List of available servos
    servo_names = sorted(SERVO_MAP.keys())
    print("\nAvailable servos:")
    for i, n in enumerate(servo_names):
        pca, ch = SERVO_MAP[n]
        print(f"  {i:2d}. {n:12s}  (PCA #{pca}, channel {ch:2d})")

    name = input("\nServo name (e.g. L1_coxa) : ").strip()
    if name not in SERVO_MAP:
        print(f"Unknown servo: {name}")
        return None

    pca_idx, channel = SERVO_MAP[name]
    print(f"\n-> {name} on PCA #{pca_idx} channel {channel}")

    # ---- Step 1: neutral ----
    print(f"\n--- {name} -- NEUTRAL (starting at {PWM_NEUTRAL}) ---")
    print("The servo will start from its neutral position.")
    print("If needed, fine-tune so the horn is perfectly centered.")
    input("Press Enter to start...")
    set_pwm(pcas, pca_idx, channel, PWM_NEUTRAL)
    time.sleep(0.3)

    mid = interactive_adjust(pcas, pca_idx, channel, "NEUTRAL", PWM_NEUTRAL)

    # ---- Step 2: first limit ----
    print(f"\n--- {name} -- LIMIT 1 ---")
    print("Move to the first useful physical limit (without forcing!).")
    print("Stop before the servo strains or forces.")
    input("Press Enter...")
    limit_a = interactive_adjust(pcas, pca_idx, channel, "LIMIT 1", mid)

    # Back to neutral between the two
    set_pwm(pcas, pca_idx, channel, mid)
    time.sleep(0.4)

    # ---- Step 3: second limit ----
    print(f"\n--- {name} -- LIMIT 2 ---")
    print("Now move to the other side, to the limit.")
    input("Press Enter...")
    limit_b = interactive_adjust(pcas, pca_idx, channel, "LIMIT 2", mid)

    # ---- min/max deduction ----
    # The script figures out on its own which limit is min and which is max
    pwm_min = min(limit_a, limit_b)
    pwm_max = max(limit_a, limit_b)

    # Back to neutral
    set_pwm(pcas, pca_idx, channel, mid)

    # ---- Summary ----
    print(f"\n--- {name} -- SUMMARY ---")
    print(f"  mid = {mid}")
    print(f"  min = {pwm_min}  (low limit, deduced automatically)")
    print(f"  max = {pwm_max}  (high limit, deduced automatically)")
    print(f"  inverted = from current config (verify by testing)")

    confirm = input("\nConfirm? (o = yes / n = no) : ").strip().lower()
    if not confirm.startswith('o') and confirm != '':
        print("Calibration cancelled.")
        return None

    return { "name": name, "min": pwm_min, "mid": mid, "max": pwm_max }


def update_config(cal):
    """Updates the matching line in config.py."""
    name = cal["name"]

    # Get the current inverted flag from config
    from config import SERVO_CALIBRATION
    current = SERVO_CALIBRATION.get(name, {})
    inverted = current.get("inverted", False)

    new_line = (
        f'    "{name}":  '
        f'{{"min": {cal["min"]}, "mid": {cal["mid"]}, '
        f'"max": {cal["max"]}, "inverted": {inverted}}},'
    )

    with open(CONFIG_PATH, 'r') as f:
        content = f.read()

    pattern = re.compile(
        rf'^\s*"{re.escape(name)}":\s*\{{[^}}]*\}},?\s*$',
        re.MULTILINE
    )

    if pattern.search(content):
        new_content = pattern.sub(new_line, content)
        with open(CONFIG_PATH, 'w') as f:
            f.write(new_content)
        print(f"\nconfig.py updated for {name}")
        print(f"   {new_line.strip()}")
    else:
        print(f"\nWarning: entry not found in config.py for {name}")
        print(f"   Add manually: {new_line}")


def main():
    print("=" * 55)
    print("  HEXAPOD -- PHYSICAL LIMITS CALIBRATION")
    print("=" * 55)
    print()
    print("Principle: neutral -> limit A -> limit B")
    print("The script deduces min/max automatically.")
    print()

    pcas = init_pcas()
    if not any(pcas):
        print("No PCA9685 detected.")
        return

    while True:
        result = calibrate_one(pcas)
        if result:
            update_config(result)

        again = input("\nCalibrate another servo? (o = yes / n = no) : ").strip().lower()
        if not again.startswith('o'):
            break

    # Clean shutdown
    print("\nDisabling servos...")
    for pca in pcas:
        if pca:
            for ch in range(16):
                pca.channels[ch].duty_cycle = 0
    print("Done.")


if __name__ == "__main__":
    main()
