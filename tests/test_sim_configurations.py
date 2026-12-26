# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Leg and gait configurations of the extended simulator: the file, and Rocky walking with one."""
import copy
import json
from math import hypot

import pytest

from test_sim_extended import DT, drive, sim, stand  # noqa: F401 -- sim is a fixture

import config  # noqa: E402
import control_modes  # noqa: E402
import startup  # noqa: E402
from extended import configurations, tuning  # noqa: E402


def mine(height=150, spread=15, **gait):
    c = copy.deepcopy(tuning.DEFAULT)
    c["height"] = height
    c["feet"] = [[x + spread * x / hypot(x, y), y + spread * y / hypot(x, y)] for x, y in c["feet"]]
    c["gaits"]["tripod"].update(gait)
    return c


@pytest.fixture(autouse=True)
def original_afterwards(sim):  # noqa: F811
    yield
    tuning._set(sim.robot, None)


class Clock:
    """Stands for the time module: sleeping advances the body, not the test."""

    def __init__(self, sim, after=lambda: None):  # noqa: F811
        self.sim, self.after, self.now = sim, after, 0.0

    def sleep(self, s):
        steps = max(1, round(s * 100))
        self.sim.advance(steps)
        self.now += steps / 100
        self.after()

    def perf_counter(self):
        return self.now


def yes(_):
    return True


def names():
    return [c["name"] for c in configurations.listing()["list"]]


def test_create_change_rename_delete(sim):  # noqa: F811
    assert configurations.listing()["list"] == [] and configurations.listing()["active"] is None
    configurations.change({"op": "save", "new": True, "name": " Tall  one ", "configuration": mine()}, yes)
    assert names() == ["Tall one"]
    assert configurations.change({"op": "use", "name": "Tall one"}, yes)["active"] == "Tall one"
    configurations.change({"op": "save", "name": "Tall one", "configuration": mine(160)}, yes)
    assert configurations.listing()["list"][0]["height"] == 160
    assert configurations.change({"op": "rename", "name": "Tall one", "to": "tall one"}, yes)["active"] == "tall one"
    answer = configurations.change({"op": "delete", "name": "tall one"}, yes)
    assert answer["list"] == [] and answer["active"] is None


@pytest.mark.parametrize("request_, why", [
    ({"op": "save", "configuration": mine()}, "config_locked"), ({"op": "delete"}, "config_locked"), ({"op": "rename", "to": "x"}, "config_locked"),
    ({"op": "save", "new": True, "name": "A", "configuration": mine()}, "config_exists"),
    ({"op": "save", "new": True, "name": "Par défaut", "configuration": mine()}, "config_exists"),
    ({"op": "save", "new": True, "name": "  ", "configuration": mine()}, "config_name"),
    ({"op": "save", "name": "b", "configuration": mine()}, "config_gone"), ({"op": "use", "name": "b"}, "config_gone"),
    ({"op": "save", "new": True, "name": "b", "configuration": mine(spread=200)}, "config_reach"),
    ({"op": "use", "name": "a"}, "config_busy"),
])
def test_refusals_change_nothing(sim, request_, why):  # noqa: F811
    configurations.change({"op": "save", "new": True, "name": "a", "configuration": mine()}, yes)
    before = configurations.load()
    with pytest.raises(configurations.Refused, match=why):
        configurations.change(request_, lambda c: False)
    assert configurations.load() == before


@pytest.mark.parametrize("key, value", [("height", float("nan")), ("feet", [[0, 0]] * 5), ("gait", "gallop"), ("gaits", {})])
def test_wrong_configurations_are_refused(key, value):
    with pytest.raises(ValueError):
        configurations.check({**mine(), key: value})


def test_out_of_balance_is_refused(monkeypatch):
    monkeypatch.setattr(configurations.studio, "stance", lambda *_: {"short": [], "margin": 4.0})
    with pytest.raises(configurations.Refused, match="config_balance"):
        configurations.check(mine())


def test_damaged_file_is_kept_aside(sim, tmp_path):  # noqa: F811
    (tmp_path / "configurations.json").write_text("{", encoding="utf-8")
    assert configurations.load() == {"active": None, "list": {}}
    assert (tmp_path / "configurations.json.damaged").read_text(encoding="utf-8") == "{"
    good = {"active": "bad", "list": {"good": mine(), "bad": {"feet": []}}}
    (tmp_path / "configurations.json").write_text(json.dumps(good), encoding="utf-8")
    assert configurations.load()["active"] is None and list(configurations.load()["list"]) == ["good"]


def test_he_stands_and_walks_with_it(sim, monkeypatch):  # noqa: F811
    original = control_modes.gait_speed_cap("tripod")
    assert tuning.apply(sim.robot, configurations.check(mine(150, 15, step=60, lift=30)))
    assert control_modes.gait_speed_cap("tripod") == pytest.approx(original * 0.6)
    stand(sim, monkeypatch)
    assert sim.world.state()["pos"][2] * 1000 == pytest.approx(150, abs=2)
    drive(sim, 3.0, ly=-1.0)
    assert sim.world.pos[0] > 0.2 and abs(sim.world.pos[1]) < 0.05
    assert sim.world.state()["pos"][2] * 1000 == pytest.approx(150, abs=3)
    with monkeypatch.context() as m:
        m.setattr(startup, "time", Clock(sim))
        sim.robot.sit_down()
    sim.advance(100)
    assert not sim.robot.standing and sim.world.state()["pos"][2] < 0.03


def test_change_while_he_stands(sim, monkeypatch):  # noqa: F811
    stand(sim, monkeypatch)
    heights = []
    clock = Clock(sim, lambda: heights.append(sim.world.state()["pos"][2] * 1000))
    for c, height in ((configurations.check(mine(160)), 160), (None, config.BODY_HEIGHT_DEFAULT)):
        with monkeypatch.context() as m:
            m.setattr(startup, "time", clock)
            assert tuning.apply(sim.robot, c)
        for _ in range(25):
            sim.robot.control_step(DT)
            sim.advance(2)
        assert sim.world.state()["pos"][2] * 1000 == pytest.approx(height, abs=2)
        assert sum(sim.world.contacts) == 6
    assert min(heights) > 120 and max(abs(a - b) for a, b in zip(heights, heights[1:])) < 4       # no fall, no jump


def test_emergency_stop_during_the_change(sim, monkeypatch):  # noqa: F811
    stand(sim, monkeypatch)
    calls = []

    def stop():
        calls.append(1)
        if len(calls) == 30:
            sim.robot.emergency_stop()
    with monkeypatch.context() as m:
        m.setattr(startup, "time", Clock(sim, stop))
        assert tuning.apply(sim.robot, configurations.check(mine(160)))
    sim.advance(200)
    assert len(calls) == 30 and not sim.robot.standing and sim.world.state()["pos"][2] < 0.03
    assert sim.robot._driver_busy.acquire(timeout=0.1)
    sim.robot._driver_busy.release()


def test_emote_then_back_to_his_pose(sim, monkeypatch):  # noqa: F811
    import emote_player
    assert tuning.apply(sim.robot, configurations.check(mine(150)))
    stand(sim, monkeypatch)
    with monkeypatch.context() as m:
        m.setattr(emote_player, "time", Clock(sim))
        sim.robot.play_emote("wave")
    for _ in range(25):
        sim.robot.control_step(DT)
        sim.advance(2)
    assert sim.robot.standing and sim.world.state()["pos"][2] * 1000 == pytest.approx(150, abs=6)


def test_not_while_he_walks(sim, monkeypatch):  # noqa: F811
    stand(sim, monkeypatch)
    sim.robot.modes.set_sticks(0.0, 1.0, 0.0, 0.0)
    for _ in range(20):
        sim.robot.control_step(DT)
        sim.advance(2)
    assert sim.robot.walking and not tuning.apply(sim.robot, mine())
    assert sim.robot.body_height == config.BODY_HEIGHT_DEFAULT


def test_without_a_configuration_everything_is_the_original(sim):  # noqa: F811
    tuning._set(sim.robot, mine(step=40))
    tuning._set(sim.robot, None)
    assert config.GAIT_STEP_MAX_MM == tuning._ORIGINAL_CAPS["step"] and "tripod" not in config.GAIT_STEP_MAX_MM
    assert startup.rest_pose() == tuning._rest_pose() and sim.robot.high_step_test and sim.robot.body_height == config.BODY_HEIGHT_DEFAULT
    assert [tuning.rest_foot(i, 130, 160) for i in range(6)] == [tuning._rest_foot(i, 130, 160) for i in range(6)]
