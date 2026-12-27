# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Test with his real weight (sim/extended/physics.py): the same robot as
run_pybullet.py, and verdicts that can be checked by hand."""
import os
import subprocess
import sys
from math import hypot

import pytest

from test_sim_extended import sim  # noqa: F401 -- a fixture; also sets sys.path

import config  # noqa: E402
from extended import configurations, emotes, physics, studio  # noqa: E402

DEFAULT = configurations.listing()["default"]
REST = studio.describe(studio.REST, config.BODY_HEIGHT_DEFAULT)
PHYSICS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sim", "physics")


@pytest.fixture
def bullet():
    return pytest.importorskip("pybullet")


def lifted(*legs):
    p = REST
    for leg in legs:
        x, y, _ = REST["feet"][leg]
        p = studio.pose({"angles": p["angles"], "height": p["height"], "foot": {"leg": leg, "to": [x, y, 50]}})
    return {"kind": "pose", "angles": p["angles"], "height": p["height"]}


def walk(name, step=60, turn=0, direction=0):
    return {"kind": "gait", "name": name, "step": step, "turn": turn, "direction": direction,
            "lift": DEFAULT["gaits"][name]["lift"], "feet": DEFAULT["feet"], "height": DEFAULT["height"]}


def test_standing_holds(bullet):
    r = physics.film(lifted())
    assert r["verdict"] == "holds" and r["tilt"] < 0.5 and r["drop"] < 2 and r["slip"] < 2 and r["walked"] is None
    assert len(r["frames"]) == physics.HOLD_S * r["fps"] + 1
    last = r["frames"][-1]
    assert last["down"] == list(range(6)) and last["pos"][2] == pytest.approx(config.BODY_HEIGHT_DEFAULT, abs=2)
    assert last["joints"] == pytest.approx(REST["joints"], abs=0.02)


def test_the_load_on_the_servos_is_the_weight(bullet):
    """Fewer feet on the ground: more torque. And six legs carry him far from the limit."""
    six, three = physics.film(lifted()), physics.film(lifted(0, 2, 4))
    assert three["verdict"] == "holds" and three["frames"][-1]["down"] == [1, 3, 5]
    assert 0.05 < six["load"] < 0.3 and three["load"] > 1.8 * six["load"]


def test_too_few_feet_tips_over(bullet):
    r = physics.film(lifted(0, 3))                   # both front legs
    assert r["verdict"] == "tipped" and r["tilt"] > physics.TIPPED_DEG and r["when"] < 1.5
    assert r["frames"][-1]["rot"][6] < -0.1                     # nose down


@pytest.mark.parametrize("name", config.GAIT_FREQUENCIES)
def test_gaits_walk_and_turn_as_asked(bullet, name):
    r = physics.film(walk(name))
    assert r["verdict"] == "holds" and r["walked"]["way"] == pytest.approx(1, abs=0.1)
    assert r["frames"][-1]["pos"][0] > 100
    right = physics.film(walk(name, step=0, turn=10))
    assert right["walked"] == {"turn": pytest.approx(1, abs=0.15)} and right["frames"][-1]["rot"][3] < 0


def test_walking_to_the_right(bullet):
    r = physics.film(walk("tripod", direction=90))
    x, y, _ = r["frames"][-1]["pos"]
    assert y < -200 and abs(x) < 60


def test_emote(bullet):
    r = physics.film({"kind": "emote", "emote": emotes.read("foot_stomp")})
    assert r["verdict"] == "holds" and hypot(*r["frames"][-1]["pos"][:2]) < 5


def test_pasted_poses(bullet):
    r = physics.film({"kind": "poses", "frames": [studio.REST, lifted(1)["angles"]], "cycle_s": 1})
    assert len(r["frames"]) == 2 * r["fps"] + 1 and 1 not in r["frames"][-1]["down"]


def test_same_height_as_run_pybullet(bullet):
    """run_pybullet.py prints the center of mass of the body, 19.55 mm above the hips."""
    out = subprocess.run([sys.executable, os.path.join(PHYSICS, "run_pybullet.py"), "--test"], capture_output=True, text=True).stdout
    height = float(out.split("h=")[1].split(" ")[0])
    assert physics.film(lifted())["frames"][-1]["pos"][2] + 19.55 == pytest.approx(height, abs=0.5)


def test_without_pybullet(monkeypatch):
    monkeypatch.setattr(physics, "_run", lambda *_: {"missing": True})
    command = physics.film(lifted())["missing"]
    assert sys.executable in command
    assert os.path.exists(os.path.join(os.path.dirname(PHYSICS), "..", command.split(" -r ")[1]))


def test_a_crash_and_a_wrong_request_say_so(monkeypatch):
    monkeypatch.setattr(physics.sys, "executable", "false" if os.name != "nt" else "where")
    with pytest.raises(configurations.Refused, match="weight_failed"):
        physics.film(lifted())
    for wrong in ({}, {"kind": "pose"}, {"kind": "gait", "name": "tripod"}, {"kind": "emote"}, {"kind": "poses", "frames": []}):
        with pytest.raises(ValueError):
            physics.film(wrong)


def test_route(sim):  # noqa: F811
    answer = sim.server.app.test_client().post("/sim/physics", json={"kind": "nothing"})
    assert answer.status_code == 400 and "kind" in answer.get_json()["error"]
