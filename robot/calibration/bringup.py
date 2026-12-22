#!/usr/bin/env python3
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
bringup.py -- first power-up of a new body, step by step.

Before any assembly, horns NOT fixed:

  0) bringup.py check [--legs L1,R1] [--joint femur]
     One servo at a time: center, +10 deg, -10 deg, center, then released.
     Enter = next, r = play again, n = no answer (or ANOTHER servo moved).

Then, in this order, the ROBOT ON A STAND, LEGS IN THE AIR:

  1) bringup.py center [--joint coxa|femur|tibia]
     Sends 0 deg (electrical center, trims ignored) to the chosen servos (all 18
     by default), the others stay released. Now mount each horn in the
     REFERENCE POSE:
        coxa : in line with its hip (square to the edge of the body);
        femur: horizontal;
        tibia: blade square (90 deg) to the femur.
     Only tighten the horn screws after this.

  2) bringup.py directions [--legs L1,R1]
     Each joint makes +10 deg from the reference pose, the script says what you
     SHOULD see and asks if you did. Wrong directions are listed, then fixed in
     config.SERVO_DIR if you agree. Never flip a direction without seeing it.

     Then trim the servos: calibration/trim_servo.py

  3) bringup.py limits [--legs L1] [--joint femur] [--manual]
     Checks the joint limits (REFERENCE_LIMITS + the trim of each servo), one
     servo at a time, slowly, stopping LIMIT_MARGIN_DEG before each one. Enter
     while it moves = STOP and back to the center. Meanwhile the other joints
     are centered, except the tibia of the leg, folded by FEMUR_TEST_FOLD_DEG
     during the femur test (otherwise the foot hits the ground).
     By default: coxa on L1 (corner) and L2 (middle, two neighbors), femur and
     tibia on L1 only: the parts are the same, the right ones mirrored. If
     nothing touched, offers to write the limits of the six legs, each with its
     own trim, in config.SERVO_LIMITS_DEG.
     --manual: you push the joint yourself to the limit you want.

  4) bringup.py stand
     Stands up then lies down (startup.py, slowed down), one step per Enter.
     First on the stand, legs in the air, then on the ground. Ctrl+C releases
     everything (on the ground, the body drops).

Expected motion for +10 deg (same convention on the six legs, see fk.py):
   coxa  + : seen from above, COUNTERCLOCKWISE -> left leg toward the REAR,
             right leg toward the FRONT;
   femur + : the knee goes UP;
   tibia + : the knee bends, the foot comes CLOSER to the body.
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

LEGS = ["L1", "L2", "L3", "R1", "R2", "R3"]
JOINTS = ["coxa", "femur", "tibia"]
STEP_DEG = 10.0

# Limits from the reference pose (trim not included), see config.SERVO_LIMITS_DEG
REFERENCE_LIMITS = {"coxa": (-70.0, 70.0), "femur": (-70.0, 100.0), "tibia": (-116.0, 87.0)}
LIMIT_MARGIN_DEG = 5.0       # the sweep stops before the limit
FEMUR_TEST_FOLD_DEG = 30.0
SWEEP_DEG_S = 15.0
RETURN_DEG_S = 30.0
ELEC_MAX_DEG = 126.0         # DS3218MG travel in the firmware, trim included
LIMIT_TEST_LEGS = {"coxa": ["L1", "L2"], "femur": ["L1"], "tibia": ["L1"]}
TICK_S = 0.02


def expected_motion(leg, joint):
    if joint == "coxa":
        return "the leg turns toward the REAR" if leg.startswith("L") else "the leg turns toward the FRONT"
    if joint == "femur":
        return "the knee goes UP"
    return "the foot comes CLOSER to the body (the knee bends)"


def cmd_center(drv, joints):
    print("Servos to center (0 deg):", ", ".join(joints), "-- the others stay released.")
    input("Robot on its stand, legs free? Enter to send: ")
    for leg in LEGS:
        drv.relax_leg(leg)
    for leg in LEGS:
        for j in joints:
            drv.angles[drv.idx[f"{leg}_{j}"]] = 0.0
    drv.commit()
    print("Sent. Mount the horns in the reference pose (see the top of this file).")
    input("Enter when the mounting is done, to release everything: ")
    drv.relax()


def cmd_check(drv, legs, joints=JOINTS):
    idx = drv.idx

    def go(name, deg, wait):
        drv.angles[idx[name]] = deg
        drv.commit()
        time.sleep(wait)

    names = [f"{leg}_{j}" for leg in legs for j in joints]
    print(f"Testing {len(names)} servos, one by one: center, +{STEP_DEG:.0f} deg, -{STEP_DEG:.0f} deg, center.")
    input("Horns NOT fixed? Enter to start: ")
    for leg in LEGS:
        drv.relax_leg(leg)
    drv.commit()
    bad = []
    for n, name in enumerate(names, 1):
        leg = name.split("_")[0]
        while True:
            go(name, 0.0, 1.0)
            for deg in (STEP_DEG, -STEP_DEG, 0.0):
                go(name, deg, 0.7)
            ans = input(f"[{n}/{len(names)}] {name:9}: Enter = OK, next / r = again / n = not good: ").strip().lower()
            if ans != "r":
                break
        if ans == "n":
            bad.append(name)
        drv.relax_leg(leg)
        drv.commit()
    drv.relax()
    print("To check (wiring, connector, channel): " + ", ".join(bad) if bad else "All the tested servos answer.")


def enter_pressed():
    import select
    if select.select([sys.stdin], [], [], 0)[0]:
        sys.stdin.readline()
        return True
    return False


def cmd_limits(drv, legs, joints=JOINTS, stop=enter_pressed, sleep=time.sleep, path=None, manual=False):
    from config import SERVO_TRIM_DEG as trim, SERVO_LIMITS_DEG
    from config_edit import set_entry, PAIR, CONFIG_PATH
    ref = {f"{leg}_{j}": 0.0 for leg in LEGS for j in JOINTS}   # degrees from the reference pose

    def send():
        for name, a in ref.items():
            drv.angles[drv.idx[name]] = a + trim[name]
        drv.commit()

    def ramp(name, target, speed, stoppable=False):
        """True if arrived, False if stopped with Enter."""
        step = speed * TICK_S
        while abs(target - ref[name]) > 1e-6:
            if stoppable and stop():
                return False
            d = target - ref[name]
            ref[name] += max(-step, min(step, d))
            send()
            sleep(TICK_S)
        return True

    def sweep(name, target):
        """None if nothing touched, otherwise the angle (from the reference) at the STOP."""
        while True:
            input(f"  {name} to {target:+.0f} deg: Enter to start (then Enter = STOP) ")
            done = ramp(name, target, SWEEP_DEG_S, stoppable=True)
            at = ref[name]
            if done:
                ans = input("    Arrived. Enter = nothing touched / n = it touches / r = again: ").strip().lower()
            ramp(name, 0.0, RETURN_DEG_S)
            if not done:
                print(f"    STOP at {at:+.0f} deg, back to the center.")
                ans = input("    n = it touched / r = again: ").strip().lower()
                if ans != "r":
                    return at
            elif ans != "r":
                return at if ans == "n" else None

    def jog(name, side):
        """Pushed by hand. Returns the accepted angle (from the reference), or the current limit if skipped."""
        leg, j = name.split("_")
        now = SERVO_LIMITS_DEG[name][side > 0] - trim[name]
        cap = ELEC_MAX_DEG - max(abs(trim[f"{l}_{j}"]) for l in LEGS)   # reachable on the six legs
        way = {"coxa": ("negative", "positive"), "femur": ("DOWN", "UP"),
               "tibia": ("OPEN (foot outward)", "FOLDED (foot toward the body)")}[j][side > 0]
        print(f"\n--- {name} {way}: current limit {now:+.0f} deg, push in the {'+' if side > 0 else '-'} direction ---")
        print("  +/- 1 deg   ++/-- 5 deg   <number> goes to that angle   ok = keep   s = skip (current limit)")
        if j == "femur":
            print("  t<number> = bend the tibia (e.g. t60)")
        try:
            while True:
                cmd = input(f"  > {ref[name]:+.0f} deg: ").strip().lower()
                if cmd == "s":
                    return now
                if cmd == "ok":
                    if ref[name] * side > 0:
                        return ref[name]
                    print("  Wrong side for this limit, go on or 's'.")
                    continue
                target, a = name, None
                if cmd in ("+", "-", "++", "--"):
                    a = ref[name] + (1 if cmd[0] == "+" else -1) * (5 if len(cmd) == 2 else 1)
                else:
                    if j == "femur" and cmd.startswith("t"):
                        target, cmd = f"{leg}_tibia", cmd[1:]
                    try:
                        a = float(cmd)
                    except ValueError:
                        pass
                if a is None or not -180 <= a <= 180:   # refuses nan too
                    print("  ⚠️  Unknown command")
                    continue
                if abs(a) > cap:
                    a = cap if a > 0 else -cap
                    print(f"  End of the electrical travel: {a:+.0f} deg")
                ramp(target, a, RETURN_DEG_S)
        finally:
            if sys.exc_info()[0] is None:
                ramp(name, 0.0, RETURN_DEG_S)

    print("The 18 servos go to the reference pose (femurs horizontal, tibias square).")
    print("Clearance: about 17 cm under the hips, and nothing under the body within 8 cm of the hips")
    print("(the feet pass there). During a sweep: Enter = STOP, Ctrl+C = release everything.")
    input("Robot on its stand, legs free? Enter to send: ")
    send()
    sleep(1.0)
    bounds = dict(REFERENCE_LIMITS)
    ok, touched = [], []   # ok: joints without any contact
    for j in JOINTS:
        if j not in joints:
            continue
        print(f"\n=== {j.upper()} ===")
        before = len(touched)
        jogged = []
        for leg in legs or LIMIT_TEST_LEGS[j]:
            name, tib = f"{leg}_{j}", f"{leg}_tibia"
            if j == "femur":
                ramp(tib, FEMUR_TEST_FOLD_DEG, RETURN_DEG_S)
            lo, hi = REFERENCE_LIMITS[j]
            if manual:
                hits = []
                up = jog(name, +1)
                if j == "femur":
                    ramp(tib, FEMUR_TEST_FOLD_DEG, RETURN_DEG_S)
                jogged.append((jog(name, -1), up))
            else:
                hits = [a for a in (sweep(name, hi - LIMIT_MARGIN_DEG), sweep(name, lo + LIMIT_MARGIN_DEG))
                        if a is not None]
            if j == "femur":
                ramp(tib, 0.0, RETURN_DEG_S)
            if hits:
                touched.append(f"{name} at " + " and ".join(f"{a:+.0f} deg" for a in hits))
        if jogged:   # several legs: the most restrictive
            bounds[j] = (max(b[0] for b in jogged), min(b[1] for b in jogged))
        if len(touched) == before:
            ok.append(j)
    drv.relax()
    if touched:
        print("\nSomething touches (angle from the reference, limits of that joint NOT written):\n  "
              + "\n  ".join(touched))
    for j in ok:
        print(f"  {j}: {bounds[j][0]:+.0f} to {bounds[j][1]:+.0f} deg from the reference")
    if ok and input(f"\nNo contact: {', '.join(ok)}. Write these limits (+ trim) for the six legs "
                    "in config.py? (y/n) ").strip().lower() == "y":
        for name in [f"{leg}_{j}" for leg in LEGS for j in ok]:
            lo, hi = bounds[name.split("_")[1]]
            set_entry("SERVO_LIMITS_DEG", name, PAIR, f"({lo + trim[name]:.1f}, {hi + trim[name]:.1f})",
                      path=path or CONFIG_PATH)
        print("Written. If a trim changes later, run 'limits' again.")


STAND_LIFT_S = 4.0   # slowed down (1.5 s in normal use)


def cmd_stand(drv):
    import startup
    print("Body on the ground (or on the stand), legs spread outward by hand.")
    input("Enter to STAND UP (the legs first join the ground pose, all at once): ")
    startup.stand_up(drv, lift_s=STAND_LIFT_S)
    print("Standing.")
    input("Enter to LIE DOWN (then released): ")
    startup.sit_down(drv, lower_s=STAND_LIFT_S)
    print("Lying down, everything is released.")


def write_dir(name, value, path=None):
    from config_edit import set_entry, CONFIG_PATH
    set_entry("SERVO_DIR", name, r"-?1\b", str(value), path=path or CONFIG_PATH)


def cmd_directions(drv, legs):
    from config import SERVO_DIR
    print(f"Direction test: +{STEP_DEG:.0f} deg per joint, one leg at a time.")
    input("Robot on its stand, legs IN THE AIR? Enter to start: ")
    wrong = []
    for leg in legs:
        for lab in LEGS:
            drv.relax_leg(lab)
        drv.set_leg_angles(leg, 0.0, 0.0, 0.0)
        drv.commit()
        time.sleep(1.0)
        for k, joint in enumerate(JOINTS):
            pose = [0.0, 0.0, 0.0]
            pose[k] = STEP_DEG
            drv.set_leg_angles(leg, *pose)
            drv.commit()
            ans = input(f"{leg} {joint:5}: expected -> {expected_motion(leg, joint)}. Seen? (y/n/r=again) ").strip().lower()
            while ans == "r":
                drv.set_leg_angles(leg, 0.0, 0.0, 0.0)
                drv.commit()
                time.sleep(0.8)
                drv.set_leg_angles(leg, *pose)
                drv.commit()
                ans = input("   seen? (y/n/r) ").strip().lower()
            if ans == "n":
                wrong.append(f"{leg}_{joint}")
            drv.set_leg_angles(leg, 0.0, 0.0, 0.0)
            drv.commit()
            time.sleep(0.8)
        drv.relax_leg(leg)
        drv.commit()
    drv.relax()
    if not wrong:
        print("All the tested directions are right, SERVO_DIR unchanged.")
        return
    print("Wrong directions:", ", ".join(wrong))
    if input("Flip these entries in config.SERVO_DIR? (y/n) ").strip().lower() == "y":
        for name in wrong:
            write_dir(name, -SERVO_DIR[name])
        print("Run 'directions' again on these legs to check.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mock", action="store_true", help="nothing is sent (try the script)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("center")
    c.add_argument("--joint", choices=JOINTS, action="append")
    for name, legs in (("check", ",".join(LEGS)), ("limits", "")):   # limits: empty = LIMIT_TEST_LEGS
        k = sub.add_parser(name)
        k.add_argument("--legs", default=legs)
        k.add_argument("--joint", choices=JOINTS, action="append")
        if name == "limits":
            k.add_argument("--manual", action="store_true")
    sub.add_parser("stand")
    d = sub.add_parser("directions")
    d.add_argument("--legs", default=",".join(LEGS))
    args = ap.parse_args()

    from serial_driver import SerialServoDriver
    drv = SerialServoDriver(mock=args.mock)
    try:
        if args.cmd == "center":
            cmd_center(drv, args.joint or JOINTS)
        elif args.cmd == "stand":
            cmd_stand(drv)
        else:
            legs = [l.strip().upper() for l in args.legs.split(",") if l.strip()]
            bad = [l for l in legs if l not in LEGS]
            if bad:
                sys.exit(f"unknown leg(s): {bad}")
            if args.cmd == "check":
                cmd_check(drv, legs, args.joint or JOINTS)
            elif args.cmd == "limits":
                cmd_limits(drv, legs, args.joint or JOINTS, manual=args.manual)
            else:
                cmd_directions(drv, legs)
    except KeyboardInterrupt:
        print("\nInterrupted, everything is released.")
        drv.relax()


if __name__ == "__main__":
    main()
