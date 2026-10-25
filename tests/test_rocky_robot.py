# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""tests/test_rocky_robot.py -- Robot side of Rocky (PC brain): autonomy
mode and its safety guards, ToF, dance, look, eye, WebSocket commands.
ZERO hardware (fake robot, display modules replaced), under 1s. Requires
pytest (tmp_path / monkeypatch fixtures).
"""
import os
import sys
import threading
import time
import types

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot"))

import config
import autonomy
import rocky_face
import tof
from control_modes import ControlModes, BODY_ROLL_TRIM_DEG, SWAY_ROLL_DEG, SWAY_PERIOD_MIN_S
from curious_aim import aim_target
from fk import fk_leg


class FakeRobot:
    """The bare minimum of main.Hexapod needed by autonomy.py and server.py."""

    def __init__(self):
        self.standing = True
        self.modes = ControlModes()
        self.curious = []
        self.emotes = []
        self.emote_played = threading.Event()

    def set_curious_hold(self, pressed, direction=None, amount_deg=0.0, leg="R1", elevation_deg=0.0):
        self.curious.append((pressed, direction, amount_deg))
        self.curious_leg = leg
        self.curious_elevation = elevation_deg

    def play_emote(self, name, emote_data=None):
        self.emotes.append(name)
        self.emote_data = emote_data
        self.emote_played.set()

    def _current_wires(self):
        return {lab: (0.0, 43.0, 14.0) for lab in ("L1", "L2", "L3", "R1", "R2", "R3")}


def make_autonomy(active=True):
    robot = FakeRobot()
    aut = autonomy.of(robot)
    aut.tof = tof.TofGuard(sensor=object(), threshold_mm=250)
    for _ in range(3):
        aut.tof.feed(900)          # clear path, fresh readings
    aut.active = active
    return robot, aut


# ---- Autonomy mode: walking safety guards -----------------------------------
def test_sticks_clamped_and_burst_walking():
    _, a = make_autonomy()
    t = 1000.0
    assert a.filter_sticks(0, -1.0, 1.0, 0, now=t) == (0.0, -autonomy.ROCKY_MAX_STICK, autonomy.ROCKY_MAX_TURN, 0.0)
    assert a.filter_sticks(0, -0.4, 0, 0, now=t + autonomy.ROCKY_MAX_BURST_S - 0.1)[1] == -0.4
    # beyond the max duration: translation cut, rotation kept
    assert a.filter_sticks(0, -0.4, 0.3, 0, now=t + autonomy.ROCKY_MAX_BURST_S + 0.1) == (0.0, 0.0, 0.3, 0.0)
    assert a.filter_sticks(0, -0.4, 0, 0, now=t + autonomy.ROCKY_MAX_BURST_S + 0.5)[1] == 0.0
    assert a.filter_sticks(0, -0.4, 0, 0, now=t + autonomy.ROCKY_MAX_BURST_S + 1.2)[1] == -0.4


def test_stop_freezes_rocky_without_taking_control_away():
    robot, a = make_autonomy()
    robot.modes.set_dance("sway", 1.0)
    a.halt()
    assert a.active and a.halt_seq == 1
    assert a.filter_sticks(0, -0.4, 0.4, 0) == (0.0, 0.0, 0.0, 0.0)
    assert not robot.modes.sway, "STOP arrete aussi la danse"
    assert a.filter_sticks(0, -0.4, 0.4, 0, now=time.monotonic() + autonomy.HALT_HOLD_S + 0.1)[1] == -0.4


def test_describe_button_keeps_control_and_signals_the_pc():
    _, a = make_autonomy()
    a.describe()
    a.describe()
    assert a.active and a.describe_seq == 2 and a.halt_seq == 0, "X: no STOP, no exit"
    _hal_behavior()   # fake spidev/lgpio, as for every first import of gamepad_bridge
    import gamepad_bridge
    assert gamepad_bridge.DESCRIBE_BUTTON == gamepad_bridge.CROSSING_HOLD_BUTTON


def test_gamepad_sticks_move_rocky_without_exiting_mode():
    robot, a = make_autonomy()
    t = 1000.0
    assert not a.user_sticks(0.0, 0.1, 0.0, 0.0, now=t), "derive du stick : la manette se tait"
    assert a.user_sticks(0.0, -0.8, 0.0, 0.0, now=t)
    assert a.active and a.halt_seq == 1, "Rocky abandonne ce qu'il faisait, sans perdre le mode"
    assert robot.curious[-1][0] is False, "patte tendue rangee"
    assert a.user_sticks(0.0, -0.8, 0.0, 0.0, now=t + 0.5) and a.halt_seq == 1, "une seule prise en main"
    # release: zeros still pass through (the robot stops), then Rocky resumes
    assert a.user_sticks(0.0, 0.0, 0.0, 0.0, now=t + 0.6)
    assert not a.user_sticks(0.0, 0.0, 0.0, 0.0, now=t + 0.5 + autonomy.USER_DRIVE_GRACE_S + 0.1)


def test_tof_blocks_only_forward_walking():
    _, a = make_autonomy()
    for _ in range(3):
        a.tof.feed(150)
    assert a.filter_sticks(0, -0.4, 0.3, 0, now=1.0) == (0.0, 0.0, 0.3, 0.0), "pas d'avance"
    assert a.filter_sticks(0, 0.4, 0, 0, now=1.1)[1] == 0.4, "recul permis"


def test_exiting_autonomy_resets_everything():
    robot, a = make_autonomy()
    robot.modes.set_look(True, tilt=0.6)
    robot.modes.set_dance("hula")
    a.exit("test")
    assert not a.active
    assert robot.modes._look_tilt_target == 0.0
    assert not robot.modes.hula["trans"] and not robot.modes.sway
    assert robot.curious[-1][0] is False


# ---- ToF ---------------------------------------------------------------------
def test_tof_hysteresis_and_stale_readings():
    t = [0.0]
    g = tof.TofGuard(sensor=object(), threshold_mm=250, clock=lambda: t[0])
    g.feed(800)
    assert not g.blocked()
    g.feed(200)
    assert not g.blocked(), "une seule lecture ne bloque pas"
    g.feed(200)
    assert g.blocked()
    g.feed(270)                       # below threshold + margin: stays blocked
    g.feed(300)
    g.feed(300)
    assert g.blocked(), "il faut 3 lectures franches pour debloquer"
    g.feed(300)
    assert not g.blocked()
    t[0] += 1.0
    assert g.blocked(), "mesures perimees = bloque"
    for _ in range(3):
        g.feed(None)
    assert not g.blocked(), "rien a portee = libre"
    assert tof.TofGuard(sensor=None).blocked() == config.TOF_REQUIRED


def test_tof_floor_calibration():
    g = tof.TofGuard(sensor=object(), threshold_mm=250)
    g.distance_mm = 280.0               # beam hits the floor at 28cm
    g.calibrate_floor(seconds=0.05)
    assert g.threshold == 280.0 - config.TOF_FLOOR_MARGIN_MM
    g.distance_mm = 90.0                # obstacle (or sensor tilted down): threshold unchanged
    g.calibrate_floor(seconds=0.05)
    assert g.threshold == 250
    g.distance_mm = None                # floor out of range: base threshold
    g.calibrate_floor(seconds=0.05)
    assert g.threshold == 250 and g.floor_mm is None


# ---- Dance and look (control_modes) -------------------------------------
def _rolls(cm, n, dt=0.02):
    return [cm.update(dt, "tripod")["pose"]["roll"] - BODY_ROLL_TRIM_DEG for _ in range(n)]


def test_sway_then_return_to_neutral():
    cm = ControlModes()
    cm.set_dance("sway", 1.0)
    r = _rolls(cm, 200)[50:]
    assert abs(max(r) - SWAY_ROLL_DEG) < 0.2 and abs(min(r) + SWAY_ROLL_DEG) < 0.2
    assert not cm.is_neutral(), "pas d'emote en dansant"
    cm.set_dance(None)
    assert abs(_rolls(cm, 150)[-1]) < 0.05 and cm.is_neutral()
    cm.set_dance("sway", 0.1)
    assert cm._sway_period == SWAY_PERIOD_MIN_S
    cm.set_dance("hula")
    assert cm.hula == {"trans": True, "tilt": True} and not cm.sway
    cm.estop()
    assert not cm.sway and cm._sway_blend == 0.0


def test_nod_forward_and_back():
    cm = ControlModes()
    cm.set_dance("nod", 1.0)
    pitches, rolls = [], []
    for _ in range(200):
        p = cm.update(0.02, "tripod")["pose"]
        pitches.append(p["pitch"] - config.BODY_PITCH_TRIM_DEG)
        rolls.append(p["roll"] - BODY_ROLL_TRIM_DEG)
    assert max(pitches[50:]) > 5 and min(pitches[50:]) < -5, "le corps penche d'avant en arriere"
    assert max(abs(r) for r in rolls) < 0.01, "pas de roulis"
    # Small listening nod (amp 0.3): ~2deg, nose down first
    cm = ControlModes()
    cm.set_dance("nod", 1.0, amp=0.3)
    p = [cm.update(0.02, "tripod")["pose"]["pitch"] - config.BODY_PITCH_TRIM_DEG for _ in range(50)]
    assert 1.0 < max(abs(v) for v in p) <= 0.3 * 6.0 + 1e-6
    assert min(p[:15]) < 0 and max(p[:15]) <= 1e-9, "nez vers le bas d'abord"


def test_breathing_subtle_and_without_jolt():
    import time as _time
    import control_modes as cmod
    cm = ControlModes()
    cm.armed = True
    cm._last_activity_t = _time.monotonic() - 10.0   # idle
    dys = [cm.update(0.02, "tripod")["pose"]["dy"] for _ in range(300)]
    assert max(abs(v) for v in dys) < 1e-6, "pas en mode autonome : rien"
    cm.breathe = True
    dys = [cm.update(0.02, "tripod")["pose"]["dy"] for _ in range(1000)]   # 20s
    assert 1.0 < max(dys[-300:]) <= cmod.BREATHE_DY_MM + 1e-6, "elle respire, a peine"
    steps = [abs(b - a) for a, b in zip(dys, dys[1:])]
    assert max(steps) < 0.1, "aucun a-coup (fondu d'entree)"
    cm.set_sticks(0.0, -0.8, 0.0, 0.0)               # Rocky or you make it walk
    for _ in range(150):
        cm.update(0.02, "tripod")
    assert cm._breathe_blend < 0.1, "elle s'efface en marchant"
    assert cm.is_neutral() or cm.walking, "la respiration ne bloque pas les gestes"


def test_rhythmic_taps():
    from emote_core import total_duration_ms
    current = {lab: (0.0, 43.0, 14.0) for lab in ("L1", "L2", "L3", "R1", "R2", "R3")}
    e = autonomy.make_tap_emote(current, 0.5, 4)            # 120 bpm
    kfs = e["keyframes"]
    labels = [m[4] for m in config.LEG_MOUNTS]
    r1 = labels.index("R1") * 3 + 1
    assert kfs[0]["angles"][r1] == 43.0 and kfs[1]["angles"][r1] == autonomy.TAP_FEMUR_DEG
    assert all(k["angles"][:r1] == kfs[0]["angles"][:r1] for k in kfs), "seul le femur de R1 bouge"
    assert total_duration_ms(e) == 4 * 500, "une frappe par temps"
    fast = autonomy.make_tap_emote(current, 0.25, 4)        # 240 bpm: too fast for the servo
    assert min(k["duration_ms"] for k in fast["keyframes"][1:]) >= autonomy.TAP_MIN_MOVE_MS
    assert total_duration_ms(fast) == 4 * 250, "une frappe sur deux, mais la duree attendue par le PC"


def test_partial_nose_lift():
    cm = ControlModes()
    cm.set_look(True)                   # defaut : comportement d'origine (L2)
    full = cm._look_tilt_target
    cm.set_look(True, tilt=0.5)
    assert cm._look_tilt_target == full * 0.5
    cm.set_look(True, tilt=5.0)
    assert cm._look_tilt_target == full, "borne a 1"


# ---- Oriented curious gesture -----------------------------------------------
def test_curious_gesture_aims_the_right_way():
    import json
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot", "emotes",
                           "curious_touch.json"), encoding="utf-8") as f:
        base = tuple(json.load(f)["keyframes"][1]["angles"][9:12])
    bh = config.BODY_HEIGHT_DEFAULT
    z = lambda t: fk_leg(config.LEG_INDEX["R1"], *t, bh)["foot"][2]   # noqa: E731
    assert aim_target(base, "R1", bh, None, 25) == base
    assert z(aim_target(base, "R1", bh, "left", 25)) > z(base)
    assert z(aim_target(base, "R1", bh, "right", 25)) < z(base)


def test_curious_gesture_lifts_higher():
    import json
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot", "emotes",
                           "curious_touch.json"), encoding="utf-8") as f:
        base = tuple(json.load(f)["keyframes"][1]["angles"][9:12])
    bh = config.BODY_HEIGHT_DEFAULT
    for leg in ("R1", "L1"):
        y = lambda t: fk_leg(config.LEG_INDEX[leg], *t, bh)["foot"][1]   # noqa: E731
        assert aim_target(base, leg, bh, None, 0, 0) == base
        up10, up30 = aim_target(base, leg, bh, None, 0, 10), aim_target(base, leg, bh, None, 0, 30)
        assert y(up30) > y(up10) > y(base), f"{leg} : plus d'elevation = pied plus haut"
        assert up10[0] == base[0] and up10[2] == base[2], "seul le femur bouge"
    assert aim_target(base, "R1", bh, "left", 6, 20)[0] != base[0], "elevation + orientation ensemble"


def test_curious_gesture_mirrored_on_l1():
    import json
    from curious_aim import mirror_r1_to_l1
    from startup import rest_pose
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot", "emotes",
                           "curious_touch.json"), encoding="utf-8") as f:
        base = tuple(json.load(f)["keyframes"][1]["angles"][9:12])
    bh = config.BODY_HEIGHT_DEFAULT
    foot = lambda leg, t: fk_leg(config.LEG_INDEX[leg], *t, bh)["foot"]   # noqa: E731
    fr, fl = foot("R1", base), foot("L1", mirror_r1_to_l1(base, bh))
    assert abs(fl[0] - fr[0]) < 1 and abs(fl[1] - fr[1]) < 1 and abs(fl[2] + fr[2]) < 1, "pied reflete"
    assert all(abs(a - b) < 0.5 for a, b in zip(mirror_r1_to_l1(rest_pose()["R1"], bh), rest_pose()["L1"])), \
        "le miroir du repos de R1 est le repos de L1 (les angles, eux, different)"
    l1 = mirror_r1_to_l1(base, bh)
    zl = lambda t: foot("L1", t)[2]   # noqa: E731
    assert zl(aim_target(l1, "L1", bh, "left", 25)) > zl(l1) > zl(aim_target(l1, "L1", bh, "right", 25))


def test_curious_gesture_leg_choice():
    srv, robot, aut = _server()
    aut.active = True
    srv.handle_command({"cmd": "curious_hold", "pressed": True, "direction": "left", "amount": 20, "leg": "L1"})
    assert robot.curious_leg == "L1"
    srv.handle_command({"cmd": "curious_hold", "pressed": True, "leg": "R3"})
    assert robot.curious_leg == "R1", "seules R1 et L1 designent"
    srv.handle_command({"cmd": "curious_hold", "pressed": False})


# ---- Eye: rocky_face channel + HalBehavior overlay ---------------------
def test_rocky_face_channel(tmp_path, monkeypatch):
    monkeypatch.setattr(rocky_face, "FACE_PATH", str(tmp_path / "face.json"))
    assert rocky_face.read_face() == (None, 0.0, None, None, None, None)
    rocky_face.write_face("speaking", 1.7)
    assert rocky_face.read_face() == ("speaking", 1.0, None, None, None, None), "niveau borne"
    rocky_face.write_face("n'importe quoi")
    assert rocky_face.read_face()[0] == "speaking", "etat inconnu ignore"
    rocky_face.write_face("listening", look=[0.8, 1.4])
    assert rocky_face.read_face()[2] == (0.8, 1.0), "ce qu'il regarde, borne a l'image"
    rocky_face.write_face("listening", look="ahead")
    assert rocky_face.read_face()[2] == "ahead"
    rocky_face.write_face("listening", look="n'importe ou")
    assert rocky_face.read_face()[2] is None
    monkeypatch.setattr(rocky_face, "STALE_S", -1.0)
    assert rocky_face.read_face() == (None, 0.0, None, None, None, None), "perime"


def _hal_behavior():
    for mod in ("spidev", "lgpio"):
        sys.modules.setdefault(mod, types.ModuleType(mod))
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot", "display"))
    from behaviors import HalBehavior

    class FakeHal:
        lid, gaze_slew, breath_period, mood, gaze = 1.0, 0.3, 3.0, 1.0, (0.0, 0.0)

        def set_mood(self, i):
            self.mood = i

        def set_gaze(self, x, y):
            self.gaze = (x, y)

    hal = FakeHal()
    b = HalBehavior(hal)
    b.set_standing(True)
    for _ in range(120):
        b.update(1 / 30)
    return b, hal


def test_eye_reflects_rocky():
    b, hal = _hal_behavior()
    b.set_rocky("thinking")
    b.update(1 / 30)
    assert hal.gaze == (0.45, -0.45), "reflechit : regard en haut sur le cote"
    moods = []
    for i in range(30):
        b.set_rocky("speaking", 1.0 if i % 8 < 4 else 0.0)
        b.update(1 / 30)
        moods.append(hal.mood)
    assert max(moods) - min(moods) > 0.3, "pulse au rythme de la voix"
    b.set_rocky(None)
    b.update(1 / 30)
    assert hal.mood == 1.0, "sans nouvelles du PC : comportement normal"


import numpy as np  # noqa: E402


def _twin_eyes():
    _hal_behavior()   # installs the fake spidev/lgpio and the display/ path
    import skins
    from behaviors import HalBehavior

    class Dev:
        def __init__(self):
            self.frames = []

        def blit(self, img):
            self.frames.append(img)

        def blit565(self, buf):   # HAL eye (hal9000.py): converted back to RGB
            buf = buf.astype(np.uint16)
            self.frames.append(np.stack([(buf >> 11) << 3, ((buf >> 5) & 0x3F) << 2, (buf & 0x1F) << 3],
                                        axis=-1).astype(np.uint8))

        def fill(self, c):
            pass

    dev = Dev()
    eye = skins._TwinEyesRenderer(dev)
    beh = HalBehavior(eye)
    eye.beh = beh
    beh.set_standing(True)
    return dev, eye, beh


def _run(eye, beh, n=40, t0=10.0, dt=1 / 15, **rocky):
    for i in range(n):
        if rocky:
            beh.set_rocky(**rocky)
        beh.update(dt)
        eye.render(t0 + i * dt)


def _cols(img):
    """Lit columns (x) of the image."""
    return np.nonzero(img[..., 0].max(axis=0) > 128)[0]


def test_twin_eyes_rocky():
    dev, eye, beh = _twin_eyes()
    _run(eye, beh, look="ahead", state="standby")
    img = dev.frames[-1]
    assert img.shape == (240, 240, 3) and img.max() >= 240, "deux formes blanches sur fond noir"
    cols = _cols(img)
    gaps = np.nonzero(np.diff(cols) > 1)[0]
    assert len(gaps) == 1, "deux yeux separes"
    center = cols.mean()
    n = len(dev.frames)
    _run(eye, beh, n=5, t0=20.0, look="ahead", state="standby")
    assert len(dev.frames) - n <= 5
    _run(eye, beh, look=(0.95, 0.5), state="listening", t0=30.0)   # face on the right of the image
    assert _cols(dev.frames[-1]).mean() < center - 15, "a droite du robot : comme l'oeil HAL (gx negatif)"


def test_twin_eyes_express_emotions():
    dev, eye, beh = _twin_eyes()
    _run(eye, beh, look="ahead", state="standby")
    neutral = dev.frames[-1][..., 0] > 128
    _run(eye, beh, look="ahead", state="standby", expr="happy", t0=20.0)
    happy = dev.frames[-1][..., 0] > 128
    assert happy.sum() < 0.85 * neutral.sum(), "content : le bas des yeux est mange en arc"
    rows_n, rows_h = np.nonzero(neutral.any(axis=1))[0], np.nonzero(happy.any(axis=1))[0]
    assert rows_h.max() < rows_n.max() - 5, "le bas remonte"
    _run(eye, beh, n=3, look="ahead", state="standby", expr="surprised", t0=30.0)
    assert (dev.frames[-1][..., 0] > 128).sum() > 1.2 * neutral.sum(), "surpris : plus grands d'un coup"
    beh.set_standing(False)                        # robot lying down: two slits
    _run(eye, beh, n=60, t0=40.0)
    rows = np.nonzero((dev.frames[-1][..., 0] > 128).any(axis=1))[0]
    assert len(rows) < 12


def test_twin_eyes_frown_and_pulse(tmp_path, monkeypatch):
    import emote_now
    monkeypatch.setattr(emote_now, "PATH", str(tmp_path / "emote.json"))
    assert emote_now.read_emote() is None
    emote_now.write_emote("defensive_aggressive", 5.0)
    assert emote_now.read_emote() == "defensive_aggressive"
    emote_now.write_emote("wave", -1.0)
    assert emote_now.read_emote() is None, "finie"
    rocky_face.FACE_PATH = str(tmp_path / "face.json")
    rocky_face.write_face("listening", beat=[0.5, 1.25])
    period, phase, _ = rocky_face.read_face()[4]
    assert period == 0.5 and phase == 0.25
    rocky_face.write_face("listening", beat=[9.0, 0.0])
    assert rocky_face.read_face()[4] is None, "tempo absurde ignore"

    dev, eye, beh = _twin_eyes()
    import skins
    _run(eye, beh, look="ahead", state="standby")
    neutral = dev.frames[-1][..., 0] > 128
    monkeypatch.setattr(skins, "read_emote", lambda: "defensive_aggressive")
    _run(eye, beh, look="ahead", state="standby", t0=20.0)
    angry = dev.frames[-1][..., 0] > 128
    rows = np.nonzero(neutral.any(axis=1))[0]
    cols = _cols(dev.frames[-1])
    left_eye = cols[cols < 120]
    top = rows.min()
    assert neutral[top + 10, left_eye.max() - 10] and not angry[top + 10, left_eye.max() - 10], "coin interieur coupe"
    assert angry[top + 14, left_eye.min() + 12], "coin exterieur garde : sourcils fronces"
    monkeypatch.setattr(skins, "read_emote", lambda: None)
    _run(eye, beh, look="ahead", state="standby", t0=30.0)
    beh._rocky_beat = (0.5, 0.0, time.time())          # on the beat
    eye._last_key = None
    eye.render(40.0)
    on_beat = (dev.frames[-1][..., 0] > 128).sum()
    beh._rocky_beat = (0.5, 0.0, time.time() - 0.45)   # end of the beat
    eye._last_key = None
    eye.render(40.1)
    off_beat = (dev.frames[-1][..., 0] > 128).sum()
    assert on_beat > 1.15 * off_beat, "les yeux pulsent sur le temps"


def test_eyes_dj_equalizer_on_the_beat():
    dev, eye, beh = _twin_eyes()
    _run(eye, beh, n=30, look="ahead", state="standby", expr="dj")
    lit = lambda img: (img.max(axis=2) > 128).sum()   # noqa: E731
    beh._rocky_beat = (0.5, 0.0, time.time())          # on the beat
    eye.render(40.0)
    on_beat = dev.frames[-1]
    beh._rocky_beat = (0.5, 0.0, time.time() - 0.45)   # end of the beat
    eye._eq_peaks = None
    eye.render(40.1)
    off_beat = dev.frames[-1]
    assert lit(on_beat) > 1.3 * lit(off_beat), "les barres sautent sur le temps"
    ys, xs = np.nonzero(on_beat.max(axis=2) > 128)
    bottom, top = on_beat[ys.max() - 2, xs[ys == ys.max()][0]], on_beat[ys.min() + 1, xs[ys == ys.min()][0]]
    assert bottom[1] > bottom[0], "bas des barres vert"
    assert top[0] > top[2], "haut des barres jaune ou rouge"
    cols = (on_beat.max(axis=2) > 128).any(axis=0)
    runs = np.diff(np.concatenate([[0], cols.astype(int), [0]]))
    assert (runs == 1).sum() == 2 * eye.EQ_BARS, "des barres separees, EQ_BARS par oeil"


def test_every_expression_is_visible():
    import skins
    images = {}
    for expr in [None] + list(rocky_face.EXPRESSIONS):
        dev, eye, beh = _twin_eyes()
        _run(eye, beh, n=60, look="ahead", state="standby", expr=expr)
        images[expr] = dev.frames[-1][..., 0] > 128
    for expr, img in images.items():
        if expr is not None:
            diff = (img != images[None]).sum()
            assert diff > 300, f"{expr} : a peine different des yeux au repos ({diff} px)"
    names = [e for e in rocky_face.EXPRESSIONS if e != "surprised"]
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            assert (images[a] != images[b]).sum() > 150, f"{a} et {b} se confondent"


def test_hal_eye_pulses_with_voice():
    dev, eye, beh = _twin_eyes()
    _run(eye, beh, n=30, look="ahead", state="listening", expr="hal")
    calm = dev.frames[-1][..., 0].astype(int).sum()
    _run(eye, beh, n=10, look="ahead", state="speaking", level=1.0, expr="hal")
    loud = dev.frames[-1][..., 0].astype(int).sum()
    _run(eye, beh, n=15, look="ahead", state="speaking", level=0.0, expr="hal")
    quiet = dev.frames[-1][..., 0].astype(int).sum()
    assert loud > 1.6 * quiet and loud > calm > quiet, (quiet, calm, loud)
    _run(eye, beh, n=30, look="ahead", state="listening")
    assert dev.frames[-1][..., 2].max() > 128, "retour aux deux yeux (bleus) apres"


def test_music_beat_timing():
    import pytest
    pytest.importorskip("librosa")
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "brain"))
    import music
    rate = 16000
    for bpm in (120, 95, 140):                        # noisy metronome, last click at 5.6s out of 6s
        p = 60.0 / bpm
        y = np.zeros(6 * rate, dtype=np.float32)
        t = 5.6
        while t > 0:
            y[int(t * rate):int(t * rate) + 400] = np.hanning(400) * 0.8
            t -= p
        y += np.random.default_rng(0).standard_normal(len(y)).astype(np.float32) * 0.01
        w = music.MusicWatch(None, None, None, lambda s, y=y: y[-int(s * rate):], rate=rate, start=False)
        t_call = time.time()
        period, last = w.beat_grid()
        assert abs(period - p) < 0.01, f"{bpm} bpm : duree d'un temps"
        e = ((t_call - last) - 0.4) % p
        assert min(e, p - e) < 0.06, f"{bpm} bpm : les temps tombent sur les clics"


def test_eye_looks_where_rocky_looks():
    b, hal = _hal_behavior()
    for _ in range(5):
        b.set_rocky("listening", look=(0.9, 0.5))   # face on the right of the image
        b.update(1 / 30)
    assert hal.gaze[0] < -0.5, "a droite du robot = gx negatif (comme en tournant a droite)"
    b.set_rocky("speaking", 1.0, look=(0.1, 0.2))   # top left, it is speaking
    b.update(1 / 30)
    assert hal.gaze[0] > 0.5 and hal.gaze[1] < -0.3
    b.set_rocky("thinking", look=(0.9, 0.5))
    b.update(1 / 30)
    assert hal.gaze == (0.45, -0.45), "reflechit : regard en haut sur le cote, meme avec une cible"


def test_eye_calm_in_autonomy_erratic_otherwise():
    b, hal = _hal_behavior()
    seen = []
    for _ in range(90):   # 3s: random glances come back every 0.3-0.8s
        b.set_rocky("standby", look="ahead")
        b.update(1 / 30)
        seen.append(hal.gaze)
    assert max(abs(g[0]) for g in seen) < 0.1 and max(abs(g[1]) for g in seen) < 0.1, "eveille : calme devant"
    seen = []
    for _ in range(90):
        b.set_rocky("standby")                    # Rocky present, but not awake (gamepad)
        b.update(1 / 30)
        seen.append(hal.gaze)
    assert max(abs(g[0]) for g in seen) > 0.1, "comportement normal : coups d'oeil"


def test_eye_keeps_direction_tracking_while_walking():
    b, hal = _hal_behavior()
    b.set_activity(True, 0.0, omega=0.8)
    for _ in range(10):
        b.set_rocky("listening")
        b.update(1 / 30)
    assert b.state == "walk"
    assert hal.gaze[0] == -0.8, "le regard suit la rotation, pas recentre par la surcouche"


# ---- Rocky's WebSocket commands (server.py) ------------------------------
def _server():
    from server import HexapodServer
    robot, aut = make_autonomy(active=False)
    return HexapodServer(robot), robot, aut


def test_heartbeat_filtered_from_logs():
    import logging
    from server import QuietHeartbeat
    f = QuietHeartbeat()
    rec = lambda msg: logging.LogRecord("werkzeug", logging.INFO, "", 0, msg, None, None)   # noqa: E731
    assert not f.filter(rec('192.168.1.10 - - "GET /rocky/heartbeat HTTP/1.1" 200 -'))
    assert f.filter(rec('192.168.1.10 - - "GET /status HTTP/1.1" 200 -'))


def test_rocky_commands_rejected_outside_autonomy():
    srv, robot, _ = _server()
    srv.handle_command({"cmd": "rocky_sticks", "ly": -0.5})
    assert robot.modes.get_sticks()["ly"] == 0.0
    srv.handle_command({"cmd": "curious_hold", "pressed": True, "direction": "left", "amount": 20})
    assert robot.curious == []
    srv.handle_command({"cmd": "rocky_dance", "style": "sway", "period": 1.0})
    assert not robot.modes.sway
    srv.handle_command({"cmd": "rocky_emote", "name": "wave"})
    assert not robot.emote_played.wait(0.2)


def test_rocky_commands_ignored_while_gamepad_drives():
    srv, robot, aut = _server()
    aut.active = True
    assert aut.user_sticks(0.0, -0.8, 0.0, 0.0)
    robot.modes.set_sticks(0.0, -0.8, 0.0, 0.0)
    srv.handle_command({"cmd": "rocky_sticks", "ly": 0.0, "rx": 0.5})
    assert robot.modes.get_sticks()["ly"] == -0.8, "la manette garde la main sur Rocky"
    srv.handle_command({"cmd": "curious_hold", "pressed": True, "direction": "left", "amount": 20})
    assert all(not c[0] for c in robot.curious)


def test_heartbeat_reports_pi_temperature(tmp_path, monkeypatch):
    import server
    temp = tmp_path / "temp"
    temp.write_text("69812\n")
    monkeypatch.setattr(server, "CPU_TEMP_PATH", str(temp))
    srv, _, _ = _server()
    assert srv.heartbeat_status()["cpu_temp"] == 69.8
    monkeypatch.setattr(server, "CPU_TEMP_PATH", str(tmp_path / "absent"))
    assert srv.heartbeat_status()["cpu_temp"] is None, "pas un Pi : rien"


def test_rocky_command_counts_as_heartbeat(tmp_path, monkeypatch):
    monkeypatch.setattr(rocky_face, "FACE_PATH", str(tmp_path / "face.json"))
    srv, robot, aut = _server()
    aut.rocky_last_seen = 0.0
    assert not aut.rocky_alive()
    srv.handle_command({"cmd": "rocky_face", "state": "listening"})
    assert aut.rocky_alive(), "un message WebSocket de Rocky prouve qu'il tourne"
    aut.rocky_last_seen = 0.0
    srv.handle_command({"cmd": "sticks", "lx": 0})
    assert not aut.rocky_alive(), "les commandes de la manette web ne comptent pas"


def test_rocky_commands_in_autonomy_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(rocky_face, "FACE_PATH", str(tmp_path / "face.json"))
    srv, robot, aut = _server()
    aut.active = True
    srv.handle_command({"cmd": "rocky_sticks", "ly": -1.0, "rx": 0.2})
    assert robot.modes.get_sticks()["ly"] == -autonomy.ROCKY_MAX_STICK, "borne par les garde-fous"
    srv.handle_command({"cmd": "rocky_look", "tilt": 0.6})
    assert robot.modes._look_tilt_target > 0
    srv.handle_command({"cmd": "rocky_look", "tilt": 0.0, "yaw": 0.5})
    assert robot.modes._look_tilt_target == 0 and robot.modes._look_yaw_target == 0.5 * config.POSE_YAW_MAX_DEG, \
        "corps tourne pieds fixes, nez a plat"
    srv.handle_command({"cmd": "rocky_look", "tilt": 0.0})
    assert robot.modes._look_yaw_target == 0
    srv.handle_command({"cmd": "rocky_dance", "style": "sway", "period": 1.0})
    assert robot.modes.sway
    srv.handle_command({"cmd": "rocky_dance"})
    assert not robot.modes.sway
    srv.handle_command({"cmd": "rocky_emote", "name": "pee"})
    srv.handle_command({"cmd": "rocky_emote", "name": "wave"})
    assert robot.emote_played.wait(1.0) and robot.emotes == ["wave"], "liste blanche"
    srv.handle_command({"cmd": "rocky_face", "state": "listening"})
    assert rocky_face.read_face()[0] == "listening"
    srv.handle_command({"cmd": "rocky_dance", "style": "nod", "period": 1.0})
    assert robot.modes.sway and robot.modes._sway_axis == "pitch"
    robot.emote_played.clear()
    srv.handle_command({"cmd": "rocky_tap", "period": 0.5, "count": 99})
    assert robot.emote_played.wait(1.0) and robot.emotes[-1] == "tape_rythme"
    assert len(robot.emote_data["keyframes"]) == 1 + 2 * 16, "nombre de frappes borne"


def test_rocky_leans_back_and_inhales():
    """Rocky's pose overlays (set_lean, inhale), without a jolt, reset to
    zero by the emergency stop; the robot is not "neutral" while active."""
    import time as _time
    import control_modes as cmod
    cm = ControlModes()
    trim = config.BODY_PITCH_TRIM_DEG
    cm.set_lean(roll=1.0, back=1.0)
    poses = [cm.update(0.02, "tripod")["pose"] for _ in range(200)]   # 4s
    p = poses[-1]
    assert p["dx"] == -cmod.LEAN_BACK_MM and abs(p["pitch"] - trim - cmod.LEAN_BACK_PITCH_DEG) < 1e-6
    assert abs(p["roll"] - config.BODY_ROLL_TRIM_DEG - cmod.LEAN_ROLL_MAX_DEG) < 1e-6, "roll + = penche a gauche"
    assert max(abs(b["dx"] - a["dx"]) for a, b in zip(poses, poses[1:])) < 2.0, "slewe"
    assert not cm.is_neutral(), "pas d'emote par-dessus"
    cm.set_lean(5.0, -3.0)
    assert cm._lean_target["roll"] == cmod.LEAN_MAX_FRAC * cmod.LEAN_ROLL_MAX_DEG, "borne"
    assert cm._lean_target["dx"] == cmod.LEAN_MAX_FRAC * cmod.LEAN_BACK_MM
    assert cm._lean_target["pitch"] == 0.0, "en avant pour examiner : nez a plat"
    cm.estop()
    assert all(v == 0.0 for v in cm._lean.values())
    cm = ControlModes()
    cm.inhale()
    dys = []
    t0 = _time.monotonic()
    while _time.monotonic() - t0 < cmod.INHALE_RISE_S + cmod.INHALE_FALL_S + 0.1:
        dys.append(cm.update(0.02, "tripod")["pose"]["dy"])
        _time.sleep(0.01)
    assert cmod.INHALE_DY_MM * 0.8 < max(dys) <= cmod.INHALE_DY_MM + 1e-6, "le corps monte..."
    assert abs(dys[-1]) < 0.05 and cm.is_neutral(), "... et redescend"


def test_breathing_disabled_from_pc():
    import time as _time
    cm = ControlModes()
    cm._last_activity_t = _time.monotonic() - 10.0
    cm.breathe, cm.breathe_allowed = True, False
    for _ in range(500):
        cm.update(0.02, "tripod")
    assert cm._breathe_blend < 1e-3

def test_rocky_laughs_and_perks_up():
    """Laughing (bounces that damp out) and a brisk inhale, clamped by
    the robot."""
    import time as _time
    import control_modes as cmod
    cm = ControlModes()
    cm.laugh()
    assert not cm.is_neutral(), "pas d'emote pendant qu'il rit"
    dys = []
    t0 = _time.monotonic()
    while _time.monotonic() - t0 < cmod.LAUGH_COUNT * cmod.LAUGH_PERIOD_S + 0.1:
        dys.append(cm.update(0.02, "tripod")["pose"]["dy"])
        _time.sleep(0.01)
    assert 1.0 < max(dys) <= cmod.LAUGH_DY_MM + 1e-6 and abs(dys[-1]) < 0.05 and cm.is_neutral()
    cm.inhale(0.01, 99.0, 9.0)
    assert cm._inhale_shape == (cmod.INHALE_MIN_S, 3.0, cmod.INHALE_MAX_AMP), "borne"

def test_free_rhythm_repeats():
    from emote_core import total_duration_ms
    current = {lab: (0.0, 43.0, 14.0) for lab in ("L1", "L2", "L3", "R1", "R2", "R3")}
    e = autonomy.make_rhythm_emote(current, [0.4, 0.4, 0.6])
    downs = [k for k in e["keyframes"][1:] if k["angles"] == e["keyframes"][0]["angles"]]
    assert len(downs) == 4, "une frappe de plus que d'ecarts"
    assert total_duration_ms(e) == 450 + 1400
    fast = autonomy.make_rhythm_emote(current, [0.15, 0.3])
    assert min(k["duration_ms"] for k in fast["keyframes"][1:]) >= autonomy.TAP_MIN_MOVE_MS, "ralenti"
    assert total_duration_ms(fast) == 450 + 300 + 600, "dans les memes proportions"
    many = autonomy.make_rhythm_emote(current, [0.5] * 40 + ["x"])
    assert len(many["keyframes"]) == 3 + 2 * (autonomy.RHYTHM_MAX_TAPS - 1), "borne"


def test_emotion_postures():
    import control_modes as cmod
    cm = ControlModes()
    cm.set_lean(height=-1.0, nose=-1.0)
    for _ in range(300):
        p = cm.update(0.02, "tripod")["pose"]
    assert abs(p["dy"] + cmod.LEAN_HEIGHT_MM) < 1e-6, "affaisse"
    assert abs(p["pitch"] - config.BODY_PITCH_TRIM_DEG + cmod.LEAN_NOSE_DEG) < 1e-6, "nez bas"
    assert not cm.is_neutral()


def test_blink_on_request():
    import rocky_face
    rocky_face.write_face("speaking", blink=3)
    assert rocky_face.read_face()[5] == 3
    rocky_face.write_face("speaking", blink="x")
    assert rocky_face.read_face()[5] is None
    from display.behaviors import HalBehavior
    b = HalBehavior.__new__(HalBehavior)
    b.__init__(*([None] * (HalBehavior.__init__.__code__.co_argcount - 1)))
    b.blink_t = 99.0
    b.set_rocky("speaking", blink=1)
    assert b.blink_t == 99.0, "premier compteur recu : rien"
    b.set_rocky("speaking", blink=2)
    assert b.blink_t == 0.0, "le compteur change : il cligne"

def test_twin_eyes_calm_at_rest():
    """At rest, the realistic eye's random glances (every 0.3-0.8s) made
    the twin eyes move too much."""
    import time as _time
    _, eye, beh = _twin_eyes()
    beh.state = "idle"
    eye.set_gaze(0.8, -0.6)
    assert (eye._gx, eye._gy) == (0.8 * eye.IDLE_GAZE_SCALE, -0.6 * eye.IDLE_GAZE_SCALE), "deux fois moins loin"
    eye.set_gaze(-0.9, 0.7)
    assert eye._gx == 0.8 * eye.IDLE_GAZE_SCALE, "le coup d'oeil suivant attend"
    assert eye._idle_hold_until - _time.monotonic() >= eye.IDLE_HOLD_MIN_S - 0.1
    eye._idle_hold_until = 0.0
    eye.set_gaze(-0.9, 0.7)
    assert eye._gx == -0.9 * eye.IDLE_GAZE_SCALE
    beh.state = "walk"
    eye.set_gaze(0.5, 0.0)
    assert eye._gx == 0.5, "en marche : inchange"
    beh.state = "idle"
    beh._rocky_look = (0.9, 0.5)
    eye.set_gaze(0.7, 0.0)
    assert eye._gx == 0.7, "Rocky regarde quelque chose : inchange"

def test_gamepad_lost_robot_sits_down():
    """Bluetooth chip crashed, no more STOP: Rocky loses control, the
    robot sits down (even if it was busy on the first try)."""
    import time as _time
    robot, aut = make_autonomy()
    tries = []

    def sit_down():
        tries.append(1)
        if len(tries) >= 2:      # 1st try: "already moving" (emote)
            robot.standing = False
    robot.sit_down = sit_down
    robot.modes.set_sticks(0.0, -0.5, 0.0, 0.0)
    aut.pad_lost(sit_delay_s=0.0, sit_timeout_s=3.0)
    assert not aut.active and aut.pad_lost_seq == 1, "Rocky perd la main tout de suite"
    assert robot.modes.get_sticks()["ly"] == 0.0, "la marche s'arrete"
    t0 = _time.monotonic()
    while robot.standing and _time.monotonic() - t0 < 3.0:
        _time.sleep(0.05)
    assert not robot.standing and len(tries) == 2
    robot2, aut2 = make_autonomy(active=False)
    robot2.standing = False
    robot2.sit_down = lambda: tries.append("non")
    aut2.pad_lost(sit_delay_s=0.0)
    _time.sleep(0.1)
    assert "non" not in tries and aut2.pad_lost_seq == 1, "deja couche : rien a faire"

def test_shared_bluetooth_state(tmp_path, monkeypatch):
    import bt_watchdog
    monkeypatch.setattr(bt_watchdog, "STATE_PATH", str(tmp_path / "bt.json"))
    assert bt_watchdog.read_state()["ok"], "pas de surveillant : on suppose que ca marche"
    bt_watchdog.write_state(False, 1, "reparation")
    st = bt_watchdog.read_state()
    assert st["ok"] is False and st["resets"] == 1 and st["note"] == "reparation"
    assert bt_watchdog.CRASH_RE.search("Bluetooth: hci0: hardware error 0x00")
    assert bt_watchdog.CRASH_RE.search("Bluetooth: hci0: Opcode 0x0c03 failed: -110")
    assert not bt_watchdog.CRASH_RE.search("Bluetooth: hci0: BCM4345C0 'brcm/BCM4345C0.hcd' Patch")

def test_esp32_silent_at_boot_gets_restarted():
    """First launch after the Pi boots: the ESP32 does not answer (stuck
    at startup) -> restarted via RTS, DTR released; if it answers, nothing
    happens."""
    import serial_driver as sd

    class FakeEsp32:
        def __init__(self, alive):
            self.alive, self.out, self.lines = alive, b"", []
            self.dtr = self.rts = True

        def reset_input_buffer(self):
            self.out = b""

        def write(self, data):
            self.lines.append(data)
            if self.alive and data == sd.PING:
                self.out += b"DBG:ALPHA_ERR\r\n"

        def read(self, n):
            data, self.out = self.out[:n], self.out[n:]
            return data

        def __setattr__(self, k, v):
            if k == "rts" and v is False and getattr(self, "rts", False) and not self.dtr:
                object.__setattr__(self, "alive", True)   # EN released, IO0 high: it boots
            object.__setattr__(self, k, v)

    drv = sd.SerialServoDriver(mock=True)
    drv.ser = FakeEsp32(alive=True)
    assert drv.wake_esp32() and drv.ser.lines == [sd.PING], "il repond : pas de redemarrage"
    drv.ser = FakeEsp32(alive=False)
    assert drv.wake_esp32() and drv.ser.alive and not drv.ser.dtr and not drv.ser.rts
    assert all(line == sd.PING for line in drv.ser.lines), "aucune commande de servo"


def test_l1_y_hands_control_back_fresh():
    """L1 + Y = L1 + B, plus the "fresh" signal for Rocky; only when
    control is genuinely handed back."""
    import threading
    aut = autonomy.Autonomy.__new__(autonomy.Autonomy)
    aut._lock, aut.active, aut.fresh_seq, aut._burst_start = threading.Lock(), False, 0, None
    modes = types.SimpleNamespace(set_sticks=lambda *a: None, breathe=False)
    aut.robot = types.SimpleNamespace(standing=False, modes=modes)
    aut.tof = types.SimpleNamespace(calibrate_floor=lambda: None)
    aut.rocky_last_seen = time.monotonic()
    assert not aut.enter(fresh=True) and aut.fresh_seq == 0, "robot couche : refuse, pas de signal"
    aut.robot.standing = True
    assert aut.enter() and aut.fresh_seq == 0, "L1 + B : pas a neuf"
    aut.active = False
    assert aut.enter(fresh=True) and aut.fresh_seq == 1
    import gamepad_bridge
    assert gamepad_bridge.AUTONOMY_FRESH_BUTTON == gamepad_bridge.EMOTE_Y_BUTTON
