# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
run_pybullet.py -- PHYSICAL simulation of the hexapod (gravity, contacts, torques).

Run from the repo root:
  python sim/physics/run_pybullet.py                -> holds the IK rest pose
  python sim/physics/run_pybullet.py --pose neutral -> neutral, femur flat/tibia vertical
  python sim/physics/run_pybullet.py --pose "-6 -5.2 7.1 ... (18 wire angles)"
  python sim/physics/run_pybullet.py --gait tripod --step 40 --speed 1
  python sim/physics/run_pybullet.py --test          -> smoke test, no window

The angles are the same "wire degrees" as the real robot's S frames (export
from the web simulator can be pasted here). The engine simulates: the body
tilts/falls if the pose is unstable, the servos saturate at about 1.75 N.m.
"""

import argparse
import os
import random
import sys
import time
from math import radians, degrees, pi

if sys.platform == "win32":
    # PyBullet renders its debug text (Params panel) through a legacy OpenGL
    # renderer sensitive to Windows DPI scaling: without this, the first
    # character of every label is truncated regardless of the system display
    # zoom. SetProcessDpiAwarenessContext(1) (system-aware) is not always
    # enough, so the modern PER_MONITOR_AWARE_V2 API (better support for
    # legacy GDI/OpenGL apps) is tried first, falling back to the older API.
    try:
        import ctypes
        ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)  # PER_MONITOR_AWARE_V2
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # fallback: system-aware
        except Exception:
            pass

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "robot"))

import config
from ik import _neutral_offsets, solve_leg, get_rest_foot_position, solve_body_pose
from fk import _wire_to_rel, neutral_wire_angles
from gait import compute_all_foot_positions

URDF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hexapod.urdf")
MAX_TORQUE = 1.75    # N.m (DS3218MG, about 18 kg.cm at 6V). From generic
# datasheet figures, NOT measured on the robot: if the simulated slip looks
# abnormal, measure rather than guess again (a value that is too low produces
# ARTIFICIAL slip).
MAX_VEL = 4.0         # rad/s (about 229 deg/s). DS3218MG datasheet: at most
# 0.26s/60deg at 6V (the servo rail voltage of this robot) = 4.03 rad/s. Same
# note: not measured.
PHYS_HZ = 240
CTRL_HZ = 50
M = 1e-3


def _load_robot(p, pos, useFixedBase=False):
    """Loads the robot with:
    - SELF-COLLISION on (except between a part and its direct neighbor);
    - frictionAnchor on the feet: without it a foot at the limit of its grip
      creeps (4.8 mm in 60 s, robot standing still), which inflates the slip.
    The femur/body pair is EXCLUDED: the real gap with the hip servo is about
    1 mm, no convex approximation respects it (false contacts at rest)."""
    flags = p.URDF_USE_SELF_COLLISION | p.URDF_USE_SELF_COLLISION_EXCLUDE_PARENT
    robot = p.loadURDF(URDF, pos, useFixedBase=useFixedBase, flags=flags)
    for j in range(p.getNumJoints(robot)):
        name = p.getJointInfo(robot, j)[12].decode()
        if name.endswith("_tibia_link"):
            p.changeDynamics(robot, j, frictionAnchor=1)
        if name.endswith("_femur_link"):
            p.setCollisionFilterPair(robot, robot, -1, j, 0)
    return robot


def rest_wire():
    out = []
    for m in config.LEG_MOUNTS:
        label = m[4]
        out.append(config.REST_COXA_DEG + config.SERVO_TRIM_DEG[f"{label}_coxa"])
        out.append(config.REST_FEMUR_DEG + config.SERVO_TRIM_DEG[f"{label}_femur"])
        out.append(config.REST_TIBIA_DEG + config.SERVO_TRIM_DEG[f"{label}_tibia"])
    return out


def wire_to_joints(angles18, body_height):
    """Wire degrees (S-frame order) -> radian targets for the 18 URDF joints."""
    q = []
    for i, m in enumerate(config.LEG_MOUNTS):
        label = m[4]
        c_rel, f_rel, t_rel = _wire_to_rel(
            label, angles18[i*3], angles18[i*3+1], angles18[i*3+2])
        f_neu, t_neu = _neutral_offsets(i, body_height)
        q += [radians(c_rel),
              radians(f_rel + f_neu),
              -radians(t_rel + t_neu)]   # q_tibia = -(inner angle)
    return q


def random_wire_pose():
    """Random wire pose: each joint drawn uniformly within ITS OWN physical
    limits (joint_limits from config.py). Used to simulate "we don't know
    what position the legs were in before the power cut": no assumption of
    a clean/stowed pose."""
    wires = []
    for m in config.LEG_MOUNTS:
        label = m[4]
        for jn, rest_deg in (("coxa", config.REST_COXA_DEG),
                             ("femur", config.REST_FEMUR_DEG),
                             ("tibia", config.REST_TIBIA_DEG)):
            lo, hi = config.joint_limits(label, jn)
            wires.append(random.uniform(lo, hi) + rest_deg + config.SERVO_TRIM_DEG[f"{label}_{jn}"])
    return wires


def boot_test(from_pose="neutral", stagger_ms=120.0, granularity="servo",
              trials=30, seed=None):
    """Compare a STAGGERED boot (servos activated one by one, like the ESP32
    firmware at boot) vs a SIMULTANEOUS boot (all at once): measures the
    body's peak tilt during the transition.

    from_pose="random": instead of assuming a clean "neutral"/"rest" start,
    draws N random starting poses (each joint within its own physical
    limits, independent of the others) and reports the worst case across
    all trials. Addresses the risk that we cannot know what position the
    legs are in before power-on.

    Warning: does NOT validate the electrical current spike (outside
    PyBullet's scope, no current simulation), only the MECHANICAL
    consequence (body jerk/tilt). The electrical inrush remains the real
    risk (as seen in a past hardware incident); this test only checks that
    there is not ALSO a hidden mechanical problem behind it.
    """
    import pybullet as p
    import pybullet_data

    if seed is not None:
        random.seed(seed)

    order = [f"{m[4]}_{jn}" for m in config.LEG_MOUNTS for jn in ("coxa", "femur", "tibia")]
    bh = config.BODY_HEIGHT_DEFAULT
    # The firmware's real target is the REST pose (BOOT_TARGET in
    # esp32_hexapod.ino, coxas centered/femurs-tibias flexed for bh), NOT the
    # raw 0deg wire angle (old behavior, changed because it ignored
    # REST_*_DEG/SERVO_TRIM_DEG).
    target = rest_wire()

    def gen_before():
        if from_pose == "random":
            return random_wire_pose()
        return neutral_wire_angles(bh) if from_pose == "neutral" else rest_wire()

    def run(staggered, before):
        p.connect(p.DIRECT)
        p.setAdditionalSearchPath(pybullet_data.getDataPath())
        p.setGravity(0, 0, -9.81)
        p.loadURDF("plane.urdf")
        robot = _load_robot(p, [0, 0, bh * M + 0.01])
        joints = {}
        for j in range(p.getNumJoints(robot)):
            info = p.getJointInfo(robot, j)
            joints[info[1].decode()] = j
            if info[12].decode().endswith("_tibia_link"):
                p.changeDynamics(robot, j, lateralFriction=1.2,
                                 spinningFriction=0.05, restitution=0.0)
        jidx = [joints[k] for k in order]

        q_before = wire_to_joints(before, bh)
        q_target = wire_to_joints(target, bh)
        for k, ji in enumerate(jidx):
            p.resetJointState(robot, ji, q_before[k])
        p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                    targetPositions=q_before, forces=[MAX_TORQUE] * 18)

        max_tilt = 0.0
        cur_targets = list(q_before)

        def sample():
            nonlocal max_tilt
            _, orn = p.getBasePositionAndOrientation(robot)
            r, pt, _ = p.getEulerFromQuaternion(orn)
            max_tilt = max(max_tilt, abs(degrees(r)), abs(degrees(pt)))

        if staggered:
            # "servo" = 18 steps (1 servo at a time, exact order of the ESP32
            # firmware); "leg" = 6 steps (the 3 joints of a leg together,
            # then the next leg, sequential order L1,L2,L3,R1,R2,R3: a
            # zigzag order alternating sides was tested and rejected, see
            # BOOT_LEG_ORDER below).
            leg_order = [config.LEG_INDEX[l] for l in ("L1", "L2", "L3", "R1", "R2", "R3")]
            groups = [[i] for i in range(18)] if granularity == "servo" \
                else [[i*3, i*3+1, i*3+2] for i in leg_order]
            for grp in groups:
                for i in grp:
                    cur_targets[i] = q_target[i]
                p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                            targetPositions=cur_targets, forces=[MAX_TORQUE] * 18)
                for _ in range(max(1, int(PHYS_HZ * stagger_ms / 1000))):
                    p.stepSimulation(); sample()
        else:
            p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                        targetPositions=q_target, forces=[MAX_TORQUE] * 18)
            for _ in range(max(1, int(PHYS_HZ * (stagger_ms * 18) / 1000))):  # same total duration
                p.stepSimulation(); sample()

        pos, orn = p.getBasePositionAndOrientation(robot)
        h = pos[2] * 1000
        p.disconnect()
        return max_tilt, h

    FALL_TILT = 55.0   # above this, the body is considered fallen/lying down

    if from_pose != "random":
        print(f"Boot sequence test: start={from_pose}, target=wire=0 (mechanical center), "
              f"stagger={stagger_ms:.0f}ms/group, granularity={granularity}")
        before = gen_before()
        tilt_sim, h_sim = run(False, before)
        tilt_stag, h_stag = run(True, before)
        print(f"  Simultaneous (18 at once)      : max tilt={tilt_sim:5.2f}deg  final height={h_sim:6.1f}mm")
        print(f"  Staggered ({granularity}, {stagger_ms:.0f}ms/group): max tilt={tilt_stag:5.2f}deg  final height={h_stag:6.1f}mm")
        if tilt_stag < tilt_sim - 0.1:
            print("  -> staggering is mechanically gentler, as expected.")
        elif abs(tilt_stag - tilt_sim) <= 0.1:
            print("  -> no notable mechanical difference between the two (expected: the real")
            print("     risk was electrical/current, not mechanical; PyBullet does not see it).")
        else:
            print("  -> UNEXPECTED: staggering tilts more than simultaneous, needs investigating.")
        return

    print(f"Boot sequence test: start=RANDOM ({trials} trials, each joint "
          f"independent within its limits), target=wire=0, stagger={stagger_ms:.0f}ms/group, "
          f"granularity={granularity}")
    worst_sim = worst_stag = (0.0, 0.0)
    falls_sim = falls_stag = 0
    for trial in range(trials):
        before = gen_before()
        tilt_sim, h_sim = run(False, before)
        tilt_stag, h_stag = run(True, before)
        if tilt_sim >= FALL_TILT:
            falls_sim += 1
        if tilt_stag >= FALL_TILT:
            falls_stag += 1
        if tilt_sim > worst_sim[0]:
            worst_sim = (tilt_sim, h_sim)
        if tilt_stag > worst_stag[0]:
            worst_stag = (tilt_stag, h_stag)
        print(f"  trial {trial+1:3d}/{trials} : simultaneous={tilt_sim:5.1f}deg/{h_sim:5.0f}mm"
              f"{'  FELL' if tilt_sim >= FALL_TILT else ''}   "
              f"staggered={tilt_stag:5.1f}deg/{h_stag:5.0f}mm{'  FELL' if tilt_stag >= FALL_TILT else ''}")

    print(f"\nWorst case over {trials} trials:")
    print(f"  Simultaneous: max tilt={worst_sim[0]:5.1f}deg  height={worst_sim[1]:6.1f}mm  "
          f"falls={falls_sim}/{trials}")
    print(f"  Staggered   : max tilt={worst_stag[0]:5.1f}deg  height={worst_stag[1]:6.1f}mm  "
          f"falls={falls_stag}/{trials}")
    if falls_sim or falls_stag:
        print("  -> AT LEAST ONE FALL detected from a random starting pose: "
              "booting is not mechanically guaranteed, regardless of leg pose.")
    else:
        print("  -> no fall detected, even from any random starting pose.")


def wires_at_height(bh, reach=None):
    """Wire angles of the 6 legs at rest pose (REST_REACH) for a given body
    height. Also returns whether the IK is out of reach/saturated (useful
    to validate a ground height close to 0)."""
    wires = []
    invalid = clamped = False
    for i in range(6):
        foot = get_rest_foot_position(i, bh, reach)
        r = solve_leg(i, foot, bh)
        invalid = invalid or not r["valid"]
        clamped = clamped or r["clamped"]
        wires += [r["coxa_deg"], r["femur_deg"], r["tibia_deg"]]
    return wires, invalid, clamped


def smart_boot_test(from_pose="random", ground_bh=0.0, stand_ms=1500.0,
                     leg_stagger_ms=120.0, trials=30, seed=None):
    """Alternative boot sequence: instead of staggering the direct move to
    the STANDING pose (BODY_HEIGHT_DEFAULT, see boot_test), first reach a
    neutral pose ON THE GROUND (body_height=ground_bh, feet at REST_REACH)
    leg by leg (BOOT_LEG_ORDER): a low body means little risk of tipping
    even leg by leg. Then, once the 6 legs are in position, the body rises
    SIMULTANEOUSLY to BODY_HEIGHT_DEFAULT: simultaneous is chosen here
    because boot_test() already showed that staggering only helps from an
    already clean/low start, never from a random pose, and the ground pose
    IS that clean start. Reports the max tilt over the 2 phases plus the
    IK's geometric validity at ground_bh."""
    import pybullet as p
    import pybullet_data

    if seed is not None:
        random.seed(seed)

    order = [f"{m[4]}_{jn}" for m in config.LEG_MOUNTS for jn in ("coxa", "femur", "tibia")]
    bh_stand = config.BODY_HEIGHT_DEFAULT
    leg_order = [config.LEG_INDEX[l] for l in ("L1", "L2", "L3", "R1", "R2", "R3")]

    def gen_before():
        if from_pose == "random":
            return random_wire_pose()
        return neutral_wire_angles(bh_stand) if from_pose == "neutral" else rest_wire()

    def run(before):
        p.connect(p.DIRECT)
        p.setAdditionalSearchPath(pybullet_data.getDataPath())
        p.setGravity(0, 0, -9.81)
        p.loadURDF("plane.urdf")
        robot = _load_robot(p, [0, 0, bh_stand * M + 0.01])
        joints = {}
        for j in range(p.getNumJoints(robot)):
            info = p.getJointInfo(robot, j)
            joints[info[1].decode()] = j
            if info[12].decode().endswith("_tibia_link"):
                p.changeDynamics(robot, j, lateralFriction=1.2,
                                 spinningFriction=0.05, restitution=0.0)
        jidx = [joints[k] for k in order]

        q_before = wire_to_joints(before, bh_stand)
        for k, ji in enumerate(jidx):
            p.resetJointState(robot, ji, q_before[k])
        p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                    targetPositions=q_before, forces=[MAX_TORQUE] * 18)

        max_tilt = 0.0
        any_invalid = any_clamped = False

        def sample():
            nonlocal max_tilt
            _, orn = p.getBasePositionAndOrientation(robot)
            r, pt, _ = p.getEulerFromQuaternion(orn)
            max_tilt = max(max_tilt, abs(degrees(r)), abs(degrees(pt)))

        # Phase 1: leg by leg toward the neutral ground pose (ground_bh)
        ground_wires, inv, clp = wires_at_height(ground_bh)
        any_invalid = any_invalid or inv
        any_clamped = any_clamped or clp
        q_ground = wire_to_joints(ground_wires, ground_bh)
        cur = list(q_before)
        for leg_idx in leg_order:
            for j in (leg_idx * 3, leg_idx * 3 + 1, leg_idx * 3 + 2):
                cur[j] = q_ground[j]
            p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                        targetPositions=cur, forces=[MAX_TORQUE] * 18)
            for _ in range(max(1, int(PHYS_HZ * leg_stagger_ms / 1000))):
                p.stepSimulation(); sample()

        # Phase 2: simultaneous rise ground_bh -> bh_stand (all 6 legs
        # together at each control step): fine here since the start is
        # already clean.
        n_ramp = max(1, int(PHYS_HZ * stand_ms / 1000))
        ctrl_every = max(1, PHYS_HZ // CTRL_HZ)
        for step in range(n_ramp):
            if step % ctrl_every == 0:
                t = step / (n_ramp - 1) if n_ramp > 1 else 1.0
                bh_now = ground_bh + (bh_stand - ground_bh) * t
                wires_now, inv, clp = wires_at_height(bh_now)
                any_invalid = any_invalid or inv
                any_clamped = any_clamped or clp
                p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                            targetPositions=wire_to_joints(wires_now, bh_now),
                                            forces=[MAX_TORQUE] * 18)
            p.stepSimulation(); sample()

        pos, _ = p.getBasePositionAndOrientation(robot)
        h = pos[2] * 1000
        p.disconnect()
        return max_tilt, h, any_invalid, any_clamped

    FALL_TILT = 55.0
    print(f"Ground-then-rise sequence: start={from_pose}, ground_bh={ground_bh:.0f}mm, "
          f"{leg_stagger_ms:.0f}ms/leg on the ground, simultaneous rise over {stand_ms:.0f}ms "
          f"up to {bh_stand:.0f}mm")

    if from_pose != "random":
        before = gen_before()
        tilt, h, inv, clp = run(before)
        print(f"  Max tilt={tilt:5.2f}deg  final height={h:6.1f}mm"
              + ("  -> IK OUT OF REACH at ground_bh" if inv else "")
              + ("  -> IK SATURATED (clamp) at ground_bh" if clp else ""))
        return

    worst = (0.0, 0.0)
    falls = 0
    any_invalid_ever = any_clamped_ever = False
    for trial in range(trials):
        before = gen_before()
        tilt, h, inv, clp = run(before)
        any_invalid_ever = any_invalid_ever or inv
        any_clamped_ever = any_clamped_ever or clp
        if tilt >= FALL_TILT:
            falls += 1
        if tilt > worst[0]:
            worst = (tilt, h)
        print(f"  trial {trial+1:3d}/{trials} : tilt={tilt:5.1f}deg  height={h:5.0f}mm"
              + ("  FELL" if tilt >= FALL_TILT else ""))

    print(f"\nWorst case over {trials} trials: max tilt={worst[0]:5.1f}deg  "
          f"height={worst[1]:6.1f}mm  falls={falls}/{trials}")
    if any_invalid_ever:
        print("  -> WARNING: at least one IK position geometrically out of reach at ground_bh.")
    if any_clamped_ever:
        print("  -> WARNING: at least one angle saturated (joint limit) at ground_bh.")
    print("  -> AT LEAST ONE FALL detected." if falls else "  -> no fall detected.")


def _pose_wires(pose, bh, reach=None, feet_world=None):
    """solve_body_pose -> (18 wire angles, any_invalid, any_clamped).
    pose = dict dx/dy/dz (mm) + roll/pitch/yaw (degrees).
    feet_world: foot targets to hold (e.g. gait output while walking);
    None = rest positions at bh/reach."""
    res = solve_body_pose(pose.get("dx", 0.0), pose.get("dy", 0.0),
                          pose.get("dz", 0.0), pose.get("roll", 0.0),
                          pose.get("pitch", 0.0), pose.get("yaw", 0.0),
                          body_height=bh, reach=reach, feet_world=feet_world)
    wires, inv, clp = [], False, False
    for r in res:
        wires += [r["coxa_deg"], r["femur_deg"], r["tibia_deg"]]
        inv = inv or not r["valid"]
        clp = clp or r["clamped"]
    return wires, inv, clp


# Search bounds for the pose sweep (search stops beyond this; values
# deliberately beyond what the geometry will allow).
POSE_SWEEP_AXES = [
    # (key, label, step, search bound)
    ("dx",    "dx forward (mm)",  1.0, 120.0),
    ("dy",    "dy up (mm)",       1.0, 120.0),
    ("dz",    "dz left (mm)",     1.0, 120.0),
    ("roll",  "roll (deg)",       0.5, 45.0),
    ("pitch", "pitch (deg)",      0.5, 45.0),
    ("yaw",   "yaw (deg)",        0.5, 60.0),
]


def pose_sweep_test(trials=30, seed=None):
    """Validation of solve_body_pose (6DOF body pose, fixed feet):
      1. neutral round-trip: zero deltas == solve_leg(rest) EXACTLY;
      2. range reachable PER AXIS before a leg clamps (SERVO_LIMITS_DEG) or
         goes out of geometric reach: pure computation sweep, no PyBullet;
      3. IK->FK round-trip (fk.py method, error < 0.01mm) on random
         combined, non-clamped poses;
      4. PyBullet stability (headless, boot_test methodology): from the
         standing pose, ramps to each random pose, measures the gap between
         the COMMANDED roll/pitch and what the chassis actually reaches,
         plus falls.
    Sign note: the URDF world is (X=front, Y=left, Z=up) while the robot
    frame is (X=front, Y=up, Z=left): swapping axes flips the sign of
    rotations, so pybullet must measure roll=-roll_cmd, pitch=-pitch_cmd.
    """
    from fk import fk_leg

    if seed is not None:
        random.seed(seed)
    bh = config.BODY_HEIGHT_DEFAULT

    # -- 1. Exact neutral round-trip -----------------------------------------
    wires0, inv0, clp0 = _pose_wires({}, bh)
    ref = []
    for i in range(6):
        r = solve_leg(i, get_rest_foot_position(i, bh), bh)
        ref += [r["coxa_deg"], r["femur_deg"], r["tibia_deg"]]
    exact = wires0 == ref and not inv0 and not clp0
    print(f"1. Neutral pose (zero deltas) == current rest: "
          f"{'IDENTICAL (exact)' if exact else 'FAILED'}")
    if not exact:
        return

    # -- 2. Range per axis before clamp --------------------------------------
    print(f"\n2. Reachable range PER AXIS (a leg clamps/goes out of reach beyond this):")
    ranges = {}
    for key, label, step, cap in POSE_SWEEP_AXES:
        lims = []
        for sign in (+1, -1):
            v, last_ok = 0.0, 0.0
            while abs(v) <= cap:
                _, inv, clp = _pose_wires({key: v}, bh)
                if inv or clp:
                    break
                last_ok = v
                v += sign * step
            lims.append(last_ok)
        ranges[key] = (lims[1], lims[0])   # (negative, positive)
        print(f"   {label:16s}: {lims[1]:+7.1f} .. {lims[0]:+7.1f}")

    # -- 3. IK->FK round-trip on random combined poses -----------------------
    # Drawn at 60% of the single-axis range (combined poses clamp sooner).
    def rand_pose(scale=0.6):
        return {k: random.uniform(ranges[k][0], ranges[k][1]) * scale
                for k, *_ in POSE_SWEEP_AXES}

    worst_fk = 0.0
    n_ok = n_clamped = 0
    poses_ok = []
    attempts = 0
    while len(poses_ok) < trials and attempts < trials * 20:
        attempts += 1
        pose = rand_pose()
        res = solve_body_pose(pose["dx"], pose["dy"], pose["dz"],
                              pose["roll"], pose["pitch"], pose["yaw"],
                              body_height=bh)
        if any(not r["valid"] or r["clamped"] for r in res):
            n_clamped += 1
            continue
        for i, r in enumerate(res):
            f = fk_leg(i, r["coxa_deg"], r["femur_deg"], r["tibia_deg"], bh)
            tgt = r["joints"]["foot"]
            e = sum((f["foot"][k] - tgt[k]) ** 2 for k in range(3)) ** 0.5
            worst_fk = max(worst_fk, e)
        n_ok += 1
        poses_ok.append(pose)
    print(f"\n3. IK->FK round trip over {n_ok} random combined poses "
          f"(60% of the single-axis range, {n_clamped} clamped ones discarded):")
    print(f"   erreur max = {worst_fk:.6f} mm  "
          f"({'OK' if worst_fk < 0.01 else 'ECHEC'})")

    # -- 4. PyBullet stability ------------------------------------------------
    import pybullet as p
    import pybullet_data

    print(f"\n4. PyBullet stability ({len(poses_ok)} poses, 1s ramp + 0.5s hold "
          f"from the standing pose):")
    order = [f"{m[4]}_{jn}" for m in config.LEG_MOUNTS
             for jn in ("coxa", "femur", "tibia")]
    FALL_TILT = 55.0
    worst_err = 0.0
    falls = 0
    for n, pose in enumerate(poses_ok):
        p.connect(p.DIRECT)
        p.setAdditionalSearchPath(pybullet_data.getDataPath())
        p.setGravity(0, 0, -9.81)
        p.loadURDF("plane.urdf")
        robot = _load_robot(p, [0, 0, bh * M + 0.01])
        joints = {}
        for j in range(p.getNumJoints(robot)):
            info = p.getJointInfo(robot, j)
            joints[info[1].decode()] = j
            if info[12].decode().endswith("_tibia_link"):
                p.changeDynamics(robot, j, lateralFriction=1.2,
                                 spinningFriction=0.05, restitution=0.0)
        jidx = [joints[k] for k in order]

        q0 = wire_to_joints(rest_wire(), bh)
        for k, ji in enumerate(jidx):
            p.resetJointState(robot, ji, q0[k])
        p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                    targetPositions=q0, forces=[MAX_TORQUE] * 18)
        for _ in range(int(PHYS_HZ * 0.5)):      # let the robot settle
            p.stepSimulation()

        max_tilt = 0.0
        ctrl_every = max(1, PHYS_HZ // CTRL_HZ)
        n_ramp = int(PHYS_HZ * 1.0)
        for step in range(n_ramp + int(PHYS_HZ * 0.5)):   # ramp + hold
            if step % ctrl_every == 0:
                t = min(1.0, step / n_ramp) if n_ramp else 1.0
                cur = {k: v * t for k, v in pose.items()}
                wires, _, _ = _pose_wires(cur, bh)
                p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                            targetPositions=wire_to_joints(wires, bh),
                                            forces=[MAX_TORQUE] * 18)
            p.stepSimulation()
            _, orn = p.getBasePositionAndOrientation(robot)
            r, pt, _ = p.getEulerFromQuaternion(orn)
            max_tilt = max(max_tilt, abs(degrees(r)), abs(degrees(pt)))

        _, orn = p.getBasePositionAndOrientation(robot)
        r, pt, _y = p.getEulerFromQuaternion(orn)
        # repo->URDF axis swap => measured rotations have the OPPOSITE sign
        err_r = abs(degrees(r) - (-pose["roll"]))
        err_p = abs(degrees(pt) - (-pose["pitch"]))
        err = max(err_r, err_p)
        worst_err = max(worst_err, err)
        fell = max_tilt >= FALL_TILT
        falls += fell
        print(f"   pose {n+1:2d}/{len(poses_ok)} : cmd roll/pitch="
              f"{pose['roll']:+5.1f}/{pose['pitch']:+5.1f}deg  "
              f"measured={-degrees(r):+5.1f}/{-degrees(pt):+5.1f}deg  "
              f"error={err:4.1f}deg{'  FELL' if fell else ''}")
        p.disconnect()

    print(f"\n   Worst commanded/measured roll-pitch error: {worst_err:.1f} deg  "
          f"falls: {falls}/{len(poses_ok)}")
    if falls:
        print("   -> AT LEAST ONE FALL: reduce the slider ranges / investigate.")
    else:
        print("   -> no fall, the chassis follows the commanded pose.")


def run_emote(emote_path, gui=True, repeat=1):
    """Replay an emote animation (JSON from sim/emote.html) with real PHYSICS.

    Samples the emote via emote_core.sample(), the SAME function as the
    browser preview and the robot player (emote_player.py), so what is
    simulated here == what the robot will play, physics aside. Body height
    is interpolated PER KEYFRAME (sample_body_height) and passed to
    wire_to_joints on every tick (a crouched pose and a standing pose do not
    have the same IK neutral offsets).

    gui=False (--test): plays one cycle headless (DIRECT), reports the max
    tilt and whether the robot fell -> exit code 0/1.
    gui=True: real-time window, loops if emote['loop'], otherwise plays
    'repeat' cycles then holds the final pose until the window is closed."""
    import json as _json
    import pybullet as p
    import pybullet_data
    import emote_core

    with open(emote_path, "r", encoding="utf-8") as f:
        emote = _json.load(f)
    if not emote.get("keyframes"):
        print("Emote has no keyframes."); sys.exit(1)

    default_bh = float(emote.get("body_height", config.BODY_HEIGHT_DEFAULT))
    total_ms = emote_core.total_duration_ms(emote)
    loop = bool(emote.get("loop", False))
    name = emote.get("name", "?")
    first_bh = emote_core.sample_body_height(emote, 0.0) or default_bh

    p.connect(p.DIRECT if not gui else p.GUI)
    p.setAdditionalSearchPath(pybullet_data.getDataPath())
    p.setGravity(0, 0, -9.81)
    p.loadURDF("plane.urdf")
    robot = _load_robot(p, [0, 0, first_bh * M + 0.01])
    joints = {}
    for j in range(p.getNumJoints(robot)):
        info = p.getJointInfo(robot, j)
        joints[info[1].decode()] = j
        if info[12].decode().endswith("_tibia_link"):
            p.changeDynamics(robot, j, lateralFriction=1.2,
                             spinningFriction=0.05, restitution=0.0)
    order = [f"{m[4]}_{jn}" for m in config.LEG_MOUNTS for jn in ("coxa", "femur", "tibia")]
    jidx = [joints[k] for k in order]

    def drive_at(t_ms):
        angles = emote_core.sample_auto(emote, t_ms) or [0.0] * 18
        bh_now = emote_core.sample_body_height(emote, t_ms) or default_bh
        q = wire_to_joints(angles, bh_now)
        p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                    targetPositions=q, forces=[MAX_TORQUE] * 18)

    # initial pose (clean reset, no fall at spawn)
    a0 = emote_core.sample(emote, 0.0) or [0.0] * 18
    q0 = wire_to_joints(a0, first_bh)
    for k, ji in enumerate(jidx):
        p.resetJointState(robot, ji, q0[k])
    p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                targetPositions=q0, forces=[MAX_TORQUE] * 18)

    ctrl_every = max(1, PHYS_HZ // CTRL_HZ)
    max_tilt = 0.0

    def sample_tilt():
        nonlocal max_tilt
        _, orn = p.getBasePositionAndOrientation(robot)
        r, pt, _ = p.getEulerFromQuaternion(orn)
        max_tilt = max(max_tilt, abs(degrees(r)), abs(degrees(pt)))

    if not gui:
        # short settle then one fast cycle, headless
        for _ in range(int(PHYS_HZ * 0.3)):
            p.stepSimulation()
        n = max(1, int(PHYS_HZ * total_ms / 1000)) if total_ms > 0 else int(PHYS_HZ * 0.5)
        for step in range(n):
            if step % ctrl_every == 0:
                drive_at(step / PHYS_HZ * 1000.0)
            p.stepSimulation(); sample_tilt()
        pos, _ = p.getBasePositionAndOrientation(robot)
        h = pos[2] * 1000
        fell = max_tilt >= 55.0
        print(f"EMOTE TEST '{name}': max tilt={max_tilt:.1f}deg  "
              f"final height={h:.1f}mm  -> {'FELL' if fell else 'held'}")
        p.disconnect()
        sys.exit(1 if fell else 0)

    # --- real-time GUI ---
    p.resetDebugVisualizerCamera(0.75, 140, -30, [0, 0, 0.08])
    for _ in range(int(PHYS_HZ * 0.5)):     # let the robot settle on pose 0
        p.stepSimulation(); time.sleep(1.0 / PHYS_HZ)
    print(f"Emote '{name}': {total_ms/1000:.2f}s/cycle, "
          f"{'endless loop' if loop else str(repeat)+' cycle(s)'}. Ctrl+C or close the window to quit.")
    label = p.addUserDebugText(name, [0, 0, 0.16], textColorRGB=[1, 1, 0.3], textSize=1.4)
    # Live controls in the window (no need to go back to the browser):
    # REPLAY (button: rangeMin>rangeMax) restarts from the beginning; loop 0/1
    # toggles endless looping on the fly.
    btn_replay = p.addUserDebugParameter("  REPLAY the animation", 1, 0, 0)
    sld_loop = p.addUserDebugParameter("  loop 0/1", 0, 1, 1 if loop else 0)
    last_replay = p.readUserDebugParameter(btn_replay)

    cycles_done = 0
    t0 = time.perf_counter()
    step = 0
    finished = False
    try:
        while True:
            if step % ctrl_every == 0:
                rv = p.readUserDebugParameter(btn_replay)
                if rv != last_replay:                 # REPLAY button clicked
                    last_replay = rv
                    t0 = time.perf_counter(); cycles_done = 0
                    finished = False; max_tilt = 0.0
                loop = p.readUserDebugParameter(sld_loop) >= 0.5
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                if not finished and not loop and total_ms > 0 and elapsed_ms > total_ms:
                    cycles_done += 1
                    if cycles_done >= repeat:
                        finished = True          # hold the final pose
                    else:
                        t0 = time.perf_counter(); elapsed_ms = 0.0
                drive_at(total_ms if finished else elapsed_ms)
                sample_tilt()
            p.stepSimulation()
            step += 1
            time.sleep(1.0 / PHYS_HZ)
    except (KeyboardInterrupt, p.error):
        pass
    print(f"Emote '{name}' finished: max observed tilt={max_tilt:.1f}deg"
          + ("  -> TIPPED OVER (>55deg): pose probably not holdable on the real robot" if max_tilt >= 55.0
             else "  -> stayed under 55deg of tilt"))


def run_emote_panel(gui=True):
    """PyBullet panel with ONE BUTTON PER real emote (robot/emotes/*.json,
    except debug_standup_fixed.json which is not a real emote), to check an
    emote visually without access to the real robot. A click plays the
    matching emote, replayable at will; the body ALWAYS starts from
    rest_pose() (neutral pose), never from where the previous animation
    stopped, to match the real robot's constraint (see
    main.py::ControlModes.is_neutral(): an emote can only be triggered from
    neutral).

    Reuses EXACTLY the real robot's code (main.py::_freeze_static_legs + the
    ramp_from/ramp_in_s principle of emote_player.play_on_driver) instead of
    reimplementing it, so what is seen here is faithful to the real robot,
    not an approximation."""
    import json as _json
    import pybullet as p
    import pybullet_data
    import emote_core
    from startup import rest_pose
    from main import _freeze_static_legs

    all_legs = [m[4] for m in config.LEG_MOUNTS]
    emotes_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "robot", "emotes")
    names = ["wave", "aggressive_stance", "foot_stomp", "curious_touch", "defensive_aggressive"]
    emotes = {}
    for name in names:
        path = os.path.join(emotes_dir, name + ".json")
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                emotes[name] = _json.load(f)
    if not emotes:
        print("No emote found in robot/emotes/."); sys.exit(1)

    current = rest_pose()   # neutral pose = the only valid starting point (see docstring)
    default_bh = config.BODY_HEIGHT_DEFAULT

    def wires18(d):
        out = []
        for m in config.LEG_MOUNTS:
            out += list(d[m[4]])
        return out

    p.connect(p.GUI if gui else p.DIRECT)
    p.setAdditionalSearchPath(pybullet_data.getDataPath())
    p.setGravity(0, 0, -9.81)
    p.loadURDF("plane.urdf")
    robot = _load_robot(p, [0, 0, default_bh * M + 0.01])
    joints = {}
    for j in range(p.getNumJoints(robot)):
        info = p.getJointInfo(robot, j)
        joints[info[1].decode()] = j
        if info[12].decode().endswith("_tibia_link"):
            p.changeDynamics(robot, j, lateralFriction=1.2, spinningFriction=0.05, restitution=0.0)
    order = [f"{m[4]}_{jn}" for m in config.LEG_MOUNTS for jn in ("coxa", "femur", "tibia")]
    jidx = [joints[k] for k in order]

    q0 = wire_to_joints(wires18(current), default_bh)
    for k, ji in enumerate(jidx):
        p.resetJointState(robot, ji, q0[k])
    p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                targetPositions=q0, forces=[MAX_TORQUE] * 18)
    p.resetDebugVisualizerCamera(0.75, 140, -30, [0, 0, 0.08])
    for _ in range(int(PHYS_HZ * 0.5)):
        p.stepSimulation(); time.sleep(1.0 / PHYS_HZ)

    print("Ready: click a button to play the matching emote (replayable at will).")
    buttons = {}
    last_val = {}
    for name in emotes:
        b = p.addUserDebugParameter(f"  {name}", 1, 0, 0)
        buttons[name] = b
        last_val[name] = p.readUserDebugParameter(b)

    RAMP_IN_S = 0.4
    playing = None      # name of the emote playing, or None (rest)
    phase = None        # "ramp_in" | "play"
    t0 = 0.0
    ramp_target = None
    safe_emote = None
    total_ms = 0
    first_bh = default_bh
    ctrl_every = max(1, PHYS_HZ // CTRL_HZ)
    step = 0
    try:
        while True:
            if step % ctrl_every == 0:
                now = time.perf_counter()
                for name, b in buttons.items():
                    v = p.readUserDebugParameter(b)
                    if v != last_val[name]:
                        last_val[name] = v
                        safe_emote = _freeze_static_legs(emotes[name], current)
                        total_ms = emote_core.total_duration_ms(safe_emote)
                        first_bh = float(safe_emote.get("body_height", default_bh))
                        first = emote_core.sample_auto(safe_emote, 0) or [0.0] * 18
                        ramp_target = {lab: (first[i*3], first[i*3+1], first[i*3+2])
                                       for i, lab in enumerate(all_legs)}
                        playing, phase, t0 = name, "ramp_in", now
                        p.addUserDebugText(name, [0, 0, 0.16], textColorRGB=[1, 1, 0.3],
                                           textSize=1.4, lifeTime=max(0.1, total_ms/1000.0 + 1.0))
                        print(f"-> {name}")
                if playing:
                    el = now - t0
                    if phase == "ramp_in":
                        t = min(1.0, el / RAMP_IN_S)
                        cur18 = []
                        for lab in all_legs:
                            a, bb = current[lab], ramp_target[lab]
                            cur18 += [av + (bv - av) * t for av, bv in zip(a, bb)]
                        bh_now = default_bh + (first_bh - default_bh) * t
                        q = wire_to_joints(cur18, bh_now)
                        p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                                    targetPositions=q, forces=[MAX_TORQUE] * 18)
                        if t >= 1.0:
                            phase, t0 = "play", now
                    else:
                        el_ms = (now - t0) * 1000.0
                        if el_ms > total_ms:
                            q = wire_to_joints(wires18(current), default_bh)
                            p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                                        targetPositions=q, forces=[MAX_TORQUE] * 18)
                            playing = None
                        else:
                            angles = emote_core.sample_auto(safe_emote, el_ms) or [0.0] * 18
                            bh_now = emote_core.sample_body_height(safe_emote, el_ms) or first_bh
                            q = wire_to_joints(angles, bh_now)
                            p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                                        targetPositions=q, forces=[MAX_TORQUE] * 18)
            p.stepSimulation()
            step += 1
            time.sleep(1.0 / PHYS_HZ)
    except (KeyboardInterrupt, p.error):
        pass


def standup_phase1_test(trials=30, seed=None, settle_s=0.45, gui=False, strategy="simultaneous",
                        phase1_torque=MAX_TORQUE, phase1_max_vel=MAX_VEL, tibia_margin_extra=0.0,
                        femur_margin_extra=0.0):
    """Simulate EXACTLY the real Phase 1 of startup.py::stand_up() (a SINGLE
    commit to ground_pose(), held settle_s) then Phase 2 (ramp ground_pose()
    -> rest_pose()), from a RANDOM starting pose (random_wire_pose(): the
    real physical position is unknown at startup, same constraint as
    boot_test()). Used to diagnose the "jolt" + body bounce seen on the real
    robot WITHOUT touching it (two fixes tried on the real robot made it
    worse).

    Measures separately the max tilt AND the body HEIGHT BOUNCE (peak above
    the starting height; reported symptom: "the body lifts by 1cm") for
    Phase 1 alone, then for P1+P2 together."""
    import pybullet as p
    import pybullet_data
    from startup import ground_pose_measured, rest_pose

    if seed is not None:
        random.seed(seed)

    order = [f"{m[4]}_{jn}" for m in config.LEG_MOUNTS for jn in ("coxa", "femur", "tibia")]
    bh_stand = config.BODY_HEIGHT_DEFAULT

    def leg_wires(pose_dict):
        out = []
        for m in config.LEG_MOUNTS:
            out += list(pose_dict[m[4]])
        return out

    ground_wires = leg_wires(ground_pose_measured())
    if tibia_margin_extra:
        # Pull back only the tibia (index 2 of each coxa/femur/tibia triplet)
        # by an extra margin: tests "raise the tibias a little only" (seen by
        # eye on the real robot: the foot was asked to go below the real
        # floor) without touching the femur.
        ground_wires = [v - tibia_margin_extra if i % 3 == 2 else v
                        for i, v in enumerate(ground_wires)]
    if femur_margin_extra:
        ground_wires = [v - femur_margin_extra if i % 3 == 1 else v
                        for i, v in enumerate(ground_wires)]
    rest_wires_ = leg_wires(rest_pose())

    SETTLE_DROP_S = 1.5   # free fall/settle time BEFORE Phase 1 (stands in for
    # the real 10s relax(): only the time to touch the ground and come to rest
    # is needed). WITHOUT it the robot starts in the air (free fall instead of
    # "lying on the ground in an unknown position") and "bounce" means nothing
    # (it would only measure a fall).

    def run(before, gui_mode=False):
        p.connect(p.GUI if gui_mode else p.DIRECT)
        p.setAdditionalSearchPath(pybullet_data.getDataPath())
        p.setGravity(0, 0, -9.81)
        p.loadURDF("plane.urdf")
        robot = _load_robot(p, [0, 0, 0.25])
        joints = {}
        for j in range(p.getNumJoints(robot)):
            info = p.getJointInfo(robot, j)
            joints[info[1].decode()] = j
            if info[12].decode().endswith("_tibia_link"):
                p.changeDynamics(robot, j, lateralFriction=1.2,
                                 spinningFriction=0.05, restitution=0.0)
        jidx = [joints[k] for k in order]

        q_before = wire_to_joints(before, bh_stand)
        q_ground = wire_to_joints(ground_wires, bh_stand)
        q_rest = wire_to_joints(rest_wires_, bh_stand)

        for k, ji in enumerate(jidx):
            p.resetJointState(robot, ji, q_before[k])
        # Legs RELAXED (near-zero torque) during the fall/settle, like the real
        # robot before stand_up() (driver.relax(), no torque).
        p.setJointMotorControlArray(robot, jidx, p.VELOCITY_CONTROL,
                                    targetVelocities=[0.0] * 18, forces=[0.02] * 18)
        for _ in range(max(1, int(PHYS_HZ * SETTLE_DROP_S))):
            p.stepSimulation()
            if gui_mode: time.sleep(1.0 / PHYS_HZ)

        max_tilt = 0.0
        max_bounce_mm = 0.0
        pos0, _ = p.getBasePositionAndOrientation(robot)
        z0 = pos0[2]   # ACTUAL settled height, not an assumption

        def sample():
            nonlocal max_tilt, max_bounce_mm
            pos, orn = p.getBasePositionAndOrientation(robot)
            r, pt, _ = p.getEulerFromQuaternion(orn)
            max_tilt = max(max_tilt, abs(degrees(r)), abs(degrees(pt)))
            max_bounce_mm = max(max_bounce_mm, (pos[2] - z0) * 1000)

        # Phase 1: either a SINGLE commit (like the real startup.py::stand_up())
        # or staggered leg by leg (candidate tested here, see
        # stand_up_theatrical() for the pattern), same total settle_s in both
        # cases for a fair comparison.
        if strategy == "ramp_from_zero":
            # Reproduces EXACTLY a failed attempt on the real
            # startup.py::stand_up() (Python ramp 0deg->ground_pose() over
            # settle_s, S-mode/ALPHA at every step). Hindsight check: would
            # PyBullet have predicted the worse result seen on the real robot
            # BEFORE trying it there?
            n1 = max(1, int(PHYS_HZ * settle_s))
            q_zero = wire_to_joints([0.0] * 18, bh_stand)   # "0deg wire" -> URDF radians
            for step in range(1, n1 + 1):
                t = step / n1
                q_now = [qz + (qg - qz) * t for qz, qg in zip(q_zero, q_ground)]
                p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                            targetPositions=q_now, forces=[phase1_torque] * 18)
                p.stepSimulation(); sample()
                if gui_mode: time.sleep(1.0 / PHYS_HZ)
        elif strategy == "staggered":
            # Faithful to the real staggered stand_up(): the stagger time is
            # PER LEG (not spread over the 6), and legs NOT YET handled stay
            # WITHOUT TORQUE (per-channel relax): near-zero force here, not
            # "held in position", otherwise the simulation would be much more
            # stable than reality.
            leg_order = [config.LEG_INDEX[l] for l in ("L1", "L2", "L3", "R1", "R2", "R3")]
            done = set()
            steps_per_leg = max(1, int(PHYS_HZ * settle_s))
            for leg_idx in leg_order:
                done.add(leg_idx)
                for k, ji2 in enumerate(jidx):
                    if (k // 3) in done:
                        p.setJointMotorControl2(robot, ji2, p.POSITION_CONTROL,
                                                targetPosition=q_ground[k],
                                                force=phase1_torque,
                                                maxVelocity=phase1_max_vel)
                    else:
                        p.setJointMotorControl2(robot, ji2, p.VELOCITY_CONTROL,
                                                targetVelocity=0.0, force=0.02)
                for _ in range(steps_per_leg):
                    p.stepSimulation(); sample()
                    if gui_mode: time.sleep(1.0 / PHYS_HZ)
        else:
            for ji2, tgt in zip(jidx, q_ground):
                p.setJointMotorControl2(robot, ji2, p.POSITION_CONTROL,
                                        targetPosition=tgt, force=phase1_torque,
                                        maxVelocity=phase1_max_vel)
            for _ in range(max(1, int(PHYS_HZ * settle_s))):
                p.stepSimulation(); sample()
                if gui_mode: time.sleep(1.0 / PHYS_HZ)
        tilt_p1, bounce_p1 = max_tilt, max_bounce_mm

        # Phase 2: simultaneous ramp ground_pose() -> rest_pose(), 1.5s (like
        # the real code's default lift_s).
        n2 = max(1, int(PHYS_HZ * 1.5))
        for step in range(n2):
            t = step / (n2 - 1) if n2 > 1 else 1.0
            q_now = [qg + (qr - qg) * t for qg, qr in zip(q_ground, q_rest)]
            p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                        targetPositions=q_now, forces=[MAX_TORQUE] * 18)
            p.stepSimulation(); sample()
            if gui_mode: time.sleep(1.0 / PHYS_HZ)

        p.disconnect()
        return tilt_p1, bounce_p1, max_tilt, max_bounce_mm

    FALL_TILT = 55.0
    print(f"Simulation: {SETTLE_DROP_S:.1f}s of free settling, then Phase 1 (single "
          f"commit -> ground_pose(), {settle_s:.2f}s) + Phase 2 (ramp -> rest_pose(), "
          f"1.5s), {trials} trials, random start:")
    worst_tilt = worst_bounce = (0.0, 0.0, 0.0, 0.0)
    falls = 0
    for trial in range(trials):
        before = random_wire_pose()
        tilt_p1, bounce_p1, tilt_tot, bounce_tot = run(before, gui_mode=(gui and trial == 0))
        if tilt_tot >= FALL_TILT:
            falls += 1
        if tilt_p1 > worst_tilt[0]:
            worst_tilt = (tilt_p1, bounce_p1, tilt_tot, bounce_tot)
        if bounce_p1 > worst_bounce[1]:
            worst_bounce = (tilt_p1, bounce_p1, tilt_tot, bounce_tot)
        print(f"  trial {trial+1:3d}/{trials}: Phase1 tilt={tilt_p1:5.1f}deg "
              f"bounce={bounce_p1:6.1f}mm | total tilt={tilt_tot:5.1f}deg "
              f"bounce={bounce_tot:6.1f}mm" + ("  FELL" if tilt_tot >= FALL_TILT else ""))

    print(f"\nWorst case over {trials} trials (random start):")
    print(f"  Worst Phase 1 tilt    : {worst_tilt[0]:5.1f}deg  (matching bounce={worst_tilt[1]:6.1f}mm)")
    print(f"  Worst Phase 1 bounce  : {worst_bounce[1]:6.1f}mm  (matching tilt={worst_bounce[0]:5.1f}deg)")
    print(f"  falls={falls}/{trials}")


def single_leg_test(leg="L1", joint="femur", target_deg=None, trials=20, seed=None):
    """Check the motion of ONE joint of ONE leg (the other 5 legs AND the
    other 2 joints of this leg are held at their rest pose, NOT relaxed in
    free fall: on the real robot the rest is relaxed but effectively rigid
    as long as nothing moves it, so they are held fixed here rather than
    simulating a fall that adds nothing), from a RANDOM start within the
    tested joint's limits (real position unknown before the script). Looks
    for 2 things PyBullet can actually check here (no body tipping expected,
    only one leg moves): a SELF-COLLISION (leg hitting the body or another
    leg) and the ANGULAR TRAVEL involved."""
    import pybullet as p
    import pybullet_data

    if seed is not None:
        random.seed(seed)

    bh = config.BODY_HEIGHT_DEFAULT
    order = [f"{m[4]}_{jn}" for m in config.LEG_MOUNTS for jn in ("coxa", "femur", "tibia")]
    rest = rest_wire()
    idx3 = config.LEG_INDEX[leg] * 3 + {"coxa": 0, "femur": 1, "tibia": 2}[joint]
    lo, hi = config.joint_limits(leg, joint)
    if target_deg is None:
        target_deg = rest[idx3]   # REST_*_DEG + this joint's trim, like the real script

    print(f"Single leg test: {leg}_{joint}, target={target_deg:+.1f}deg, "
          f"{trials} trials from a random start within ({lo:+.1f}, {hi:+.1f}deg):")

    worst_arc = 0.0
    any_collision = False
    for trial in range(trials):
        start_deg = random.uniform(lo, hi)
        wires_before = list(rest)
        wires_before[idx3] = start_deg
        wires_target = list(rest)
        wires_target[idx3] = target_deg

        p.connect(p.DIRECT)
        p.setAdditionalSearchPath(pybullet_data.getDataPath())
        p.setGravity(0, 0, 0)   # no gravity: body balance is not tested here
        robot = _load_robot(p, [0, 0, bh * M], useFixedBase=True)   # FIXED body: only the
        # leg's kinematics/collisions matter here, not whether the body falls
        joints = {}
        for j in range(p.getNumJoints(robot)):
            info = p.getJointInfo(robot, j)
            joints[info[1].decode()] = j
        jidx = [joints[k] for k in order]

        q_before = wire_to_joints(wires_before, bh)
        q_target = wire_to_joints(wires_target, bh)
        for k, ji in enumerate(jidx):
            p.resetJointState(robot, ji, q_before[k])
        p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                    targetPositions=q_target, forces=[MAX_TORQUE] * 18)

        collided = False
        for _ in range(int(PHYS_HZ * 1.5)):
            p.stepSimulation()
            for c in p.getContactPoints(robot, robot):
                if c[3] != c[4]:   # never between two frames of the SAME link
                    collided = True
        any_collision = any_collision or collided
        arc = abs(target_deg - start_deg)
        worst_arc = max(worst_arc, arc)
        print(f"  trial {trial+1:2d}/{trials}: start={start_deg:+6.1f}deg  "
              f"travel={arc:5.1f}deg" + ("  SELF-COLLISION" if collided else ""))
        p.disconnect()

    print(f"\nWorst travel={worst_arc:.1f}deg over the full range ({hi-lo:.1f}deg).")
    print("NO self-collision detected." if not any_collision
          else "AT LEAST ONE SELF-COLLISION detected: check it before running on the real robot.")


def gait_slip_test(gait="metachronal", seconds=8.0, speed_scale=1.0, omega_n=0.0,
                    step_max_override=None, gui=False, radial_amplitude=0.0,
                    rot_max_override=None, stance_memory=True):
    """Measure the REAL foot slip while walking, with PyBullet physics.

    Slip = horizontal displacement of a foot WHILE it touches the ground (a
    stance foot must stay still relative to the ground; any distance it
    covers while in contact is slip). Measured leg by leg.

    Replays the REAL code path of main.py::control_step (cadence_hz,
    gait_speed_cap, gait_step_height_cap, gait_step_max_cap,
    compute_all_foot_positions_velocity, solve_body_pose), not a
    reimplementation.

    step_max_override: forces another step amplitude cap than config's (to
    compare before/after a tuning change under identical conditions).

    radial_amplitude: radial excursion during swing (mm, see
    gait.py::compute_foot_position_velocity and
    config.py::RADIAL_AMPLITUDE_MM); 0.0 = original behavior. Used to
    compare slip with and without the radial term ("fast mode"), all else
    equal.

    rot_max_override: forces another ANGULAR budget than config's (the
    rotation counterpart of step_max_override), see
    config.py::GAIT_ROT_MAX_DEG.

    The ROTATION part replays production faithfully thanks to three fixes
    (translation was already faithful; at omega=0 none of this has any
    effect, so settings validated by earlier sweeps still hold):
      1. omega comes from gait_omega_cap(gait) like production
         (control_modes.py::update), not from config.WALK_OMEGA_MAX_RADS
         (GLOBAL cap, 1.3 rad/s), which was up to 6x too fast for
         metachronal (0.205 rad/s), a regime never reached on the robot.
      2. `rot_max_deg` is passed to compute_all_foot_positions_velocity;
         left at None it means NO angular limit, so the very budget being
         measured was not applied.
      3. The measured "real speed" was the body's TRANSLATION distance,
         near zero in pure rotation and so meaningless: the YAW actually
         covered (deg/s) is now measured too."""
    import pybullet as p
    import pybullet_data
    from gait import compute_all_foot_positions_velocity
    from control_modes import (cadence_hz, gait_speed_cap, gait_step_height_cap,
                                gait_step_max_cap, gait_rot_max_cap,
                                gait_omega_cap, min_swing_duration)

    bh = config.BODY_HEIGHT_DEFAULT
    order = [f"{m[4]}_{jn}" for m in config.LEG_MOUNTS for jn in ("coxa", "femur", "tibia")]
    labels = [m[4] for m in config.LEG_MOUNTS]

    step_max = step_max_override if step_max_override is not None else gait_step_max_cap(gait)
    # v_cap derives from the amplitude cap (see control_modes.gait_speed_cap),
    # recomputed here so step_max_override stays consistent with the speed.
    sr = config.GAIT_SWING_RATIOS.get(gait, 0.5)
    # Uses min_swing_duration(gait), not a hard-coded 0.20s swing floor: that
    # ignored GAIT_MIN_SWING_DURATION_S (metachronal=0.34s, tetrapod=0.35s)
    # and tested a faster cadence than production really uses for these gaits.
    ceiling = min(config.WALK_CADENCE_MAX_HZ, sr / min_swing_duration(gait))
    v_cap = min(config.WALK_SPEED_MAX_MMS, step_max * ceiling / (1.0 - sr))
    vx = v_cap * speed_scale
    # Angular budget + omega cap, both consistent with an optional
    # rot_max_override (same principle as step_max/v_cap above).
    rot_max = rot_max_override if rot_max_override is not None else gait_rot_max_cap(gait)
    if rot_max_override is not None:
        t_stance_ceiling = (1.0 - sr) / ceiling if ceiling else 0.0
        om_cap = (min(config.WALK_OMEGA_MAX_RADS,
                      radians(rot_max) / t_stance_ceiling)
                  if t_stance_ceiling > 0 else config.WALK_OMEGA_MAX_RADS)
    else:
        om_cap = gait_omega_cap(gait)
    omega = omega_n * om_cap
    freq = cadence_hz(vx, 0.0, omega, gait)
    step_h = min(config.STEP_HEIGHT_DEFAULT, gait_step_height_cap(gait))

    p.connect(p.GUI if gui else p.DIRECT)
    p.setAdditionalSearchPath(pybullet_data.getDataPath())
    p.setGravity(0, 0, -9.81)
    p.loadURDF("plane.urdf")
    robot = _load_robot(p, [0, 0, bh * M + 0.005])
    joints, foot_link = {}, {}
    for j in range(p.getNumJoints(robot)):
        info = p.getJointInfo(robot, j)
        joints[info[1].decode()] = j
        lname = info[12].decode()
        if lname.endswith("_tibia_link"):
            p.changeDynamics(robot, j, lateralFriction=1.2,
                             spinningFriction=0.05, restitution=0.0)
            foot_link[lname.replace("_tibia_link", "")] = j
    jidx = [joints[k] for k in order]

    # start: rest pose, left to settle
    q_rest = wire_to_joints(rest_wire(), bh)
    for k, ji in enumerate(jidx):
        p.resetJointState(robot, ji, q_rest[k])
    p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                targetPositions=q_rest, forces=[MAX_TORQUE] * 18)
    for _ in range(int(PHYS_HZ * 0.8)):
        p.stepSimulation()

    slip = {lab: 0.0 for lab in labels}
    slip_early = {lab: 0.0 for lab in labels}   # <= EARLY_TICKS after touchdown
    slip_late = {lab: 0.0 for lab in labels}    # rest of the stance
    since = {lab: 0 for lab in labels}
    EARLY_TICKS = int(PHYS_HZ * 0.05)           # 50ms after contact
    # Torque saturation: a servo at its limit can no longer follow its target
    # -> the foot lags and slips continuously (not the same as a one-off skid
    # at touchdown).
    sat = {f"{lab}_{jn}": 0 for lab in labels for jn in ("coxa", "femur", "tibia")}
    sat_ticks = 0
    contact_ticks = {lab: 0 for lab in labels}
    prev_pos = {lab: None for lab in labels}
    _bp0, _bq0 = p.getBasePositionAndOrientation(robot)
    body_start = _bp0
    # Cumulative yaw (unwrapped, not bounded to +-180deg), see fix 3 in the
    # docstring: in pure rotation the body's translation measures nothing.
    yaw_start = p.getEulerFromQuaternion(_bq0)[2]
    yaw_prev = yaw_start
    yaw_cum = 0.0
    self_collisions = 0
    # Stance memory (see gait.py): None reproduces the original behavior
    # without memory, to compare before/after.
    anchors = {} if stance_memory else None
    gait_time = 0.0
    ctrl_every = max(1, PHYS_HZ // CTRL_HZ)
    dt_ctrl = ctrl_every / PHYS_HZ
    n_steps = int(PHYS_HZ * seconds)

    for step in range(n_steps):
        if step % ctrl_every == 0:
            gait_time = (gait_time + dt_ctrl * freq) % 1.0
            feet = compute_all_foot_positions_velocity(
                gait, gait_time, vx, 0.0, omega, step_h,
                body_height=bh, freq=freq, step_max=step_max,
                rot_max_deg=rot_max, radial_amplitude=radial_amplitude,
                anchors=anchors, dt=dt_ctrl)
            res = solve_body_pose(0, 0, 0, 0, 0, 0, body_height=bh, feet_world=feet)
            wires = []
            for r in res:
                wires += [r["coxa_deg"], r["femur_deg"], r["tibia_deg"]]
            p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                        targetPositions=wire_to_joints(wires, bh),
                                        forces=[MAX_TORQUE] * 18)
        p.stepSimulation()
        if gui:
            time.sleep(1.0 / PHYS_HZ)

        # Unwrapped yaw: accumulate tick-to-tick deltas, correcting the +-2pi
        # jump, otherwise a full half-turn would fold back onto itself.
        yaw_now = p.getEulerFromQuaternion(
            p.getBasePositionAndOrientation(robot)[1])[2]
        d_yaw = yaw_now - yaw_prev
        if d_yaw > pi:
            d_yaw -= 2 * pi
        elif d_yaw < -pi:
            d_yaw += 2 * pi
        yaw_cum += d_yaw
        yaw_prev = yaw_now

        # Self-collision (leg against leg / leg against chassis), same
        # criterion as single_leg_test: a contact of the robot with itself
        # between two DIFFERENT links. The bigger the angular budget, the
        # wider the coxas sweep and the more two neighboring legs can meet,
        # a risk none of the other metrics (slip, IK clamp) can see.
        for c in p.getContactPoints(robot, robot):
            if c[3] != c[4]:
                self_collisions += 1

        # REAL contact point on the ground (positionOnB), not the tibia link
        # origin: that one moves as soon as the tibia pivots, even with the
        # foot perfectly planted -> it overestimated slip.
        cur = {}
        for c in p.getContactPoints(bodyA=robot):
            for lab, li in foot_link.items():
                if c[3] == li:
                    cur[lab] = c[6]     # positionOnB = contact point on the ground side
        for lab in labels:
            if lab in cur:
                contact_ticks[lab] += 1
                since[lab] += 1
                if prev_pos[lab] is not None:
                    dx = cur[lab][0] - prev_pos[lab][0]
                    dy = cur[lab][1] - prev_pos[lab][1]
                    d = (dx * dx + dy * dy) ** 0.5 * 1000
                    slip[lab] += d
                    # Split: right after touchdown vs rest of the stance.
                    if since[lab] <= EARLY_TICKS:
                        slip_early[lab] += d
                    else:
                        slip_late[lab] += d
                prev_pos[lab] = cur[lab]
            else:
                prev_pos[lab] = None
                since[lab] = 0

    body_end = p.getBasePositionAndOrientation(robot)[0]
    p.disconnect()

    dist_mm = ((body_end[0] - body_start[0]) ** 2
               + (body_end[1] - body_start[1]) ** 2) ** 0.5 * 1000
    v_reel = dist_mm / seconds
    print(f"[{gait}] max step={step_max:.0f}mm  cmd speed={vx:.0f}mm/s  freq={freq:.2f}Hz  "
          f"lift={step_h:.0f}mm  omega={omega:.3f}rad/s (budget {rot_max:.0f}deg)  "
          f"duration={seconds:.0f}s"
          + (f"  radial={radial_amplitude:.0f}mm" if radial_amplitude else ""))
    if vx:
        print(f"  REAL body speed = {v_reel:.1f}mm/s  "
              f"({100.0 * v_reel / vx:.0f}% of the command)"
              + ("   <-- the body does not advance enough: every stance foot MUST be slipping"
                 if v_reel < 0.9 * vx else ""))
    if omega:
        # |.| on both sides: the project counts CLOCKWISE rotation as + (see
        # config.py::WALK_OMEGA_MAX_RADS) while PyBullet yaw is
        # counterclockwise-positive: comparing raw signs would make a
        # perfectly correct rotation look inverted.
        yaw_reel = abs(degrees(yaw_cum)) / seconds
        yaw_cmd = abs(degrees(omega))
        rendement = 100.0 * yaw_reel / yaw_cmd if yaw_cmd else 0.0
        tour_s = 360.0 / yaw_reel if yaw_reel > 1e-6 else float("inf")
        print(f"  REAL YAW = {yaw_reel:.1f}deg/s  (command {yaw_cmd:.1f}deg/s, "
              f"efficiency {rendement:.0f}%)  -> one full turn in {tour_s:.0f}s"
              + ("   <-- the body does not turn enough: stance feet are slipping"
                 if rendement < 90 else ""))
    print(f"  {'leg':6} {'total slip':>14} {'of which 50ms after down':>23} {'of which rest of stance':>18}")
    tot = tot_e = tot_l = 0.0
    for lab in labels:
        tot += slip[lab]; tot_e += slip_early[lab]; tot_l += slip_late[lab]
        pe = 100.0 * slip_early[lab] / slip[lab] if slip[lab] else 0.0
        print(f"  {lab:6} {slip[lab]:11.0f}mm {slip_early[lab]:15.0f}mm ({pe:3.0f}%) "
              f"{slip_late[lab]:14.0f}mm")
    pe = 100.0 * tot_e / tot if tot else 0.0
    print(f"  TOTAL {tot:11.0f}mm {tot_e:15.0f}mm ({pe:3.0f}%) {tot_l:14.0f}mm")
    print(f"  self-collisions: {self_collisions}"
          + ("" if not self_collisions
             else "   <-- LEGS ARE TOUCHING, check before running on the real robot"))
    if pe > 50:
        print("  -> slip is concentrated RIGHT AFTER TOUCHDOWN: the foot touches")
        print("     the ground with a non-zero horizontal speed and skids.")
    return slip


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pose", default="rest",
                    help='"rest", "neutral", or 18 wire angles separated by spaces')
    ap.add_argument("--gait", default=None,
                    choices=list(config.GAIT_FREQUENCIES))
    ap.add_argument("--step", type=float, default=config.STEP_LENGTH_DEFAULT)
    ap.add_argument("--lift", type=float, default=config.STEP_HEIGHT_DEFAULT)
    ap.add_argument("--dir", type=float, default=0.0, dest="dir_deg")
    ap.add_argument("--rot", type=float, default=0.0)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--bh", type=float, default=config.BODY_HEIGHT_DEFAULT)
    ap.add_argument("--test", action="store_true", help="smoke test headless 3 s")
    ap.add_argument("--boot-test", action="store_true",
                    help="compare staggered vs simultaneous startup (mechanics only, headless)")
    ap.add_argument("--boot-from", default="neutral", choices=["neutral", "rest", "random"])
    ap.add_argument("--stagger-ms", type=float, default=120.0)
    ap.add_argument("--granularity", default="servo", choices=["servo", "leg"])
    ap.add_argument("--boot-trials", type=int, default=30,
                    help="number of trials with --boot-from random")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--boot-algo", default="compare", choices=["compare", "smart"],
                    help="compare = staggered vs simultaneous; "
                         "smart = neutral ground pose leg by leg, then simultaneous rise")
    ap.add_argument("--ground-bh", type=float, default=0.0,
                    help="body height of the neutral ground pose (smart mode)")
    ap.add_argument("--stand-ms", type=float, default=1500.0,
                    help="duration of the simultaneous rise ground -> target height (smart mode)")
    ap.add_argument("--pose-test", action="store_true",
                    help="validate solve_body_pose: per-axis ranges before clamping, "
                         "IK->FK round trip, PyBullet stability (headless)")
    ap.add_argument("--pose-trials", type=int, default=30,
                    help="number of random poses for --pose-test")
    ap.add_argument("--standup-test", action="store_true",
                    help="simulate the REAL Phase 1+2 of startup.py::stand_up() (single "
                         "commit -> ground_pose() then ramp -> rest_pose()) from a random "
                         "starting pose, to diagnose the jolt, headless")
    ap.add_argument("--standup-trials", type=int, default=30)
    ap.add_argument("--settle-s", type=float, default=0.45,
                    help="Phase 1 hold time (--standup-test), must match "
                         "stand_up()'s settle_s")
    ap.add_argument("--gui", action="store_true",
                    help="open a window for the 1st trial of --standup-test")
    ap.add_argument("--standup-strategy", default="simultaneous",
                    choices=["simultaneous", "staggered", "ramp_from_zero"],
                    help="simultaneous = all 6 legs at once (current real code); "
                         "staggered = one leg at a time to the ground pose; "
                         "ramp_from_zero = replays an attempt that failed on the real robot")
    ap.add_argument("--standup-torque", type=float, default=MAX_TORQUE,
                    help="max torque (N.m) applied in Phase 1, lower it to test "
                         "a gentler motion (default = real torque MAX_TORQUE)")
    ap.add_argument("--standup-maxvel", type=float, default=MAX_VEL,
                    help="max angular speed (rad/s) in Phase 1, lower it to test "
                         "a slower motion (default = real speed MAX_VEL)")
    ap.add_argument("--standup-tibia-margin-extra", type=float, default=0.0,
                    help="extra margin (deg) ONLY on the tibia of ground_pose(), "
                         "tests 'raise the tibias a little' without touching the femur")
    ap.add_argument("--standup-femur-margin-extra", type=float, default=0.0,
                    help="extra margin (deg) ONLY on the femur of ground_pose()")
    ap.add_argument("--single-leg-test", action="store_true",
                    help="check a single joint of a single leg (self-collision + "
                         "angular travel), random start within its limits")
    ap.add_argument("--single-leg", default="L1")
    ap.add_argument("--single-joint", default="femur", choices=["coxa", "femur", "tibia"])
    ap.add_argument("--single-target", type=float, default=None,
                    help="target in wire degrees (default = REST_*_DEG + this joint's trim)")
    ap.add_argument("--single-trials", type=int, default=20)
    ap.add_argument("--slip-test", action="store_true",
                    help="measure the real foot slip while walking (physics)")
    ap.add_argument("--slip-gait", default="metachronal")
    ap.add_argument("--slip-seconds", type=float, default=8.0)
    ap.add_argument("--slip-scale", type=float, default=1.0)
    ap.add_argument("--slip-omega", type=float, default=0.0,
                    help="normalized rotation -1..1 (0 = straight ahead)")
    ap.add_argument("--slip-step-max", type=float, default=None,
                    help="force a step amplitude cap (mm) instead of config's")
    ap.add_argument("--slip-rot-max", type=float, default=None,
                    help="force an ANGULAR budget (deg swept per stance) instead "
                         "of config's, the rotation counterpart of --slip-step-max, "
                         "see config.py::GAIT_ROT_MAX_DEG")
    ap.add_argument("--no-stance-memory", action="store_true",
                    help="disable stance memory (see gait.py) to compare with "
                         "the behavior without it")
    ap.add_argument("--radial-amplitude", type=float, default=0.0,
                    help="radial excursion during swing (mm, see gait.py::compute_foot_"
                         "position_velocity and config.py::RADIAL_AMPLITUDE_MM), "
                         "0.0 = original behavior")
    ap.add_argument("--emote", default=None,
                    help="path of an emote JSON (sim/emote.html) to replay with physics")
    ap.add_argument("--repeat", type=int, default=1,
                    help="number of cycles if the emote does not loop (--emote)")
    ap.add_argument("--emote-panel", action="store_true",
                    help="window with one button per real emote (robot/emotes/*.json) to "
                         "check them visually without the robot")
    args = ap.parse_args()

    if args.emote_panel:
        run_emote_panel(gui=not args.test)
        return

    if args.emote:
        run_emote(args.emote, gui=not args.test, repeat=args.repeat)
        return

    import pybullet as p
    import pybullet_data

    if args.pose_test:
        pose_sweep_test(args.pose_trials, args.seed)
        return

    if args.standup_test:
        standup_phase1_test(args.standup_trials, args.seed, args.settle_s, args.gui,
                            args.standup_strategy, args.standup_torque, args.standup_maxvel,
                            args.standup_tibia_margin_extra, args.standup_femur_margin_extra)
        return

    if args.single_leg_test:
        single_leg_test(args.single_leg, args.single_joint, args.single_target,
                        args.single_trials, args.seed)
        return

    if args.slip_test:
        gait_slip_test(args.slip_gait, args.slip_seconds, args.slip_scale,
                       args.slip_omega, args.slip_step_max, gui=not args.test,
                       radial_amplitude=args.radial_amplitude,
                       rot_max_override=args.slip_rot_max,
                       stance_memory=not args.no_stance_memory)
        return

    if args.boot_test:
        if args.boot_algo == "smart":
            smart_boot_test(args.boot_from, args.ground_bh, args.stand_ms,
                            args.stagger_ms, args.boot_trials, args.seed)
        else:
            boot_test(args.boot_from, args.stagger_ms, args.granularity,
                      args.boot_trials, args.seed)
        return

    p.connect(p.DIRECT if args.test else p.GUI)
    p.setAdditionalSearchPath(pybullet_data.getDataPath())
    p.setGravity(0, 0, -9.81)
    p.loadURDF("plane.urdf")
    robot = _load_robot(p, [0, 0, args.bh * M + 0.01])

    joints = {}       # "L1_coxa" -> index
    for j in range(p.getNumJoints(robot)):
        info = p.getJointInfo(robot, j)
        joints[info[1].decode()] = j
        if info[12].decode().endswith("_tibia_link"):     # feet: friction
            p.changeDynamics(robot, j, lateralFriction=1.2,
                             spinningFriction=0.05, restitution=0.0)
    order = [f"{m[4]}_{jn}" for m in config.LEG_MOUNTS
             for jn in ("coxa", "femur", "tibia")]
    jidx = [joints[k] for k in order]

    def drive(q):
        p.setJointMotorControlArray(
            robot, jidx, p.POSITION_CONTROL, targetPositions=q,
            forces=[MAX_TORQUE]*18)

    # Initial pose
    if args.pose == "rest":
        wires = rest_wire()
    elif args.pose == "neutral":
        wires = neutral_wire_angles(args.bh)
    else:
        wires = [float(x) for x in args.pose.replace(",", " ").split()]
        if len(wires) != 18:
            sys.exit(f"--pose: 18 angles expected, got {len(wires)}")
    q = wire_to_joints(wires, args.bh)
    for k, ji in enumerate(jidx):                # initial state without a fall
        p.resetJointState(robot, ji, q[k])
    drive(q)

    gait_names = list(config.GAIT_FREQUENCIES)   # stable order: tripod, wave, ripple, metachronal
    gait_name = args.gait or "tripod"
    if not args.test:
        p.resetDebugVisualizerCamera(0.75, 140, -30, [0, 0, 0.08])
        print("PyBullet window open. Ctrl+C here to quit.")
        print("Camera: left click = orbit | Ctrl+left click (or middle "
              "click) = pan | wheel = zoom.")
        if args.gait:
            print(f"Gait {args.gait}: step={args.step} lift={args.lift} "
                  f"dir={args.dir_deg}deg rot={args.rot} speed={args.speed}")

    # Live sliders in the PyBullet window: no need to restart the script to
    # change a pose/gait while it runs.
    dbg = None
    gait_label_id = None
    if not args.test:
        # Short labels: the PyBullet panel truncates the START of every line
        # if a single one is too wide for the panel.
        print("gait_idx : " + ", ".join(f"{i}={n}" for i, n in enumerate(gait_names)))
        # "  " at the start of each label: PyBullet's Params panel truncates
        # the first character(s) of ALL labels (a display bug of the panel,
        # not fixed by the Windows DPI APIs), so padding is sacrificed instead
        # of useful text.
        def build_params(marche=None, gait_i=None, step=None, lift=None,
                         dirdeg=None, mag=1.0, rot=None, speed=None, bh=None,
                         reach=None, suivre=1):
            """(Re)create the whole Params panel. Needed by the RESET POSE
            button: PyBullet cannot WRITE to an existing slider, so the only
            way to set the pose sliders back to 0 is to recreate everything
            (the other sliders are recreated with their current value)."""
            if marche is None: marche = 1 if args.gait else 0
            if gait_i is None: gait_i = gait_names.index(gait_name)
            if step is None: step = args.step
            if lift is None: lift = args.lift
            if dirdeg is None: dirdeg = args.dir_deg
            if rot is None: rot = args.rot
            if speed is None: speed = args.speed
            if bh is None: bh = args.bh
            if reach is None: reach = config.REST_REACH
            return {
                "marche":  p.addUserDebugParameter("  walk 0/1", 0, 1, marche),
                "gait":    p.addUserDebugParameter("  gait_idx", 0, len(gait_names)-1, gait_i),
                "step":    p.addUserDebugParameter("  step_length", 0, 150, step),
                "lift":    p.addUserDebugParameter("  step_height", 0, 70, lift),
                "dir":     p.addUserDebugParameter("  dir_deg", -180, 180, dirdeg),
                "mag":     p.addUserDebugParameter("  move_mag 0-1", 0, 1, mag),
                "rot":     p.addUserDebugParameter("  rotation", -1, 1, rot),
                "speed":   p.addUserDebugParameter("  speed", 0, 3, speed),
                "bh":      p.addUserDebugParameter("  height_mm", 30, 160, bh),
                "reach":   p.addUserDebugParameter("  reach_mm", 60, 250, reach),
                # 6DOF body pose (solve_body_pose): deltas ON TOP of bh/reach (bh
                # stays the IK neutral reference; these sliders at 0 = unchanged
                # behavior). Active when standing AND while walking (the body
                # holds its attitude while the feet follow the gait).
                # Labels by physical direction (not x/y/z: the robot frame is
                # Y=up/Z=left, easily confused with PyBullet's Z-up).
                # Bounds = ranges measured by --pose-test (single axis, seed 42):
                # beyond them a leg clamps and the foot slips. COMBINED poses
                # clamp earlier: the IK stays safe (clamp), just less exact.
                # Always recreated at 0 (RESET POSE button).
                "pdx":     p.addUserDebugParameter("  body_forward_mm", -60, 60, 0),
                "pdy":     p.addUserDebugParameter("  body_up_mm", -65, 100, 0),
                "pdz":     p.addUserDebugParameter("  body_left_mm", -45, 45, 0),
                "proll":   p.addUserDebugParameter("  roll+=left_deg", -18, 18, 0),
                "ppitch":  p.addUserDebugParameter("  pitch+=nose_up_deg", -20, 20, 0),
                "pyaw":    p.addUserDebugParameter("  yaw+=clockwise_deg", -18, 18, 0),
                # "Hula hoop": automatic CIRCULAR oscillation (not a manual
                # slider; overrides pdx/pdz or proll/ppitch live while active).
                # trans = body draws a flat circle (feet fixed); tilt = body
                # leans in a circle (roll/pitch 90deg out of phase, like a cone).
                # Both work standing AND walking (same 6DOF pose pipeline).
                "hula_t":  p.addUserDebugParameter("  hula_trans 0/1", 0, 1, 0),
                "hula_tr": p.addUserDebugParameter("  hula_trans_radius_mm", 0, 40, 20),
                "hula_tp": p.addUserDebugParameter("  hula_trans_period_s", 0.5, 8.0, 3.0),
                "hula_i":  p.addUserDebugParameter("  hula_tilt 0/1", 0, 1, 0),
                "hula_ia": p.addUserDebugParameter("  hula_tilt_amp_deg", 0, 15, 8),
                "hula_ip": p.addUserDebugParameter("  hula_tilt_period_s", 0.5, 8.0, 3.0),
                "reset":   p.addUserDebugParameter("  RESET POSE (6 sliders to 0)", 1, 0, 0),
                "suivre":  p.addUserDebugParameter("  cam_follow 0/1", 0, 1, suivre),
                # Button (not a slider): rangeMin > rangeMax -> PyBullet shows a
                # real push button, the value read increments on every click.
                "boot":    p.addUserDebugParameter("  START UP (boot)", 1, 0, 0),
                "smart":   p.addUserDebugParameter("  STAND UP (ground->up)", 1, 0, 0),
            }
        dbg = build_params()
        print("move_mag at 0 -> no translation, only rotation stays active "
              "(set rotation != 0 to turn in place)")
        print("Body pose (body_forward/up/left, roll/pitch/yaw): "
              "active when standing AND while walking. Standing, the feet stay "
              "fixed on the ground; walking, they follow the gait and the body holds "
              "the attitude on top. roll+ = lean left, pitch+ = nose "
              "up, yaw+ = turn clockwise seen from above. IK clamped to the servo "
              "limits (SERVO_LIMITS_DEG); reachable ranges: see --pose-test. "
              "Gait + pose combined clamp earlier (approximate pose, nothing breaks).")
        print("Hula hoop: hula_trans=1 makes the body draw a horizontal circle "
              "(feet fixed), hula_tilt=1 leans it in a circle (roll/pitch 90deg out "
              "of phase, 'cone' effect). They override the matching manual sliders "
              "while active, work standing AND walking, and can be combined.")
        print("START UP button: replays the boot sequence (staggered, like the "
              "firmware) from a RANDOMLY DRAWN starting pose, to see live whether "
              "any leg position before startup makes the robot tip over.")
        gait_label_id = p.addUserDebugText(gait_name, [0, 0, 0.15], textColorRGB=[1, 1, 0.3],
                                           textSize=1.4)

    from math import cos, sin

    def gait_dir(deg):
        # No local +180 compensation: the shared gait.py::compute_foot_position
        # convention is correct (move_x=+1 = body towards +X), and an extra
        # +180 here reversed the direction (measured: dir_deg=0 -> X=-356mm
        # with it, X=+356mm without). dir_deg=0 = the robot walks towards its
        # nose (+X).
        rad = radians(deg)
        return cos(rad), sin(rad)

    def read_dbg():
        mag = p.readUserDebugParameter(dbg["mag"])
        mx, mz = gait_dir(p.readUserDebugParameter(dbg["dir"]))
        pose = {
            "dx":    p.readUserDebugParameter(dbg["pdx"]),
            "dy":    p.readUserDebugParameter(dbg["pdy"]),
            "dz":    p.readUserDebugParameter(dbg["pdz"]),
            "roll":  p.readUserDebugParameter(dbg["proll"]),
            "pitch": p.readUserDebugParameter(dbg["ppitch"]),
            "yaw":   p.readUserDebugParameter(dbg["pyaw"]),
        }
        # Hula hoop: overrides dx/dz (translation) and/or roll/pitch (tilt) with
        # a circular oscillation while the toggle is on. t_now = elapsed sim time
        # (step_count, closed over from the main loop), not wall-clock time.
        t_now = step_count / PHYS_HZ
        if p.readUserDebugParameter(dbg["hula_t"]) >= 0.5:
            w = 2 * pi / max(0.1, p.readUserDebugParameter(dbg["hula_tp"]))
            r = p.readUserDebugParameter(dbg["hula_tr"])
            pose["dx"] = r * cos(t_now * w)
            pose["dz"] = r * sin(t_now * w)
        if p.readUserDebugParameter(dbg["hula_i"]) >= 0.5:
            w2 = 2 * pi / max(0.1, p.readUserDebugParameter(dbg["hula_ip"]))
            a = p.readUserDebugParameter(dbg["hula_ia"])
            pose["roll"] = a * cos(t_now * w2)
            pose["pitch"] = a * sin(t_now * w2)
        return {
            "on": p.readUserDebugParameter(dbg["marche"]) >= 0.5,
            "gait": gait_names[int(round(p.readUserDebugParameter(dbg["gait"])))],
            "step": p.readUserDebugParameter(dbg["step"]),
            "lift": p.readUserDebugParameter(dbg["lift"]),
            "mx": mx * mag, "mz": mz * mag,  # mag=0 -> zero direction -> no translation (pure rotation OK)
            "rot": p.readUserDebugParameter(dbg["rot"]),
            "speed": p.readUserDebugParameter(dbg["speed"]),
            "bh": p.readUserDebugParameter(dbg["bh"]),
            "reach": p.readUserDebugParameter(dbg["reach"]),
            "pose": pose,
            "follow": p.readUserDebugParameter(dbg["suivre"]) >= 0.5,
        }

    BOOT_STAGGER_MS = 120.0
    BOOT_FALL_TILT = 55.0
    # Zigzag order (L1,R1,R2,L2,L3,R3, alternating sides) tested and REJECTED:
    # compared with the sequential order on the same 30 random poses (fixed
    # seed), it tips MORE (max 30.1deg vs 27.3deg, worse on 17/30 trials vs
    # better on 9/30). Sequential order kept.
    BOOT_LEG_ORDER = [config.LEG_INDEX[l] for l in ("L1", "L2", "L3", "R1", "R2", "R3")]

    def play_boot_sequence(bh_now):
        """Replay live, in the already open GUI window, the firmware's
        staggered boot sequence, starting from a RANDOM pose (where the legs
        were before the power cut is unknown). Leg by leg (3 joints
        together), in BOOT_LEG_ORDER."""
        print("--- Boot sequence (random start, order L1 L2 L3 R1 R2 R3) ---")
        before = random_wire_pose()
        target = rest_wire()   # the firmware's real target (rest pose)
        q_before = wire_to_joints(before, bh_now)
        q_target = wire_to_joints(target, bh_now)
        for k, ji in enumerate(jidx):
            p.resetJointState(robot, ji, q_before[k])
        cur = list(q_before)
        p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                    targetPositions=cur, forces=[MAX_TORQUE] * 18)
        for _ in range(int(PHYS_HZ * 0.5)):   # visible pause on the starting pose
            p.stepSimulation(); time.sleep(1.0 / PHYS_HZ)

        max_tilt = 0.0
        for leg_idx in BOOT_LEG_ORDER:
            for j in (leg_idx * 3, leg_idx * 3 + 1, leg_idx * 3 + 2):
                cur[j] = q_target[j]
            p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                        targetPositions=cur, forces=[MAX_TORQUE] * 18)
            for _ in range(max(1, int(PHYS_HZ * BOOT_STAGGER_MS / 1000))):
                p.stepSimulation()
                _, orn = p.getBasePositionAndOrientation(robot)
                r, pt, _ = p.getEulerFromQuaternion(orn)
                max_tilt = max(max_tilt, abs(degrees(r)), abs(degrees(pt)))
                time.sleep(1.0 / PHYS_HZ)

        pos, _ = p.getBasePositionAndOrientation(robot)
        tombe = max_tilt >= BOOT_FALL_TILT
        print(f"Boot done: max tilt={max_tilt:.1f}deg  final height={pos[2]*1000:.1f}mm"
              + ("  -> FELL" if tombe else "  -> held"))

    GROUND_BH = 0.0
    STAND_MS = 1500.0

    def play_smart_boot_sequence(bh_target):
        """Candidate sequence: RANDOM start -> neutral pose on the ground
        (GROUND_BH, leg by leg, BOOT_LEG_ORDER) -> SIMULTANEOUS rise of the
        6 legs up to bh_target. Compare visually with the START UP button
        (staggered, straight to the standing pose)."""
        print("--- GROUND-THEN-RISE boot sequence (random start) ---")
        before = random_wire_pose()
        q_before = wire_to_joints(before, bh_target)
        for k, ji in enumerate(jidx):
            p.resetJointState(robot, ji, q_before[k])
        cur = list(q_before)
        p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                    targetPositions=cur, forces=[MAX_TORQUE] * 18)
        for _ in range(int(PHYS_HZ * 0.5)):
            p.stepSimulation(); time.sleep(1.0 / PHYS_HZ)

        max_tilt = 0.0

        def sample_tilt():
            nonlocal max_tilt
            _, orn = p.getBasePositionAndOrientation(robot)
            r, pt, _ = p.getEulerFromQuaternion(orn)
            max_tilt = max(max_tilt, abs(degrees(r)), abs(degrees(pt)))

        ground_wires, inv, clp = wires_at_height(GROUND_BH)
        q_ground = wire_to_joints(ground_wires, GROUND_BH)
        for leg_idx in BOOT_LEG_ORDER:
            for j in (leg_idx * 3, leg_idx * 3 + 1, leg_idx * 3 + 2):
                cur[j] = q_ground[j]
            p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                        targetPositions=cur, forces=[MAX_TORQUE] * 18)
            for _ in range(max(1, int(PHYS_HZ * BOOT_STAGGER_MS / 1000))):
                p.stepSimulation(); sample_tilt(); time.sleep(1.0 / PHYS_HZ)

        n_ramp = max(1, int(PHYS_HZ * STAND_MS / 1000))
        for step in range(n_ramp):
            t = step / (n_ramp - 1) if n_ramp > 1 else 1.0
            bh_now = GROUND_BH + (bh_target - GROUND_BH) * t
            wires_now, inv2, clp2 = wires_at_height(bh_now)
            inv, clp = inv or inv2, clp or clp2
            p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                        targetPositions=wire_to_joints(wires_now, bh_now),
                                        forces=[MAX_TORQUE] * 18)
            p.stepSimulation(); sample_tilt(); time.sleep(1.0 / PHYS_HZ)

        pos, _ = p.getBasePositionAndOrientation(robot)
        tombe = max_tilt >= BOOT_FALL_TILT
        print(f"Ground-then-rise boot done: max tilt={max_tilt:.1f}deg  "
              f"final height={pos[2]*1000:.1f}mm"
              + ("  -> FELL" if tombe else "  -> held")
              + ("  -> IK OUT OF REACH on the ground" if inv else "")
              + ("  -> IK SATURATED (clamp) on the ground" if clp else ""))

    def transition_reach(bh_now, from_wires, to_reach):
        """Move each leg, one at a time (BOOT_LEG_ORDER), from its current
        position to the new reach. Avoids an instant foot slide that can jam
        or strain the leg if the reach changes while the robot stands still
        (seen in the sim: without this, the IK jumps straight to the new
        position)."""
        to_wires = []
        for i in range(6):
            foot = get_rest_foot_position(i, bh_now, to_reach)
            r = solve_leg(i, foot, bh_now)
            to_wires += [r["coxa_deg"], r["femur_deg"], r["tibia_deg"]]
        q_from = wire_to_joints(from_wires, bh_now)
        q_to = wire_to_joints(to_wires, bh_now)
        cur = list(q_from)
        p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                    targetPositions=cur, forces=[MAX_TORQUE] * 18)
        for leg_idx in BOOT_LEG_ORDER:
            for j in (leg_idx * 3, leg_idx * 3 + 1, leg_idx * 3 + 2):
                cur[j] = q_to[j]
            p.setJointMotorControlArray(robot, jidx, p.POSITION_CONTROL,
                                        targetPositions=cur, forces=[MAX_TORQUE] * 18)
            for _ in range(max(1, int(PHYS_HZ * BOOT_STAGGER_MS / 1000))):
                p.stepSimulation(); time.sleep(1.0 / PHYS_HZ)
        return to_wires

    last_boot_val = p.readUserDebugParameter(dbg["boot"]) if dbg else 0
    last_smart_val = p.readUserDebugParameter(dbg["smart"]) if dbg else 0
    last_reset_val = p.readUserDebugParameter(dbg["reset"]) if dbg else 0
    idle_reach = config.REST_REACH
    last_idle_wires = list(wires)

    mx, mz = gait_dir(args.dir_deg)
    freq = config.GAIT_FREQUENCIES.get(gait_name, 2.0)

    t_gait = 0.0
    dt_ctrl = 1.0 / CTRL_HZ
    steps_per_ctrl = PHYS_HZ // CTRL_HZ
    n_steps = PHYS_HZ * 3 if args.test else None
    step_count = 0
    last_report = time.time()

    try:
        while n_steps is None or step_count < n_steps:
            if step_count % steps_per_ctrl == 0:
                bh_live = args.bh
                if args.test:
                    if args.gait:
                        t_gait = (t_gait + dt_ctrl * args.speed * freq * 0.5) % 1.0
                        feet = compute_all_foot_positions(
                            gait_name, t_gait, args.step, args.lift,
                            move_x=mx, move_z=mz, rotation=args.rot,
                            body_height=bh_live)
                        wires = []
                        for i in range(6):
                            r = solve_leg(i, feet[i], bh_live)
                            wires += [r["coxa_deg"], r["femur_deg"], r["tibia_deg"]]
                else:
                    d = read_dbg()
                    bh_live = d["bh"]
                    boot_val = p.readUserDebugParameter(dbg["boot"])
                    if boot_val != last_boot_val:
                        last_boot_val = boot_val
                        play_boot_sequence(bh_live)
                    smart_val = p.readUserDebugParameter(dbg["smart"])
                    if smart_val != last_smart_val:
                        last_smart_val = smart_val
                        play_smart_boot_sequence(bh_live)
                    reset_val = p.readUserDebugParameter(dbg["reset"])
                    if reset_val != last_reset_val:
                        # RESET POSE: recreate the whole panel (pose sliders go
                        # back to 0, the others keep their current value).
                        dir_raw = p.readUserDebugParameter(dbg["dir"])
                        mag_raw = p.readUserDebugParameter(dbg["mag"])
                        p.removeAllUserParameters()
                        dbg = build_params(
                            marche=1 if d["on"] else 0,
                            gait_i=gait_names.index(d["gait"]),
                            step=d["step"], lift=d["lift"],
                            dirdeg=dir_raw, mag=mag_raw,
                            rot=d["rot"], speed=d["speed"],
                            bh=d["bh"], reach=d["reach"],
                            suivre=1 if d["follow"] else 0)
                        last_boot_val = p.readUserDebugParameter(dbg["boot"])
                        last_smart_val = p.readUserDebugParameter(dbg["smart"])
                        last_reset_val = p.readUserDebugParameter(dbg["reset"])
                        d = read_dbg()   # re-read everything, pose now at 0
                    if d["on"]:
                        freq = config.GAIT_FREQUENCIES.get(d["gait"], 2.0)
                        t_gait = (t_gait + dt_ctrl * d["speed"] * freq * 0.5) % 1.0
                        feet = compute_all_foot_positions(
                            d["gait"], t_gait, d["step"], d["lift"],
                            move_x=d["mx"], move_z=d["mz"], rotation=d["rot"],
                            body_height=bh_live, reach=d["reach"])
                        idle_reach = d["reach"]   # stays in sync: no jump when walking stops
                        # Body pose held WHILE walking: the feet follow the gait
                        # trajectory (world coords), the body holds the commanded
                        # attitude on top (feet_world = gait output instead of
                        # rest). Deltas at 0 = exact identity = plain gait.
                        # Gait amplitude + pose combined can clamp earlier (IK
                        # stays safe, just approximate).
                        wires, _, _ = _pose_wires(d["pose"], bh_live,
                                                  feet_world=feet)
                    elif abs(d["reach"] - idle_reach) > 0.5:
                        # Reach changed while standing: leg-by-leg transition instead
                        # of an instant jump (seen in the sim: that jams/strains).
                        wires = transition_reach(bh_live, last_idle_wires, d["reach"])
                        idle_reach = d["reach"]
                    else:
                        # walking off: hold the 6DOF body pose set by the
                        # body_*/roll/pitch/yaw sliders, ON TOP of the rest
                        # position at the current height/reach (all sliders at 0
                        # -> plain rest pose, exact round trip checked by
                        # --pose-test).
                        wires, _, _ = _pose_wires(d["pose"], bh_live, idle_reach)
                    last_idle_wires = wires
                drive(wire_to_joints(wires, bh_live))
            p.stepSimulation()
            step_count += 1
            if not args.test:
                time.sleep(1.0 / PHYS_HZ)
                if d["follow"] if not args.test else False:
                    cam = p.getDebugVisualizerCamera()
                    pos, _ = p.getBasePositionAndOrientation(robot)
                    p.resetDebugVisualizerCamera(cam[10], cam[8], cam[9], pos)
                if time.time() - last_report > 2.0:
                    pos, orn = p.getBasePositionAndOrientation(robot)
                    r, pt, _ = p.getEulerFromQuaternion(orn)
                    print(f"body: h={pos[2]*1000:6.1f} mm  "
                          f"roll={degrees(r):5.1f}deg  pitch={degrees(pt):5.1f}deg  "
                          f"gait={d['gait']}  walking={'yes' if d['on'] else 'no'}")
                    gait_label_id = p.addUserDebugText(
                        d["gait"] + (" (stopped)" if not d["on"] else ""),
                        [pos[0], pos[1], pos[2] + 0.15],
                        textColorRGB=[1, 1, 0.3], textSize=1.4,
                        replaceItemUniqueId=gait_label_id)
                    last_report = time.time()
    except KeyboardInterrupt:
        pass
    except p.error:
        print("PyBullet window closed.")
        return

    if args.test:
        pos, orn = p.getBasePositionAndOrientation(robot)
        r, pt, _ = p.getEulerFromQuaternion(orn)
        h = pos[2] * 1000
        tilt = max(abs(degrees(r)), abs(degrees(pt)))
        dx = pos[0] * 1000
        # standing = close to the requested height (+ the radius of the foot ball)
        ok = abs(h - (args.bh + config.FOOT_RADIUS_MM)) < 30 and tilt < 12
        print(f"TEST: h={h:.1f} mm  max tilt={tilt:.1f}deg  X={dx:+.1f} mm  "
              f"-> {'OK (standing)' if ok else 'FAILED (fell/collapsed)'}")
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
