# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Geometry of the body, calibration tools and stand-up poses.

- the calibration scripts only write in their own dict of config.py;
- physical IK: the neutral pose does not depend on the height, the IK/FK round trip is exact;
- the poses of startup.py come from the IK (ground, sitting, tall).
"""
import ast
import os
import shutil
import sys

import pytest

ROBOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot")
sys.path.insert(0, ROBOT)
sys.path.insert(0, os.path.join(ROBOT, "calibration"))

import config  # noqa: E402
import config_edit  # noqa: E402
import fk  # noqa: E402
import ik  # noqa: E402
import startup  # noqa: E402

SERVO_DICTS = ("SERVO_MAP", "SERVO_DIR", "SERVO_CALIBRATION", "SERVO_LIMITS_DEG", "SERVO_TRIM_DEG")
LEGS = [m[4] for m in config.LEG_MOUNTS]


# ---- config.py, rewritten by the calibration scripts ------------------------
def _dicts(path):
    """Literal values of the per-servo dicts of a config.py, without importing it."""
    out = {}
    for node in ast.parse(open(path, encoding="utf-8").read()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in SERVO_DICTS:
                out[node.targets[0].id] = ast.literal_eval(node.value)
    return out


@pytest.fixture
def cfg_copy(tmp_path):
    p = tmp_path / "config.py"
    shutil.copy(config_edit.CONFIG_PATH, p)
    return str(p)


def test_per_servo_dicts_are_literal():
    d = _dicts(config_edit.CONFIG_PATH)
    assert set(d) == set(SERVO_DICTS), "each per-servo dict must stay literal (rewritten with a regex)"
    for name, dct in d.items():
        assert len(dct) == 18, name


@pytest.mark.parametrize("block,name,pattern,new,expected", [
    ("SERVO_TRIM_DEG", "L1_coxa", config_edit.NUMBER, "3.25", 3.25),
    ("SERVO_DIR", "L1_coxa", r"-?1\b", "1", 1),
    ("SERVO_LIMITS_DEG", "L1_coxa", config_edit.PAIR, "(-61.50, 66.00)", (-61.5, 66.0)),
])
def test_set_entry_only_touches_its_block(cfg_copy, block, name, pattern, new, expected):
    before = _dicts(cfg_copy)
    assert config_edit.set_entry(block, name, pattern, new, path=cfg_copy)
    after = _dicts(cfg_copy)
    for b in SERVO_DICTS:
        for k in before[b]:
            assert after[b][k] == (expected if (b, k) == (block, name) else before[b][k]), (b, k)


def test_set_entry_unknown_block(cfg_copy):
    assert not config_edit.set_entry("NO_SUCH_BLOCK", "L1_coxa", config_edit.NUMBER, "1.0", path=cfg_copy)


# ---- Physical IK ------------------------------------------------------------
def test_neutral_does_not_depend_on_height():
    for i in range(6):
        assert ik._neutral_offsets(i, 60.0) == ik._neutral_offsets(i, config.BODY_HEIGHT_DEFAULT)


@pytest.mark.parametrize("bh", [40.0, 90.0, config.BODY_HEIGHT_DEFAULT, 180.0])
def test_ik_fk_round_trip_at_any_height(bh):
    checked = 0
    for i in range(6):
        target = ik.get_rest_foot_position(i, bh, config.REST_REACH)
        r = ik.solve_leg(i, target, bh)
        if r["clamped"] or not r["valid"]:
            continue
        f = fk.fk_leg(i, r["coxa_deg"], r["femur_deg"], r["tibia_deg"], bh)["foot"]
        assert max(abs(a - b) for a, b in zip(f, target)) < 0.01
        checked += 1
    if bh == config.BODY_HEIGHT_DEFAULT:
        assert checked == 6


def test_reference_pose_gives_the_hook_of_the_cad():
    """Wires at 0 (zero trims) = femur horizontal, blade square: tip of the blade
    165 mm under the knee, ball 50 mm outward and 10 mm higher."""
    if any(config.SERVO_TRIM_DEG.values()):
        pytest.skip("trims are not zero")
    f = fk.fk_leg(config.LEG_INDEX["L2"], 0.0, 0.0, 0.0, config.BODY_HEIGHT_DEFAULT)
    k, h, b = f["knee"], f["hook"], f["ball"]
    assert abs(k[1] - config.BODY_HEIGHT_DEFAULT) < 1e-6
    assert abs(h[1] - (k[1] - config.TIBIA_BLADE_MM)) < 1e-6
    assert abs(b[1] - (k[1] - 155.0)) < 1e-6
    assert abs(abs(b[2] - k[2]) - config.TIBIA_FOOT_OUT_MM) < 1e-6


@pytest.mark.parametrize("pose", [dict(pitch_deg=17.0), dict(roll_deg=-15.0, dz=20.0),
                                  dict(yaw_deg=12.0, pitch_deg=-10.0, dy=30.0)])
def test_ball_stays_above_its_contact_when_the_body_tilts(pose):
    """Tilted body: the center of the ball stays FOOT_RADIUS_MM above the contact,
    along the vertical of the GROUND; unsolve_body_pose is the exact inverse."""
    bh = config.BODY_HEIGHT_DEFAULT
    feet = [ik.get_rest_foot_position(i, bh) for i in range(6)]
    res = ik.solve_body_pose(body_height=bh, feet_world=feet, **pose)
    wires = [(r["coxa_deg"], r["femur_deg"], r["tibia_deg"]) for r in res]
    assert not any(r["clamped"] for r in res)
    back = ik.unsolve_body_pose(wires, body_height=bh, **pose)
    R = ik._body_rotation(pose.get("roll_deg", 0.0), pose.get("pitch_deg", 0.0), pose.get("yaw_deg", 0.0))
    t = (pose.get("dx", 0.0), pose.get("dy", 0.0), pose.get("dz", 0.0))
    for i in range(6):
        assert max(abs(a - b) for a, b in zip(back[i], feet[i])) < 0.01
        b = fk.fk_leg(i, *wires[i], bh)["ball"]
        v = (b[0], b[1] - bh, b[2])
        w = [sum(R[r][c] * v[c] for c in range(3)) for r in range(3)]
        ball_world = (w[0] + t[0], w[1] + bh + t[1], w[2] + t[2])
        expected = (feet[i][0], feet[i][1] + config.FOOT_RADIUS_MM, feet[i][2])
        assert max(abs(a - e) for a, e in zip(ball_world, expected)) < 0.01


# ---- Poses of startup.py ----------------------------------------------------
def _feet(wires):
    return {l: fk.fk_leg(config.LEG_INDEX[l], *wires[l], config.BODY_HEIGHT_DEFAULT)["foot"] for l in LEGS}


@pytest.mark.parametrize("pose_fn,bh,reach", [
    (startup.ground_pose_measured, startup.GROUND_BODY_HEIGHT_MM, startup.GROUND_REACH_MM),
    (startup.sit_pose, startup.SIT_BODY_HEIGHT_MM, startup.GROUND_REACH_MM),
    (startup.tall_pose, startup.TALL_BODY_HEIGHT_MM, config.REST_REACH),
])
def test_startup_poses_put_the_feet_on_the_ground(pose_fn, bh, reach):
    wires = pose_fn()
    for l, f in _feet(wires).items():
        mx, mz = config.LEG_MOUNTS[config.LEG_INDEX[l]][:2]
        assert abs(f[1] - (config.BODY_HEIGHT_DEFAULT - bh)) < 0.01, l
        assert abs(((f[0] - mx) ** 2 + (f[2] - mz) ** 2) ** 0.5 - reach) < 0.01, l
        for j, a in zip(("coxa", "femur", "tibia"), wires[l]):
            lo, hi = config.SERVO_LIMITS_DEG[f"{l}_{j}"]
            assert lo < a < hi, f"{l}_{j} against its limit"


def test_the_body_touches_down_before_the_servos_are_released():
    assert startup.SIT_BODY_HEIGHT_MM < startup.GROUND_BODY_HEIGHT_MM


@pytest.mark.parametrize("a,b", [("ground_pose_measured", "rest_pose"), ("rest_pose", "tall_pose")])
def test_going_up_with_fixed_feet(a, b):
    wa, wb = getattr(startup, a)(), getattr(startup, b)()
    f0 = _feet(wa)
    for k in range(11):
        for l, f in _feet(startup._lift_wires_foot_fixed(wa, wb, k / 10)).items():
            assert ((f[0] - f0[l][0]) ** 2 + (f[2] - f0[l][2]) ** 2) ** 0.5 < 0.01


class _Log:
    """Fake driver: keeps every frame, {leg: angles, or None when released}."""
    def __init__(self):
        self.cur, self.frames = {l: None for l in LEGS}, []

    def set_leg_angles(self, l, *a, smooth=True):
        self.cur[l] = a

    def relax_leg(self, l):
        self.cur[l] = None

    def commit(self):
        self.frames.append(dict(self.cur))


def _max_lift_and_slide(frames):
    """Highest foot compared with the others, and largest slide between two frames."""
    lift = slide = 0.0
    prev = None
    for w in frames:
        if None in w.values():
            prev = None
            continue
        f = _feet(w)
        low = min(p[1] for p in f.values())
        lift = max(lift, max(p[1] for p in f.values()) - low)
        if prev:
            slide = max([slide] + [((f[l][0] - prev[l][0]) ** 2 + (f[l][2] - prev[l][2]) ** 2) ** 0.5
                                   for l in LEGS if f[l][1] - low < 1.5 and prev[l][1] - low < 1.5])
        prev = f
    return lift, slide


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(startup.time, "sleep", lambda s: None)
    monkeypatch.setattr(startup, "write_state", lambda *a: None)


def _play(fn, **kw):
    d = _Log()
    fn(d, **kw)
    # the first 2 frames of the stand-up only wake the servos up
    return _max_lift_and_slide(d.frames[2:] if fn is startup.stand_up else d.frames)


@pytest.mark.parametrize("fn", [startup.stand_up, startup.sit_down])
def test_no_step_when_the_feet_are_already_at_their_place(quick, monkeypatch, fn):
    wide = startup.ik_pose(config.BODY_HEIGHT_DEFAULT, startup.GROUND_REACH_MM)
    monkeypatch.setattr(startup, "rest_pose", lambda legs=None: wide)
    lift, slide = _play(fn)
    assert lift < 0.5 and slide < 0.1


@pytest.mark.parametrize("fn", [startup.stand_up, startup.sit_down])
def test_feet_do_not_slide_while_standing_up_or_lying_down(quick, fn):
    assert _play(fn)[1] < 1.5


def test_lying_down_after_a_walk_lifts_the_feet_to_replace_them(quick):
    start = startup.rest_pose()
    x, y, z = _feet(start)["L1"]
    r = ik.solve_leg(config.LEG_INDEX["L1"], (x, y, z + 20.0), config.BODY_HEIGHT_DEFAULT)
    start["L1"] = (r["coxa_deg"], r["femur_deg"], r["tibia_deg"])
    lift, slide = _play(startup.sit_down, from_wires=start)
    assert lift > 20 and slide < 2.0


# ---- Serial driver ----------------------------------------------------------
def test_relax_clears_the_buffer():
    """After relax(), a commit() that touches one leg leaves the 5 others released
    (they used to receive their old angles)."""
    import serial_driver
    drv = serial_driver.SerialServoDriver(mock=True)
    for l in LEGS:
        drv.set_leg_angles(l, 10.0, 20.0, 30.0)
    drv.relax()
    drv.set_leg_angles("L1", 0.0, 0.0, 0.0)
    assert serial_driver.to_servo(drv.angles)[3:] == [serial_driver.SENTINEL_DEG] * 15


def test_servo_direction_is_applied_when_sending():
    """SERVO_DIR is applied by to_servo only; the legs of the right side mirror the left."""
    import serial_driver
    drv = serial_driver.SerialServoDriver(mock=True)
    for l in serial_driver.ORDER:
        drv.set_leg_angles(l, 10.0, 20.0, 30.0)
    sent = serial_driver.to_servo(drv.angles)
    k = 0
    for l in serial_driver.ORDER:
        for j, a in zip(serial_driver.JOINTS, (10.0, 20.0, 30.0)):
            assert sent[k] == a * config.SERVO_DIR[f"{l}_{j}"], (l, j)
            k += 1
    for n in "123":
        for j in ("femur", "tibia"):
            assert config.SERVO_DIR[f"R{n}_{j}"] == -config.SERVO_DIR[f"L{n}_{j}"]


# ---- Turbo ------------------------------------------------------------------
def test_turbo_does_nothing_when_released_or_on_another_gait():
    from control_modes import turbo_params
    assert turbo_params("tripod", 0.0) is None
    assert turbo_params("metachronal", 1.0) is None


@pytest.mark.parametrize("tb", [0.1, 0.5, 0.9, 1.0])
def test_turbo_step_fits_in_its_limit(tb):
    from control_modes import cadence_hz, gait_speed_cap, gait_step_max_cap, turbo_params
    t, sr, v0 = config.TURBO_GAITS["tripod"], config.GAIT_SWING_RATIOS["tripod"], gait_speed_cap("tripod")
    f0 = cadence_hz(v0, 0.0, 0.0, "tripod")
    k_v, k_f, step_max, lift = turbo_params("tripod", tb)
    assert step_max >= gait_step_max_cap("tripod")
    assert v0 * k_v * (1 - sr) / (f0 * k_f) <= step_max + 1e-6
    if tb == 1.0:
        assert abs(f0 * k_f - t["freq_hz"]) < 1e-6 and abs(step_max - t["step_mm"]) < 1e-6 and lift == t["lift_mm"]
