# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Gamepad mapping: the table (pad_mapping) and its execution (PadRouter), without evdev or a robot."""
import os
import types

import pytest

import pad_mapping as M

ROBOT = os.path.dirname(os.path.abspath(M.__file__))


class Show:
    def __init__(self):
        self.on, self.keys = False, []

    def is_running(self):
        return self.on

    def start(self):
        self.on = True

    def stop(self):
        self.on = False

    def send_key(self, pressed, key):
        self.keys.append((pressed, key))


@pytest.fixture
def pad(monkeypatch):
    """-> press("L1", "B"): buttons pressed then released; .log = what the robot received."""
    from test_rocky_robot import _hal_behavior
    _hal_behavior()
    import autonomy
    import gamepad_bridge as G
    log = []

    def call(name, ret=None):
        return lambda *a, **k: (log.append((name, *a, *k.values())), ret)[1]

    modes = types.SimpleNamespace(set_posture_hold=call("posture"), set_sticks=call("sticks"),
                                  pose_reset=call("pose_reset"))
    robot = types.SimpleNamespace(
        standing=True, modes=modes, high_step_test=False, set_gait=call("gait"), set_crossing_hold=call("crossing"),
        set_curious_hold=call("curious"), set_turbo_hold=call("turbo"), set_high_step_test=call("high_step"),
        stop_walking=call("stop_walking"), play_emote=call("emote"), enter_videogame_pose=call("pose_on", True),
        exit_videogame_pose=call("pose_off"), sit_down=call("sit"), stand_up=call("stand"))
    aut = types.SimpleNamespace(active=False, enter=call("rocky"), halt=call("halt"), describe=call("describe"),
                                exit=call("exit"), user_sticks=lambda *a: True)
    monkeypatch.setattr(autonomy, "of", lambda r: aut)
    monkeypatch.setattr(G, "write_button_activity", lambda: None)
    monkeypatch.setattr(G, "_toggle_display", call("screen"))
    monkeypatch.setattr(G.PadRouter, "_thread", staticmethod(lambda fn, *a: fn(*a)))

    def make(shoot=None):
        r = G.PadRouter(robot, Show(), Show(), M.active(shoot or {}))

        def send(name, value):
            r.event(M.EV_KEY, M.BUTTONS[name], value, {})

        def press(*names):
            log.clear()
            for n in names:
                send(n, 1)
            for n in reversed(names):
                send(n, 0)
            return [x for x in log if x[0] != "posture"]
        return types.SimpleNamespace(router=r, send=send, press=press, log=log, aut=aut, robot=robot)
    return make


def test_table_is_consistent(pad):
    direct = {a for a in M.ACTIONS if not a.startswith("gait:") and a not in M.HOLD_ACTIONS}
    assert set(pad().router.actions) == direct, "every action of the table has its code, and the other way around"
    for action in M.MAPPING.values():
        assert M.label(action)
        if action.startswith("emote:"):
            assert os.path.exists(os.path.join(ROBOT, "emotes", action[6:] + ".json"))


def test_shoot_is_empty():
    assert M.SHOOT == {}, "SHOOT is emptied after the event"


def test_button_alone(pad):
    p = pad()
    assert p.press("A") == [("emote", "defensive_aggressive")]
    assert p.press("X") == [("crossing", True), ("crossing", False)]
    assert p.press("Y") == [("curious", True), ("curious", False)]
    assert p.press("left") == [("gait", "tripod")]
    assert p.press("+") == [("pose_reset",)] and p.press("square") == [("screen",)]
    assert p.press("L3") == [("sit",)]
    assert p.press("R3") == [("turbo", True), ("turbo", False)]
    assert p.press("down") == []


def test_dpad_as_axes(pad):
    p = pad()
    for code, value, gait in ((16, -1, "tripod"), (17, -1, "tetrapod"), (16, 1, "metachronal")):
        p.log.clear()
        p.router.event(M.EV_ABS, code, value, {})
        p.router.event(M.EV_ABS, code, 0, {})
        assert p.log == [("gait", gait)]
    p.send("L1", 1)
    p.log.clear()
    p.router.event(M.EV_ABS, 17, 1, {})
    assert p.log == [("posture", "left", None), ("high_step", True)]


def test_l1_starts_things_and_drops_its_posture(pad):
    p = pad()
    assert p.press("L1", "B") == [("rocky",)]
    assert p.log[:2] == [("posture", "left", "2"), ("posture", "left", None)]
    assert p.press("L1", "Y") == [("rocky", True)]
    assert p.press("L1", "down") == [("high_step", True)]
    for free in ("A", "X", "+", "square", "L3", "right"):
        assert p.press("L1", free) == [], "L1 + a free button: nothing, not the action of the button alone"


def test_a_held_button_is_always_released(pad):
    p = pad()
    p.send("X", 1)
    p.send("L1", 1)
    p.log.clear()
    p.send("X", 0)
    assert p.log == [("crossing", False)]
    p.send("L1", 0)
    p.send("X", 1)
    p.log.clear()
    p.router.release_all()
    assert ("crossing", False) in p.log and not p.router.holds


def test_rocky_in_control(pad):
    p = pad()
    p.aut.active = True
    assert p.press("A") == [("halt",)]
    assert p.press("X") == [("describe",)]
    assert p.press("B") == p.press("L2") == p.press("up") == [("exit", "bouton manette")]
    assert p.press("-") == [("exit", "bouton -")]


def test_shoot_takes_priority(pad):
    p = pad({"L1+A": "skin", "R3": "emote:pee", "Rocky+L2": "describe"})
    assert p.press("R3") == [("emote", "pee")]
    p.aut.active = True
    assert p.press("L2") == [("describe",)]


@pytest.mark.parametrize("bad", [{"L1+Z": "skin"}, {"L1+A": "nope"}, {"L2": "skin"}, {"-": "skin"},
                                 {"A": "describe"}, {"Rocky+L2": "skin"}, {"Rocky+A": "describe"}])
def test_wrong_shoot_is_ignored(bad):
    assert M.active(bad) == M.MAPPING


def test_mapping_page(monkeypatch):
    flask = pytest.importorskip("flask")
    monkeypatch.setitem(M.SHOOT, "L1+A", "skin")
    app = flask.Flask("t", template_folder=os.path.join(ROBOT, "templates"))
    with app.app_context():
        html = flask.render_template("mapping.html", sections=M.rows())
    for text in ("L1 + B", "L1 + down", "Turbo", "temporary", "body tilt"):
        assert text in html
    assert html.count('tag warn">') == 1
