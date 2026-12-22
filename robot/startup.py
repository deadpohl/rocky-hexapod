# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
startup.py -- STAND UP sequence (ground -> raised) and the other posture moves.

Every pose comes from the IK (ik_pose): a body height and a distance from the
hip to the foot. Ground pose: the body lies on the floor, the feet as close as
the legs allow (GROUND_REACH_MM).

The firmware (esp32_hexapod.ino) has NO sequencing logic: it just executes
what it receives (uniform smoothing at 200Hz). Leg-by-leg staging, timing and
pauses all live here, on the Pi.

Sequence:
  1) the legs reach the ground pose, the body still lying on the floor;
  2) the body rises, the feet fixed on the ground;
  3) one small step per tripod brings the feet from GROUND_REACH_MM to
     REST_REACH, which is out of reach while the body lies on the floor.

Works with SerialServoDriver (ESP32): set_leg_angles(...) + commit().
"""
import time
from math import hypot

from config import (
    LEG_MOUNTS, LEG_INDEX, SERVO_TRIM_DEG,
    REST_COXA_DEG, REST_FEMUR_DEG, REST_TIBIA_DEG, BODY_HEIGHT_DEFAULT, REST_REACH,
)
from robot_state import write_state
from fk import fk_leg
from ik import solve_leg, get_rest_foot_position

LEGS = [m[4] for m in LEG_MOUNTS]
# Tripod grouping (the A/B "group" field of LEG_MOUNTS, used by the whole
# walking pipeline), reused here to lift/place at most 3 legs at a time in
# _reposition_tripod (never all 6 in the air, the base always stays stable).
TRIPOD_A = [m[4] for m in LEG_MOUNTS if m[3] == "A"]
TRIPOD_B = [m[4] for m in LEG_MOUNTS if m[3] == "B"]

BOOT_HZ = 50
GROUND_BODY_HEIGHT_MM = 20.0   # lowest point under the hip axes: the coxa servos, upside down
GROUND_REACH_MM = max(160.0, float(REST_REACH))   # as close as possible with the body on the
#                                ground (femur at 95 deg; it touches the coxa at 99)
SIT_BODY_HEIGHT_MM = 17.0      # 3 mm BELOW the ground pose: the body touches the floor before
#                                the end of the move, so it does not drop when the servos relax
REPOSITION_MIN_MM = 1.0        # closer than this, the foot is already in place: do not lift it
TALL_BODY_HEIGHT_MM = 200.0    # "tall" pose (demo)


def rest_pose(legs=None):
    """Wire degrees (coxa, femur, tibia) of the STANDING rest pose, per leg."""
    return {
        label: (
            REST_COXA_DEG + SERVO_TRIM_DEG[f"{label}_coxa"],
            REST_FEMUR_DEG + SERVO_TRIM_DEG[f"{label}_femur"],
            REST_TIBIA_DEG + SERVO_TRIM_DEG[f"{label}_tibia"],
        )
        for label in (legs if legs is not None else LEGS)
    }


def ik_pose(body_height, reach, legs=None):
    """Wire degrees of each leg: hip axes at body_height above the ground, foot
    on the ground in line with the hip, `reach` mm away."""
    out = {}
    for label in (legs if legs is not None else LEGS):
        i = LEG_INDEX[label]
        r = solve_leg(i, get_rest_foot_position(i, body_height, reach), body_height)
        out[label] = (r["coxa_deg"], r["femur_deg"], r["tibia_deg"])
    return out


def ground_pose_measured(legs=None):
    """"Ground" pose: body on the floor, feet at GROUND_REACH_MM. (The name dates
    from an older body, where it was measured by eye.)"""
    return ik_pose(GROUND_BODY_HEIGHT_MM, GROUND_REACH_MM, legs)


def ground_pose(margin_deg=None, legs=None, tibia_extra_deg=0.0):
    """Same as ground_pose_measured(). The margins are ignored, kept for older
    scripts."""
    return ground_pose_measured(legs)


def sit_pose(legs=None):
    """Last pose of sit_down() and sit_down_theatrical(), see SIT_BODY_HEIGHT_MM."""
    return ik_pose(SIT_BODY_HEIGHT_MM, GROUND_REACH_MM, legs)


def tall_pose(margin_deg=None, legs=None):
    """"Tall" pose (demo): feet at REST_REACH, body at TALL_BODY_HEIGHT_MM.
    margin_deg is ignored."""
    return ik_pose(TALL_BODY_HEIGHT_MM, REST_REACH, legs)


def _send(driver, wires):
    for label, angles in wires.items():
        driver.set_leg_angles(label, *angles, smooth=False)
    if hasattr(driver, "commit"):
        driver.commit()


def _lift_wires_foot_fixed(start_wires, end_wires, t, body_height=None):
    """Wire angles at time t (0..1) between two poses, keeping the foot
    REALLY FIXED on the ground (X/Z unchanged): only its software height Y
    rises, via IK at a CONSTANT body_height (fk.py/ik.py, same convention as
    the rest of the project: body_height=BODY_HEIGHT_DEFAULT as a fixed
    reference, never varied, see solve_body_pose(dy=...)).

    Fixes feet sliding inward on the ground while standing up: a LINEAR WIRE
    ANGLE interpolation between ground_pose_measured() and rest_pose()
    guarantees nothing about the foot position. Checked by FK over the whole
    trajectory: the commanded horizontal reach went from 190 mm (ground
    pose) to 135 mm (REST_REACH), a 55 mm pull toward the body during the
    whole rise, exactly the slide observed. With this function the commanded
    horizontal travel is 0.0 mm: the foot stays put, only the body rises."""
    bh = body_height if body_height is not None else BODY_HEIGHT_DEFAULT
    out = {}
    for label, start in start_wires.items():
        i = LEG_INDEX[label]
        fx, fy0, fz = fk_leg(i, *start, bh)["foot"]
        _, fy1, _ = fk_leg(i, *end_wires[label], bh)["foot"]
        fy = fy0 + (fy1 - fy0) * t
        r = solve_leg(i, (fx, fy, fz), bh)
        out[label] = (r["coxa_deg"], r["femur_deg"], r["tibia_deg"])
    return out


def _foot_positions(wires, legs, body_height=None):
    """3D foot position (FK, see _lift_wires_foot_fixed) of each leg in
    `legs`, from a dict of wire angles {label: (coxa,femur,tibia)}."""
    bh = body_height if body_height is not None else BODY_HEIGHT_DEFAULT
    return {label: fk_leg(LEG_INDEX[label], *wires[label], bh)["foot"] for label in legs}


def _reposition_tripod(driver, moving_legs, held_wires, foot_from, foot_to,
                        hz, seg_s=0.5, lift_mm=35.0, body_height=None):
    """Moves ONLY `moving_legs` (lifted, sine lift arc) from foot_from to
    foot_to, WHILE all other legs of `held_wires` are held EXACTLY at their
    current value (on the ground, still: no sliding, they carry all the
    weight). Never more than half of the active legs in the air at once (the
    caller splits `moving_legs` by tripod group, see TRIPOD_A/B): same
    stability principle as a normal walking step, but in place.

    ground_pose_measured()/ground_pose() and rest_pose() do NOT have the
    same horizontal reach (measured: ~190 mm crouched vs 135 mm=REST_REACH
    standing, see _lift_wires_foot_fixed), so the foot really has to move
    inward between the two poses. DRAGGING it on the ground would bring back
    the sliding bug; this does it with a REAL lift (like a step) while the
    opposite tripod keeps carrying the body."""
    from math import sin, pi
    bh = body_height if body_height is not None else BODY_HEIGHT_DEFAULT
    n = max(1, int(seg_s * hz))
    for step in range(1, n + 1):
        t = step / n
        current = dict(held_wires)
        for label in moving_legs:
            fx0, fy0, fz0 = foot_from[label]
            fx1, fy1, fz1 = foot_to[label]
            fx = fx0 + (fx1 - fx0) * t
            fz = fz0 + (fz1 - fz0) * t
            fy = fy0 + (fy1 - fy0) * t + sin(t * pi) * lift_mm
            r = solve_leg(LEG_INDEX[label], (fx, fy, fz), bh)
            current[label] = (r["coxa_deg"], r["femur_deg"], r["tibia_deg"])
        _send(driver, current)
        time.sleep(1.0 / hz)


def _reposition_reach(driver, active, wires_now, wires_target, hz, seg_s=0.5, lift_mm=35.0):
    """Moves the foot of EACH active leg in or out from its current reach (FK
    of wires_now) to that of wires_target, BY TRIPOD (group A first, then
    group B, never both at once), see _reposition_tripod. Returns the final
    wire angle dict (= wires_target for active legs whose group was handled,
    wires_now otherwise, e.g. a single leg tested alone)."""
    foot_from = _foot_positions(wires_now, active)
    foot_to = _foot_positions(wires_target, active)
    current = dict(wires_now)
    for group in (TRIPOD_A, TRIPOD_B):
        moving = [l for l in active if l in group and hypot(foot_to[l][0] - foot_from[l][0],
                                                            foot_to[l][2] - foot_from[l][2]) > REPOSITION_MIN_MM]
        if not moving:
            continue
        _reposition_tripod(driver, moving, current, foot_from, foot_to, hz, seg_s, lift_mm)
        current.update({l: wires_target[l] for l in moving})
    return current


def stand_up(driver, legs=None, settle_s=0.45, lift_s=1.5, hz=BOOT_HZ):
    """Ground -> raised, STARTING FROM FULLY RELAXED: phase 1, ALL active legs
    reach the ground pose AT THE SAME TIME; phase 2, SIMULTANEOUS rise of all
    active legs to the rest pose. Needed to really lift the body off the
    ground (one leg pushing while the other 5 stay folded only tips the
    chassis, it does not rise).

    Phase 1 used to be staged leg by leg as a precaution while standing up
    failed. The real cause was the power supply shared by the 2 PCA9685
    boards (fixed with 2 dedicated buck converters), not the sequencing. The
    harsh movement that remained came from the TARGET POSE (see
    ground_pose_measured() above), not from moving all legs at once; the
    simulation agrees (simultaneous bounce ~12 mm, staged ~26 mm). Do NOT go
    back to staging here without a new reason.

    legs: subset of legs taking part (default = all 6). EXCLUDED legs (e.g.
    isolating a suspect leg) stay explicitly relaxed (no torque) for the
    whole sequence, never a stale value from the Python buffer."""
    active = legs if legs is not None else LEGS
    ground = ground_pose_measured(legs=active)
    rest = rest_pose(legs=active)

    for label in LEGS:
        driver.relax_leg(label)   # syncs the Python buffer to the sentinel,
                                   # ALL legs, including those excluded from
                                   # `active`: they must stay without torque for
                                   # the whole sequence, not just at the start.

    # Phase 1: all active legs reach the ground AT THE SAME TIME.
    # Resent ~0.4 s after the first send: safety net against a brief supply
    # dip at the current peak (seen on L3, femur near its extreme: the
    # firmware sends the right command but the servo sometimes loses torque
    # right after). +1° offset on the resend: otherwise the firmware writes
    # nothing (target unchanged -> blocked by anti-jitter), so an identical
    # resend would have no effect.
    for label in active:
        driver.set_leg_angles(label, *ground[label])
    driver.commit()
    time.sleep(0.4)
    for label in active:
        coxa, femur, tibia = ground[label]
        driver.set_leg_angles(label, coxa, femur + 1.0, tibia + 1.0)
    driver.commit()
    time.sleep(max(0.0, settle_s - 0.4))

    # Phase 2: SIMULTANEOUS rise of all active legs, ground -> rest, foot
    # fixed on the ground (X/Z unchanged, see _lift_wires_foot_fixed), NOT a
    # linear wire angle interpolation (that slid the feet 55 mm toward the
    # body during the rise).
    n = max(1, int(lift_s * hz))
    current = ground
    for step in range(1, n + 1):
        t = step / n
        current = _lift_wires_foot_fixed(ground, rest, t)
        _send(driver, current)
        time.sleep(1.0 / hz)

    # Phase 3: at full height, ground_pose_measured() and rest_pose() do NOT
    # have the same horizontal reach (measured: ~190 mm crouched vs 135 mm
    # standing). Phase 2 kept the foot at its GROUND reach (190 mm), so the
    # body is at the right height but the legs are still spread: bring them
    # in BY TRIPOD (never all 6 legs in the air, see _reposition_reach)
    # rather than dragging the feet, to reach the real rest_pose().
    _reposition_reach(driver, active, current, rest, hz)

    # "Standing" state saved only if all 6 legs took part: a partial test
    # (one leg isolated) must not claim the whole robot is standing.
    if set(active) == set(LEGS):
        write_state(True)


def stand_up_theatrical(driver, legs=None, unfold_pause_s=0.6,
                         settle_s=0.45, lift_s=1.5, hz=BOOT_HZ, leg_order=None):
    """Show variant of stand_up() ("theatrical wake-up" for videos): phase 1
    (ground pose, legs NOT loaded yet, body still on the ground) is staged
    ONE LEG AT A TIME with a pause between each, instead of all at once:
    "the creature unfolds its legs one by one".

    Phase 2 (the real rise, the body lifts) stays SIMULTANEOUS, as in
    stand_up(). Do NOT stage that phase: one leg pushing while the other 5
    stay folded just tips the chassis, it does not lift the body.

    The eye (robot_state.write_state, read by display/skins.py) lights up at
    the START, before the first leg moves: it "comes alive" before the legs
    move, not only once standing."""
    active = legs if legs is not None else LEGS
    order = leg_order if leg_order is not None else list(active)
    ground = ground_pose(legs=active)
    rest = rest_pose(legs=active)

    for label in LEGS:
        driver.relax_leg(label)

    write_state(True)

    for label in order:
        coxa, femur, tibia = ground[label]
        driver.set_leg_angles(label, coxa, femur, tibia)
        driver.commit()
        time.sleep(settle_s)
        # same supply-dip safety net as stand_up() (+1° resend, see there
        # for why): less critical here (one leg at a time = smaller current
        # peak), but free to keep.
        driver.set_leg_angles(label, coxa, femur + 1.0, tibia + 1.0)
        driver.commit()
        time.sleep(unfold_pause_s)

    n = max(1, int(lift_s * hz))
    current = ground
    for step in range(1, n + 1):
        t = step / n
        current = _lift_wires_foot_fixed(ground, rest, t)
        _send(driver, current)
        time.sleep(1.0 / hz)

    # Phase 3: same reach adjustment by tripod as stand_up(), see there for
    # why (ground_pose() != rest_pose() in horizontal reach).
    _reposition_reach(driver, active, current, rest, hz)

    if set(active) == set(LEGS):
        write_state(True)


def sit_down(driver, legs=None, lower_s=1.5, hz=BOOT_HZ, from_wires=None):
    """Reverse of stand_up(): rest (standing) -> ground, GENTLE DESCENT
    (simultaneous interpolation on all active legs, like stand_up() phase 2
    in reverse), THEN each leg relaxed once the ground pose is reached,
    instead of an abrupt relax() from standing that drops the robot.

    Final pose = ground_pose_measured(). A pose computed from the upper
    SERVO_LIMITS_DEG bound minus a margin aimed at ~104-123° wire after the
    SER0066 recalibration (upper femur limit up by ~30-45°), FAR beyond the
    real ground pose measured by eye (79° on L1): the servo cannot get
    there, stalls somewhere unpredictable, and the relax happens with the
    chassis still in the air, so it drops. The measured pose is reachable
    AND it is exactly the one stand_up() lifts the body from, so the descent
    is the exact reverse of the rise.

    from_wires: ACTUAL start pose {label: (coxa, femur, tibia)}.
    None -> rest_pose().

    This parameter exists because the robot no longer necessarily returns to
    the rest pose when it stops walking (see main.py::control_step, STOP
    block: the feet now stay where they are). Starting from a hard-coded
    rest_pose() while the legs are elsewhere starts Phase 0 from a wrong
    position (on the real robot it refused to lie down until moved a bit
    first). _reposition_reach() already moves the feet from any reach, by
    tripod with the foot LIFTED (so no sliding)."""
    active = legs if legs is not None else LEGS
    rest = from_wires if from_wires is not None else rest_pose(legs=active)
    ground = sit_pose(legs=active)

    # Phase 0: rest_pose() (135 mm reach) and ground_pose_measured() (~190 mm)
    # do not have the same footprint (as in stand_up(), see there): first
    # spread the legs to the ground reach BY TRIPOD, at FULL HEIGHT (nothing
    # lowers yet). No foot ever drags, at least 3 legs always on the ground.
    full_height_wide_reach = _lift_wires_foot_fixed(ground, rest, 1.0)
    current = _reposition_reach(driver, active, rest, full_height_wide_reach, hz)

    # Phase 1: descent, foot fixed at that reach (already right, see Phase 0)
    # while the height decreases: same mechanism as stand_up() phase 2, in
    # reverse.
    n = max(1, int(lower_s * hz))
    for step in range(1, n + 1):
        t = step / n
        current = _lift_wires_foot_fixed(full_height_wide_reach, ground, t)
        _send(driver, current)
        time.sleep(1.0 / hz)

    for label in LEGS:
        driver.relax_leg(label)
    driver.commit()

    if set(active) == set(LEGS):
        write_state(False)


def sit_down_theatrical(driver, legs=None, fold_pause_s=0.6, lower_s=1.5,
                         hz=BOOT_HZ, leg_order=None, from_wires=None):
    """Show variant of sit_down() (counterpart of the "theatrical wake-up"
    for videos): the actual descent (rest -> ground, the body lowers) stays
    SIMULTANEOUS, as in sit_down(), same mechanical constraint as
    stand_up_theatrical() (one leg cannot lower the body alone). Once on
    the ground the legs RELAX ONE BY ONE: "the creature slowly shuts down"
    instead of a uniform power-off.

    The eye (robot_state.write_state) starts turning off at the START,
    before any movement, mirroring stand_up_theatrical() where it lights up
    before the first leg move."""
    active = legs if legs is not None else LEGS
    order = leg_order if leg_order is not None else list(active)
    # from_wires: actual start pose, see sit_down() (same reason).
    rest = from_wires if from_wires is not None else rest_pose(legs=active)
    ground = sit_pose(legs=active)

    write_state(False)

    # Phase 0: same reach adjustment by tripod as sit_down(), at full
    # height, before starting to lower (see there).
    full_height_wide_reach = _lift_wires_foot_fixed(ground, rest, 1.0)
    current = _reposition_reach(driver, active, rest, full_height_wide_reach, hz)

    n = max(1, int(lower_s * hz))
    for step in range(1, n + 1):
        t = step / n
        current = _lift_wires_foot_fixed(full_height_wide_reach, ground, t)
        _send(driver, current)
        time.sleep(1.0 / hz)

    for label in order:
        driver.relax_leg(label)
        driver.commit()
        time.sleep(fold_pause_s)

    if set(active) == set(LEGS):
        write_state(False)


def boot_sequence(driver, relax_wait=10.0, **kwargs):
    """Relax (legs free, limp) -> pause -> STAND UP (ground -> raised)."""
    print(f"Relax... (pause {relax_wait:.0f}s)")
    driver.relax()
    write_state(False)
    time.sleep(relax_wait)
    print("STAND UP (ground -> raised)...")
    stand_up(driver, **kwargs)
    print("Standing.")


def boot_sequence_theatrical(driver, relax_wait=2.0, **kwargs):
    """Show variant of boot_sequence(), see stand_up_theatrical(). Shorter
    default relax_wait (2 s, not 10 s): the suspense comes from the legs
    unfolding one by one, not from a long still pause."""
    print(f"Relax... (pause {relax_wait:.0f}s)")
    driver.relax()
    write_state(False)
    time.sleep(relax_wait)
    print("THEATRICAL WAKE-UP (legs one by one)...")
    stand_up_theatrical(driver, **kwargs)
    print("Standing.")


if __name__ == "__main__":
    # Dry run (mock): sends nothing to the servos, only checks the sequence.
    from serial_driver import SerialServoDriver
    from robot_state import is_standing
    drv = SerialServoDriver(mock=True)
    print("boot_sequence() in mock mode (relax -> pause -> ground -> raised)...")
    boot_sequence(drv, relax_wait=1.0)
    print(f"State after boot_sequence(): standing={is_standing()}")
    print("sit_down() in mock mode (rest -> ground -> relax)...")
    sit_down(drv, lower_s=0.2)
    print(f"State after sit_down(): standing={is_standing()}")
    print("OK.")
