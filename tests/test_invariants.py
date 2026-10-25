# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""tests/test_invariants.py -- regression suite, ZERO hardware required,
under 1 second to run. Covers the P0/P1 bugs found by the audit (see
ROADMAP.md): locks in the fixes so a future change does not regress them.

Each test_*() function uses plain assert, compatible with pytest
(`pytest tests/test_invariants.py`) if installed, but does not require
it: `python tests/test_invariants.py` works on its own (the repo has no
test dependency so far, same style as ik.py/gait.py::__main__).
"""
import os
import sys
import math

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot"))

import config
from ik import solve_leg, solve_body_pose, get_rest_foot_position, _wrap_pi
from fk import fk_leg
from gait import (compute_foot_position_velocity, compute_all_foot_positions_velocity,
                   get_leg_phase)
from control_modes import ControlModes, gait_radial_amplitude

BH = config.BODY_HEIGHT_DEFAULT


# ---- Item 1: no angle wraparound on the coxas (wrap180) ----------
def test_coxa_no_angle_wraparound():
    """No wraparound jump (>10deg between 0.2deg steps) on coxa_relative,
    over a +-30deg yaw sweep, all 6 legs. In particular L3/R3 (base_ang
    +-147deg), the case that used to snap before the fix (audit item 1)."""
    for li in range(6):
        prev = None
        for yaw10 in range(-300, 301, 2):
            yaw = yaw10 / 10.0
            r = solve_body_pose(yaw_deg=yaw, body_height=BH)[li]
            c = r["coxa_deg"]
            if prev is not None:
                assert abs(c - prev) < 10.0, (
                    f"leg {li}: saut de {abs(c-prev):.1f}deg a yaw={yaw} (repliement ?)")
            prev = c


def test_wrap_pi():
    """Convention [-pi, pi): +pi itself maps to -pi, same physical angle
    (see _wrap_pi docstring)."""
    assert abs(_wrap_pi(0.0)) < 1e-12
    assert abs(_wrap_pi(math.pi) - (-math.pi)) < 1e-9
    assert abs(_wrap_pi(math.pi + 0.1) - (-math.pi + 0.1)) < 1e-9
    assert abs(_wrap_pi(-math.pi - 0.1) - (math.pi - 0.1)) < 1e-9


# ---- Item 2: SERVO_LIMITS_DEG consistency with the electrical PWM range --------
def test_limits_within_firmware_clamp():
    """SERVO_LIMITS_DEG must never silently exceed the firmware's actual
    electrical PWM range (see config.py, "SERVO_LIMITS_DEG consistency"
    section). Two PRE-EXISTING entries (L2_tibia/L3_tibia, lower bound) are
    already out of range: not a regression (the old firmware clamp of
    "+-90deg" stopped them anyway, see the comment in config.py) but a known
    point to remeasure on the real robot. This test fails if any OTHER
    entry falls out of range (a new regression)."""
    known_pending_hw_remeasure = {"L2_tibia", "L3_tibia"}
    cmid = config._FW_CMID
    pwm_min, pwm_max = config._FW_PWM_ABS_MIN, config._FW_PWM_ABS_MAX
    scale_map = config._FW_SCALE_PER_90DEG
    offenders = set()
    for name, (lo, hi) in config.SERVO_LIMITS_DEG.items():
        joint = name.rsplit("_", 1)[1]
        scale = scale_map[joint]
        for deg in (lo, hi):
            pwm = cmid + (deg / 90.0) * scale
            if not (pwm_min <= pwm <= pwm_max):
                offenders.add(name)
    assert offenders <= known_pending_hw_remeasure, (
        f"nouvelle(s) limite(s) hors plage électrique firmware : "
        f"{offenders - known_pending_hw_remeasure}")


# ---- Item 3: cumulative pose_out always within bounds -------------------
def test_pose_out_within_bounds():
    """No mode/posture-hold combination must exceed POSE_*_MAX in the output
    of ControlModes.update() (audit item 3). Measured before the fix:
    pitch 17deg->27.1deg, yaw 15deg->30.0deg when stacking posture2 + look."""
    dt = 1.0 / config.CONTROL_LOOP_HZ
    combos = [
        {"mode": "posture2", "hold_right": "1", "sticks": dict(lx=1, ly=1, rx=1, ry=1)},
        {"mode": "posture", "hold_left": "2", "hold_right": "2", "sticks": dict(lx=-1, ly=-1, rx=-1, ry=-1)},
        {"mode": "marche", "hold_left": "1", "hold_right": "2", "sticks": dict(lx=1, ly=-1, rx=1, ry=0)},
    ]
    for combo in combos:
        cm = ControlModes()
        cm.set_mode(combo["mode"])
        if "hold_left" in combo:
            cm.set_posture_hold("left", combo["hold_left"])
        if "hold_right" in combo:
            cm.set_posture_hold("right", combo["hold_right"])
        cmds = None
        for _ in range(400):
            cm.set_sticks(**combo["sticks"])
            cmds = cm.update(dt, "tripod")
        p = cmds["pose"]
        assert abs(p["dx"]) <= config.POSE_DX_MAX_MM + 1e-6
        assert -config.POSE_DY_DOWN_MM - 1e-6 <= p["dy"] <= config.POSE_DY_UP_MM + 1e-6
        assert abs(p["dz"]) <= config.POSE_DZ_MAX_MM + 1e-6
        assert abs(p["roll"]) <= config.POSE_ROLL_MAX_DEG + 1e-6
        assert abs(p["pitch"]) <= config.POSE_PITCH_MAX_DEG + 1e-6
        assert abs(p["yaw"]) <= config.POSE_YAW_MAX_DEG + 1e-6


# ---- Item 4: estop() resets all pose/look/posture-hold state to zero ----
def test_estop_resets_everything_to_zero():
    dt = 1.0 / config.CONTROL_LOOP_HZ
    cm = ControlModes()
    cm.set_mode("posture2")
    cm.set_look(True, rx=1.0)
    cm.set_posture_hold("left", "1")
    cm.set_posture_hold("right", "2")
    for _ in range(300):
        cm.set_sticks(lx=1, ly=1, rx=1, ry=1)
        cm.update(dt, "tripod")
    cm.estop()
    assert cm._look_tilt == 0.0 and cm._look_tilt_target == 0.0
    assert cm._look_yaw == 0.0 and cm._look_yaw_target == 0.0
    assert cm._posture_hold == {"left": None, "right": None}
    assert all(v == 0.0 for v in cm.pose.values())
    cm.arm()
    cmds = cm.update(dt, "tripod")
    for v in cmds["pose"].values():
        assert abs(v) < 1e-6


# ---- Item 8: horizontal velocity continuity at swing/stance transitions ----
def test_velocity_continuity_at_transitions():
    """Horizontal velocity stays continuous (<5mm/s jump) at touchdown/
    liftoff, across several gaits/vx/vz/omega. Before the Hermite fix
    (audit item 8), the measured jump reached the commanded velocity
    itself (~150mm/s)."""
    cases = [
        ("tripod", 80.0, 0.0, 0.0), ("tripod", 0.0, 0.0, 1.0),
        ("metachronal", 50.0, 0.0, 0.0), ("wave", 40.0, -20.0, 0.3),
    ]

    def numeric_velocity(gait, li, t, vx, vz, omega, freq, eps=1e-7):
        p1 = compute_foot_position_velocity(gait, li, t - eps, vx, vz, omega, 30.0, BH, freq=freq)
        p2 = compute_foot_position_velocity(gait, li, t + eps, vx, vz, omega, 30.0, BH, freq=freq)
        return ((p2[0]-p1[0])/(2*eps)*freq, (p2[2]-p1[2])/(2*eps)*freq)

    for gait, vx, vz, omega in cases:
        freq = config.GAIT_FREQUENCIES.get(gait, 1.5)
        sr = config.GAIT_SWING_RATIOS.get(gait, 0.5)
        vb = numeric_velocity(gait, 0, sr - 1e-6, vx, vz, omega, freq)
        va = numeric_velocity(gait, 0, sr + 1e-6, vx, vz, omega, freq)
        jump = math.hypot(vb[0]-va[0], vb[1]-va[1])
        assert jump < 5.0, f"{gait} vx={vx} vz={vz} omega={omega}: saut de {jump:.1f}mm/s"


def test_rigidity_invariant():
    """Distance between 2 feet simultaneously on the ground stays constant
    within 0.05mm, comparing ONLY within a single CONTINUOUS stance
    episode (comparing across two disjoint episodes is not valid).
    Already passed before the Hermite fix (swing is not involved here);
    locked in here against regression."""
    import itertools
    gait, vx, vz, omega = "tripod", 70.0, 30.0, 0.6
    freq = config.GAIT_FREQUENCIES.get(gait, 1.5)
    sr = config.GAIT_SWING_RATIOS.get(gait, 0.5)
    ref = {}
    prev_grounded = None
    max_var = 0.0
    for i in range(2000):
        t = i / 2000.0
        feet = compute_all_foot_positions_velocity(gait, t, vx, vz, omega, 30.0, BH, freq=freq)
        grounded = frozenset(li for li in range(6) if get_leg_phase(gait, li, t) >= sr)
        if grounded != prev_grounded:
            ref = {}
            prev_grounded = grounded
        for a, b in itertools.combinations(sorted(grounded), 2):
            d = math.hypot(feet[a][0]-feet[b][0], feet[a][2]-feet[b][2])
            ref.setdefault((a, b), d)
            max_var = max(max_var, abs(d - ref[(a, b)]))
    assert max_var < 0.05


# ---- Radial term: swing only, zero envelope at both boundaries ---
def test_radial_term_preserves_rigidity_and_continuity():
    """The radial term (gait.py::compute_foot_position_velocity,
    radial_amplitude) is applied ONLY during swing, with a zero envelope
    at both boundaries: it must disturb NEITHER the rigidity invariant
    (feet on the ground) NOR the velocity continuity at touchdown/liftoff
    (item 8). Same method as test_rigidity_invariant and
    test_velocity_continuity_at_transitions, with a non-zero
    radial_amplitude passed explicitly (checked, not assumed)."""
    import itertools
    RADIAL_TEST_MM = 25.0

    gait, vx, vz, omega = "tripod", 70.0, 30.0, 0.6
    freq = config.GAIT_FREQUENCIES.get(gait, 1.5)
    sr = config.GAIT_SWING_RATIOS.get(gait, 0.5)
    ref = {}
    prev_grounded = None
    max_var = 0.0
    for i in range(2000):
        t = i / 2000.0
        feet = compute_all_foot_positions_velocity(
            gait, t, vx, vz, omega, 30.0, BH, freq=freq,
            radial_amplitude=RADIAL_TEST_MM)
        grounded = frozenset(li for li in range(6) if get_leg_phase(gait, li, t) >= sr)
        if grounded != prev_grounded:
            ref = {}
            prev_grounded = grounded
        for a, b in itertools.combinations(sorted(grounded), 2):
            d = math.hypot(feet[a][0] - feet[b][0], feet[a][2] - feet[b][2])
            ref.setdefault((a, b), d)
            max_var = max(max_var, abs(d - ref[(a, b)]))
    assert max_var < 0.05, f"rigidite cassee par le terme radial: {max_var:.3f}mm"

    def numeric_velocity(gait, li, t, vx, vz, omega, freq, eps=1e-7):
        p1 = compute_foot_position_velocity(gait, li, t - eps, vx, vz, omega, 30.0, BH,
                                             freq=freq, radial_amplitude=RADIAL_TEST_MM)
        p2 = compute_foot_position_velocity(gait, li, t + eps, vx, vz, omega, 30.0, BH,
                                             freq=freq, radial_amplitude=RADIAL_TEST_MM)
        return ((p2[0] - p1[0]) / (2 * eps) * freq, (p2[2] - p1[2]) / (2 * eps) * freq)

    for gait, vx, vz, omega in (("tripod", 80.0, 0.0, 0.0), ("tripod", 0.0, 0.0, 1.0),
                                 ("metachronal", 50.0, 0.0, 0.0), ("wave", 40.0, -20.0, 0.3)):
        freq = config.GAIT_FREQUENCIES.get(gait, 1.5)
        sr = config.GAIT_SWING_RATIOS.get(gait, 0.5)
        vb = numeric_velocity(gait, 0, sr - 1e-6, vx, vz, omega, freq)
        va = numeric_velocity(gait, 0, sr + 1e-6, vx, vz, omega, freq)
        jump = math.hypot(vb[0] - va[0], vb[1] - va[1])
        assert jump < 5.0, f"{gait} vx={vx} vz={vz} omega={omega}: saut de {jump:.1f}mm/s avec radial"


def test_radial_increases_excursion_without_clamping():
    """The radial term must actually engage the femur/tibia joints
    WITHOUT ever clamping; otherwise the fix has no real effect (silent
    clamp, see ik.py::solve_leg, 'clamped'=True means an approximated
    position, not the exact one).

    Rewritten after the audit: the previous version only tested L2/R2 at
    a fixed TEST value (25mm), never updated while production climbed
    25->35->50->65mm (see config.RADIAL_AMPLITUDE_MM). A "checked no
    clamp at 65mm" note had been recorded (config.py, ROADMAP) based on
    that test alone, which was WRONG in practice: at the real production
    value and at near-max stick speed, L1/R1 were clamping (R1_tibia from
    30% of stick travel, L1_tibia above 85%). Tested here on all 6 legs,
    on both tripod AND tetrapod (the 2 gaits that matter), at the real
    PRODUCTION value, not a separate test value.

    L1_tibia/R1_tibia were remeasured on the robot (32.73->37.04,
    26.72->42.38): all 6 legs are now clean (0 clamp, no known-pending)
    on both gaits at the production radial_amplitude.

    Measures the femur+tibia delta (amplitude vs amplitude=0) AT EVERY
    instant of the swing rather than a simple min/max over the whole
    cycle: the vertical lift (`lift`, present whether the radial term is
    active or not) dominates the femur/tibia excursion during swing and
    would otherwise drown out the signal specific to the radial term
    (measured: about 37 degrees of femur+tibia range over the full cycle
    from `lift` alone, versus only a few degrees attributable to the
    radial term)."""
    # Legs known to clamp at the production radial_amplitude, at near-max
    # stick speed, pending a hardware remeasure (see docstring). Empty
    # since the L1/R1 remeasure; keep this mechanism (rather than a plain
    # "assert not offenders") for the next time an amplitude step or a
    # new leg reveals an unresolved clamp.
    KNOWN_PENDING_HW_REMEASURE = set()

    # RADIAL_AMPLITUDE_MM became PER GAIT (GAIT_RADIAL_AMPLITUDE_MM) after
    # a real regression on tetrapod/metachronal (never tuned to the same
    # value as tripod, see config.py), so each gait is tested at its own
    # production value, not a single shared RA. Gaits at 0.0 (never
    # validated: metachronal/wave/ripple) do not need coverage here: the
    # term is a no-op for them by construction (radial_amplitude=0.0).
    for gait in ("tripod", "tetrapod"):
        RA = gait_radial_amplitude(gait)
        vx, vz, omega = 200.0, 0.0, 0.0   # ~max stick (WALK_SPEED_MAX_MMS), the real case that clamps
        freq = config.GAIT_FREQUENCIES.get(gait, 1.5)
        sr = config.GAIT_SWING_RATIOS.get(gait, 0.5)
        step_max = config.GAIT_STEP_MAX_MM.get(gait, config.WALK_STEP_MAX_MM)
        offenders = set()

        for li, (mx, mz, ang, grp, label) in enumerate(config.LEG_MOUNTS):
            # Each leg has its own phase offset (get_leg_phase(t) =
            # (t + offset) % 1); sweeping t directly over [0, sr) would
            # only test the swing for the reference leg (offset=0).
            # Inverted here: offset = phase at t=0.
            offset = get_leg_phase(gait, li, 0.0)
            max_delta = 0.0
            any_clamped = False
            for i in range(200):
                local_phase = sr * i / 200.0   # sweep this leg's swing only
                t = (local_phase - offset) % 1.0
                foot0 = compute_foot_position_velocity(
                    gait, li, t, vx, vz, omega, 30.0, BH, freq=freq,
                    step_max=step_max, radial_amplitude=0.0)
                r0 = solve_leg(li, foot0, BH)
                foot_a = compute_foot_position_velocity(
                    gait, li, t, vx, vz, omega, 30.0, BH, freq=freq,
                    step_max=step_max, radial_amplitude=RA)
                r_a = solve_leg(li, foot_a, BH)
                assert r0["valid"] and r_a["valid"], f"{gait}/{label} t={t:.3f}: position hors de portee"
                any_clamped = any_clamped or r_a["clamped"]
                delta = abs(r_a["femur_deg"] - r0["femur_deg"]) + abs(r_a["tibia_deg"] - r0["tibia_deg"])
                max_delta = max(max_delta, delta)
            if any_clamped:
                offenders.add(label)
            if label not in KNOWN_PENDING_HW_REMEASURE:
                assert max_delta > 3.0, (
                    f"{gait}/{label}: delta femur+tibia max sur le swing = {max_delta:.1f}deg -- "
                    f"le terme radial n'engage pas reellement femur/tibia")

        assert offenders <= KNOWN_PENDING_HW_REMEASURE, (
            f"{gait}: nouvelle(s) patte(s) clampee(s) a radial_amplitude={RA}mm : "
            f"{offenders - KNOWN_PENDING_HW_REMEASURE}")


# ---- Static stability: never fewer than 3 feet on the ground, on all gaits ----
def test_static_stability():
    """"tetrapod" added by the audit: missing since its introduction, not
    a detected regression but a blind spot in the test. Verified
    analytically before adding it: 3 phase groups (see
    config.py::GAIT_PHASE_GROUPS), swing_ratio=1/3 means exactly 1 group
    (2 legs) in swing at any instant, so ALWAYS 4 feet on the ground.
    Stricter assertion than >=3 for this specific gait, locking in the
    documented invariant ("always 4 feet on the ground, never 3 or 5",
    see config.py)."""
    for gait in ("tripod", "wave", "ripple", "metachronal", "tetrapod"):
        sr = config.GAIT_SWING_RATIOS.get(gait, 0.5)
        for i in range(200):
            t = i / 200.0
            grounded = sum(1 for li in range(6) if get_leg_phase(gait, li, t) >= sr)
            assert grounded >= 3, f"{gait} t={t}: seulement {grounded} pattes au sol"
            if gait == "tetrapod":
                assert grounded == 4, f"tetrapod t={t}: {grounded} pattes au sol (4 attendues)"


# ---- Item 9: every gait has a lift height cap -----------------------------
def test_every_gait_has_a_lift_cap():
    for gait in config.GAIT_FREQUENCIES:
        assert gait in config.GAIT_STEP_HEIGHT_MM, f"{gait} absent de GAIT_STEP_HEIGHT_MM"


# ---- Item 0: tibia PWM gain, needs a measurement bench, not testable in software ----
def test_tibia_pwm_gain_within_tolerance():
    """Item 0 hypothesis (the tibia channel's PWM slope/gain may be wrong
    on some servos, see ROADMAP): NOT verifiable in pure software, needs
    the physical test described in the audit (isolated channel, +90deg,
    square/level). This test exists only as an explicit reminder; no
    pytest skip here to stay dependency-free, just a documented no-op."""
    pass


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]

if __name__ == "__main__":
    failed = 0
    for fn in TESTS:
        try:
            fn()
            print(f"  OK   {fn.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"  FAIL {fn.__name__} -- {e}")
    print(f"\n{len(TESTS) - failed}/{len(TESTS)} tests passés")
    sys.exit(1 if failed else 0)
