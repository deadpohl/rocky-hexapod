#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
measure_joint_limits.py -- Measures the REAL joint limits (coxa forward/back,
femur up/down, tibia up/down) on the 6 legs, and writes the ABSOLUTE bounds
(final wire degrees, after REST+TRIM) into config.py::SERVO_LIMITS_DEG.

The previous version stored ranges RELATIVE to rest (COXA_LIMITS_CORNER/MID,
FEMUR_LIMITS, TIBIA_LIMITS + COXA_REF for mirroring). Problem: those ranges
became wrong as soon as REST_*_DEG or SERVO_TRIM_DEG changed afterwards
(nothing re-anchored them). Fix: absolute bounds per servo, applied after
REST+TRIM in ik.py, no longer depend on anything but the angle actually sent.

Principle (coxa): each servo has a slightly different mechanical play, so
the 6 legs are measured INDIVIDUALLY and the absolute bound of each is
written directly (no more family/sign grouping, each leg has its own
numbers).

Principle (femur/tibia): identical on the 6 legs (no mirroring, mechanical
play considered negligible leg to leg), so the safe relative WIDTH is
measured on a SINGLE reference leg (L1, `FEMUR_TIBIA_REF_LEG`), then that
width is projected onto the absolute center (rest + OWN trim) of each of the
6 legs: a few relative-angle calculations, nothing complicated, but they
give potentially different absolute bounds per leg (each with its own trim).

This script really pushes the servos toward their mechanical bound: stop
('s' to skip, '--' to back off) at the first sign of forcing or grinding,
never push until the servo forces hard.

Prerequisite: the per-servo mechanical trim (trim_servo.py) must already be
set, otherwise the limits measured here would be thrown off by a bad zero.
If you adjust a trim AFTER measuring the limits, rerun this script for that
servo(s): otherwise the saved absolute bounds no longer match the new trim
(the same trap that motivated this fix).

Goes through the real path (SerialServoDriver -> ESP32).

Usage:
    python3 measure_joint_limits.py
"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import os
import re
import sys
import time

from trim_servo import send_all, LEGS
from serial_driver import SerialServoDriver
from config import (
    SERVO_TRIM_DEG, REST_COXA_DEG, REST_FEMUR_DEG, REST_TIBIA_DEG,
)

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT   = os.path.dirname(SCRIPT_DIR)
CONFIG_PATH = os.path.join(REPO_ROOT, 'config.py')

SAFETY_MARGIN_DEG = 0.0   # Removed: the real safety is where the user stops
# during the measurement (first sign of forcing/grinding), not an arbitrary
# margin subtracted afterwards. The measured value is saved as-is. Same
# reason the MEASURE_MAX_ABS ceiling was removed.

REST_BY_JOINT = {"coxa": REST_COXA_DEG, "femur": REST_FEMUR_DEG, "tibia": REST_TIBIA_DEG}
FEMUR_TIBIA_REF_LEG = "L1"   # femur/tibia measured on this single leg (see run_femur_tibia)

# No direction prediction ("+ = forward"): it depends on the per-servo
# inverted flag (and the coxa mirroring), a purely geometric prediction can
# be wrong in practice. The GOAL to reach is given instead, the user watches
# the real movement and picks +/- themselves.
GOAL_LABELS = {
    "coxa":  ("move the foot forward to the MAX (to the bound, without forcing)",
              "move the foot backward to the MAX (to the bound, without forcing)"),
    "femur": ("raise the femur to the MAX (to the bound, without forcing)",
              "lower the femur to the MAX (to the bound, without forcing)"),
    "tibia": ("raise the tibia to the MAX (to the bound, without forcing)",
              "lower the tibia to the MAX (to the bound, without forcing)"),
}


def measure_one_extreme(drv, trims, joint, leg, goal, relax=None):
    """Interactive sweep toward ONE mechanical bound. Does not permanently
    change this servo's trim: restored after the measurement. `relax`: see
    send_all(), keeps a neighboring joint without torque for the whole sweep."""
    name = f"{leg}_{joint}"
    saved_trim = trims[name]

    print(f"\n--- {name}: goal -> {goal} ---")
    print("  '+'/'++' (+1°/+5°)  '-'/'--' (-1°/-5°): watch the real movement, use whichever works.")
    print("  'ok' (confirm the current position)  's' (skip)")

    def push(v):
        trims[name] = v
        send_all(drv, trims, relax=relax)
        return v

    cur = push(saved_trim)
    result = None
    while True:
        cmd = input(f"  > {trims[name]:+.1f}° : ").strip().lower()
        if cmd in ('ok', 'o'):
            result = trims[name]
            break
        if cmd == 's':
            break
        if cmd == '+':   cur = push(cur + 1); continue
        if cmd == '++':  cur = push(cur + 5); continue
        if cmd == '-':   cur = push(cur - 1); continue
        if cmd == '--':  cur = push(cur - 5); continue
        try:
            cur = push(float(cmd))
        except ValueError:
            print("  Unknown command")

    trims[name] = saved_trim   # restore the trim (not changed by this measurement)
    send_all(drv, trims, relax=relax)
    return result


def measure_leg_joint(drv, trims, joint, leg, relax=None):
    """Measures the TWO raw bounds (lo, hi) of one joint, one leg. These
    values are relative to the swept trim (so to this servo's CURRENT
    trim): projected to absolute by the caller."""
    goal_a, goal_b = GOAL_LABELS[joint]
    a = measure_one_extreme(drv, trims, joint, leg, goal_a, relax=relax)
    b = measure_one_extreme(drv, trims, joint, leg, goal_b, relax=relax)
    vals = [v for v in (a, b) if v is not None]
    if len(vals) < 2:
        return None
    return (min(vals), max(vals))


def save_limit(name, lo, hi):
    """Updates the `name` entry INSIDE THE SERVO_LIMITS_DEG BLOCK of config.py.

    Bug fixed here: the previous regex searched for '"{name}": (x, y)'
    across the WHOLE file, and SERVO_MAP (the PCA9685 mapping, which also
    has 2-value tuples, e.g. "R2_coxa": (0, 0)) appears BEFORE
    SERVO_LIMITS_DEG, so the measurements were overwriting the PCA9685
    mapping instead of SERVO_LIMITS_DEG. Fix: the substitution is now
    restricted to the SERVO_LIMITS_DEG block only."""
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        content = f.read()

    block_start = content.index("SERVO_LIMITS_DEG = {")
    block_end = content.index("\n}", block_start) + len("\n}")

    pattern = re.compile(rf'"{re.escape(name)}":\s*\([-+]?\d+\.?\d*,\s*[-+]?\d+\.?\d*\)')
    new_block, n = pattern.subn(
        f'"{name}": ({lo:.2f}, {hi:.2f})', content[block_start:block_end], count=1)

    if n == 0:
        print(f"Warning: entry not found in SERVO_LIMITS_DEG for \"{name}\" (nothing written).")
        return
    new_content = content[:block_start] + new_block + content[block_end:]
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        f.write(new_content)
    print(f"config.py updated: SERVO_LIMITS_DEG[\"{name}\"] = ({lo:.2f}, {hi:.2f})")


def run_coxa(drv, trims):
    """Measures the ABSOLUTE coxa bounds, leg by leg: each has its own
    bounds, no more need to group by family/sign (see the module docstring
    for the history of the fix above)."""
    for leg in LEGS:
        raw = measure_leg_joint(drv, trims, "coxa", leg)
        if raw is None:
            print(f"  (skipped: {leg}_coxa)")
            continue
        lo, hi = raw
        safe_lo = REST_COXA_DEG + lo + SAFETY_MARGIN_DEG
        safe_hi = REST_COXA_DEG + hi - SAFETY_MARGIN_DEG
        print(f"  {leg}_coxa raw={tuple(round(v, 1) for v in raw)} (relative to the swept trim) "
              f"-> safe absolute = ({safe_lo:.1f}, {safe_hi:.1f})")
        confirm = input(f"Write SERVO_LIMITS_DEG[\"{leg}_coxa\"] = ({safe_lo:.1f}, {safe_hi:.1f})? (o = yes / n = no) : ").strip().lower()
        if confirm.startswith('o'):
            save_limit(f"{leg}_coxa", safe_lo, safe_hi)


def relax_neighbor_for_sweep(drv, trims, name):
    """Temporarily repositions `name` (NOT saved) so it no longer
    mechanically blocks the joint currently being measured, e.g. a folded
    tibia blocking the femur's low bound. Relaxed (SENTINEL_DEG, see
    send_all(relax=...)) instead of being driven electrically: the user
    moves it out of the way BY HAND, simpler than driving it with +/-.
    Stays relaxed for the WHOLE measurement of the neighboring joint
    (relax= passed down to measure_leg_joint), not just for this prompt."""
    print(f"\n--- {name} relaxed (no torque) while the neighboring joint is measured ---")
    print("  Move it BY HAND if needed so it does not block the sweep.")
    send_all(drv, trims, relax=name)
    input("  Press Enter when ready...")


def run_femur_tibia(drv, trims, joint):
    """Femur/tibia: identical on the 6 legs (no mirroring), so the safe
    relative width is measured on a single reference leg (L1), then
    projected onto the absolute center (rest + OWN trim) of each of the 6
    legs. Measuring all 6 legs at their bound was too laborious for the
    precision gained; projecting by calculation is enough."""
    neighbor = None
    if joint == "femur":
        neighbor = f"{FEMUR_TIBIA_REF_LEG}_tibia"
        relax_neighbor_for_sweep(drv, trims, neighbor)

    raw = measure_leg_joint(drv, trims, joint, FEMUR_TIBIA_REF_LEG, relax=neighbor)

    if neighbor is not None:
        send_all(drv, trims)   # re-engages the neighbor's torque (trims[] never modified, just relaxed)

    if raw is None:
        print(f"\nMeasurement cancelled for {joint}, SERVO_LIMITS_DEG unchanged.")
        return
    print(f"  {FEMUR_TIBIA_REF_LEG}_{joint} raw = {tuple(round(v, 1) for v in raw)} "
          f"(ABSOLUTE trim values reached on {FEMUR_TIBIA_REF_LEG} during the sweep)")

    # Bug fixed here: `raw` holds the ABSOLUTE trim values reached during
    # the sweep (measure_one_extreme starts from `saved_trim`, the
    # reference leg's usual trim, then assigns absolute values). Before
    # this fix, the code reused `raw` directly as "width relative to the
    # center", when the reference leg's usual trim must first be
    # subtracted to get that width: otherwise every projected bound is
    # shifted by a constant equal to that reference trim (e.g. -21 deg on
    # the tibia, -25 deg on the femur: bounds far too conservative
    # compared to what was actually tested).
    ref_trim = trims[f"{FEMUR_TIBIA_REF_LEG}_{joint}"]
    rel_lo = (raw[0] - ref_trim) + SAFETY_MARGIN_DEG
    rel_hi = (raw[1] - ref_trim) - SAFETY_MARGIN_DEG
    print(f"\n{joint}: safe relative width (margin {SAFETY_MARGIN_DEG}°) = ({rel_lo:.1f}, {rel_hi:.1f})")

    rest = REST_BY_JOINT[joint]
    print(f"\nAbsolute bounds per leg (rest {rest:.1f}° + own trim + width above):")
    proposals = {}
    for leg in LEGS:
        center = rest + trims[f"{leg}_{joint}"]
        abs_lo = center + rel_lo
        abs_hi = center + rel_hi
        proposals[leg] = (abs_lo, abs_hi)
        print(f"  {leg}_{joint} : ({abs_lo:.1f}, {abs_hi:.1f})")

    confirm = input(f"Write these {len(proposals)} bounds into SERVO_LIMITS_DEG? (o = yes / n = no) : ").strip().lower()
    if confirm.startswith('o'):
        for leg, (abs_lo, abs_hi) in proposals.items():
            save_limit(f"{leg}_{joint}", abs_lo, abs_hi)


def main():
    # Optional arguments: which joints to redo (default: all). Lets you
    # resume without repeating what is already done, e.g.:
    #   python3 measure_joint_limits.py femur tibia    -> skips coxa
    #   python3 measure_joint_limits.py coxa           -> coxa only
    requested = set(sys.argv[1:]) or {"coxa", "femur", "tibia"}
    unknown = requested - {"coxa", "femur", "tibia"}
    if unknown:
        print(f"Warning: unknown argument(s): {unknown}. Valid choices: coxa, femur, tibia.")
        return

    print("=" * 55)
    print("  HEXAPOD -- REAL JOINT LIMITS (coxa / femur / tibia)")
    print(f"  Joints to measure this time: {', '.join(sorted(requested))}")
    print("=" * 55)
    print("\nWarning: all 18 servos will first move to their current REST + trim")
    print("   position. Check that every leg can move without hitting anything.")
    print("Warning: this script pushes toward the REAL mechanical bound: stop at")
    print("   the first sign of forcing/grinding, never past that.")
    input("\nPress Enter to continue...")

    trims = dict(SERVO_TRIM_DEG)
    drv = SerialServoDriver()
    send_all(drv, trims)
    time.sleep(0.3)

    try:
        if "coxa" in requested:
            print(f"\n{'=' * 55}\n  COXA (forward/back)\n{'=' * 55}")
            run_coxa(drv, trims)

        for joint in ("femur", "tibia"):
            if joint in requested:
                print(f"\n{'=' * 55}\n  {joint.upper()} (up/down)\n{'=' * 55}")
                run_femur_tibia(drv, trims, joint)
    finally:
        print("\nRelaxing...")
        drv.relax()
        print("Done.")


if __name__ == "__main__":
    main()
