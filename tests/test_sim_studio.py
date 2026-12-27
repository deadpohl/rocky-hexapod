# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Leg and gait studio (sim/extended/studio.py): same numbers as the original simulator."""
import importlib.util
import math
import os
import sys

import pytest

pytest.importorskip("numpy")
SIM = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sim")
sys.path.append(SIM)      # after robot/: both have a server.py

import config  # noqa: E402
from extended import studio, tuning  # noqa: E402

REST = studio.meta()["rest"]
FEET = tuning.DEFAULT["feet"]


@pytest.fixture(scope="module")
def original():
    spec = importlib.util.spec_from_file_location("original_simulator", os.path.join(SIM, "server.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_same_limits_and_starting_poses_as_the_original(original):
    theirs, ours = original.build_meta(), studio.meta()
    assert ours["limits"] == [tuple(theirs["limits_wire"][k]) for k in theirs["servo_keys"]]
    assert ours["rest"]["angles"] == pytest.approx(theirs["rest_wire"], abs=0.01)
    assert ours["neutral"]["height"] == pytest.approx(theirs["neutral_body_height"], abs=0.01)
    assert ours["gait_names"] == list(theirs["gaits"])


def test_same_feet_as_the_original(original):
    angles = [5.0, 20.0, 30.0, -10.0, 40.0, 60.0, 0.0, -20.0, 10.0] * 2
    theirs = original.fk_frames([angles], 150.0)[0]["legs"]
    for ours, leg in zip(studio.describe(angles, 150.0)["feet"], theirs):
        assert ours == pytest.approx([leg["foot"][0], leg["foot"][2], leg["foot"][1]], abs=0.01)


@pytest.mark.parametrize("name", ["tripod", "wave", "ripple", "metachronal", "tetrapod"])
@pytest.mark.parametrize("direction, turn", [(0, 0), (90, 0), (-30, 8)])
def test_same_gait_as_the_original(original, monkeypatch, name, direction, turn):
    # The original leaves out the swing excursion that the robot adds on some gaits
    monkeypatch.setattr(studio, "gait_radial_amplitude", lambda gait: 0.0)
    ours = studio.gait({"name": name, "step": 40, "direction": direction, "turn": turn, "lift": 35, "height": 130, "feet": FEET, "frames": 20})
    theirs = original.gait_frames(name, 40, 35, direction, math.radians(turn) * config.REST_REACH / 40, 20, 130)
    for a, b in zip(ours["frames"], theirs["frames"], strict=True):
        assert a["angles"] == pytest.approx(b["angles"], abs=0.02)


def test_out_of_reach_is_reported():
    asked = {"name": "tripod", "direction": 0, "turn": 0, "height": 130, "feet": FEET, "frames": 40}
    assert not any(f["short"] for f in studio.gait({**asked, "step": 40, "lift": 35})["frames"])
    assert any(f["short"] for f in studio.gait({**asked, "step": 300, "lift": 150})["frames"])


def test_gait_walks_around_the_feet_of_the_pose():
    wide = [[x * 1.1, y * 1.1] for x, y in FEET]
    asked = {"name": "tripod", "step": 40, "direction": 0, "turn": 0, "lift": 35, "height": 120, "frames": 20}
    a, b = studio.gait({**asked, "feet": FEET})["frames"], studio.gait({**asked, "feet": wide})["frames"]
    for leg in range(6):
        middle = [sum(f["feet"][leg][1] for f in frames) / 20 for frames in (a, b)]
        assert middle[1] - middle[0] == pytest.approx(wide[leg][1] - FEET[leg][1], abs=0.5)
    assert tuning.rest_foot(0) == tuning._rest_foot(0)        # only for that call


def test_foot_goes_where_it_is_pulled():
    before = studio.pose(REST)
    to = [before["feet"][3][0] + 20, before["feet"][3][1] - 10, 40]
    after = studio.pose({**REST, "foot": {"leg": 3, "to": to}})
    assert after["feet"][3] == pytest.approx(to, abs=0.05) and not after["short"]
    assert after["angles"][:9] == before["angles"][:9] and 3 not in after["down"]
    far = studio.pose({**REST, "foot": {"leg": 3, "to": [900, -900, 0]}})
    assert far["short"] == [3] and not far["over"]        # stops at the limits of the servos


def test_body_moves_above_its_feet():
    low = studio.pose({**REST, "lift_to": 100})
    assert low["height"] == 100 and not low["short"]
    for a, b in zip(low["feet"], studio.pose(REST)["feet"]):
        assert a == pytest.approx(b, abs=0.05)
    hanging = studio.pose({"angles": REST["angles"], "height": 200})
    assert hanging["down"] == [] and hanging["margin"] is None
    assert studio.pose({**hanging, "ground": True})["height"] == pytest.approx(130, abs=0.05)


def test_servo_beyond_its_limits_is_reported():
    angles = list(REST["angles"])
    angles[4] = config.joint_limits("L2", "femur")[1] + 5
    assert studio.pose({"angles": angles, "height": 130})["over"] == [4]


def test_balance():
    square = studio.hull([(0, 0), (100, 0), (100, 100), (0, 100), (50, 50)])
    assert len(square) == 4
    assert studio.margin(square, (50, 30)) == pytest.approx(30)
    assert studio.margin(square, (-10, 50)) == pytest.approx(-10)
    assert studio.margin(square[:2], (0, 0)) is None
    # Three feet of the same side in the air: he tips over
    pose = studio.pose(REST)
    for leg in range(3):
        pose = studio.pose({**pose, "foot": {"leg": leg, "to": [*pose["feet"][leg][:2], 50]}})
    assert pose["down"] == [3, 4, 5] and pose["margin"] < 0


@pytest.mark.parametrize("call, data", [
    ("pose", {}), ("pose", {"angles": [0] * 17, "height": 130}), ("pose", {"angles": [0] * 17 + [float("nan")], "height": 130}),
    ("pose", {"angles": [0] * 18, "height": "high"}), ("pose", {**REST, "foot": {"leg": 6, "to": [0, 0, 0]}}), ("pose", {**REST, "foot": 3}),
    ("poses", {"frames": []}), ("poses", {"frames": [[0] * 18] * 601}), ("gait", {"name": "gallop"}), ("gait", {"name": "tripod"}),
    ("gait", {"name": "tripod", "step": 40, "direction": 0, "turn": 0, "lift": 35, "height": 130, "feet": [[0, 0]], "frames": 20}),
])
def test_wrong_requests_are_refused(call, data):
    with pytest.raises(ValueError):
        getattr(studio, call)(data)
