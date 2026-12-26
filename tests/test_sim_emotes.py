# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Emote studio (sim/extended/emotes.py): same motion as the original Emote Studio and
as the robot, a body that stands on its feet, and the files of robot/emotes/."""
import copy
import json
import os
import shutil
import time
from math import hypot

import numpy as np
import pytest

from test_sim_configurations import Clock
from test_sim_extended import DT, sim, stand  # noqa: F401 -- sim is a fixture
from test_sim_studio import original  # noqa: F401 -- a fixture too

import emote_core  # noqa: E402
import main as robot_main  # noqa: E402
from extended import emotes, studio  # noqa: E402
from extended.configurations import Refused  # noqa: E402

HERE = [0.0] * 5
REST = emotes.describe(studio.REST, HERE)


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    path = tmp_path / "emotes"
    path.mkdir()
    for name in emotes.ORIGINALS:            # not the ones you made yourself
        shutil.copy(os.path.join(emotes.DIR, name + ".json"), path)
    monkeypatch.setattr(emotes, "DIR", str(path))
    return path


def on(was, **change):
    return emotes.pose({"angles": was["angles"], "at": was["at"], **change})


def lifted(leg, z=60):
    x, y, _ = REST["feet"][leg]
    return on(REST, foot={"leg": leg, "to": [x, y, z]})


def emote(*poses, **more):
    return {"description": "", "loop": False, **more, "keyframes": [
        {"angles": p["angles"], "duration_ms": 400, "hold_ms": 100, "easing": "ease_in_out"} for p in poses]}


# ------------------------------------------------------------ poses

def test_standing_pose():
    assert REST["pos"] == pytest.approx([0, 0, 130], abs=0.1) and REST["down"] == list(range(6))
    assert REST["roll"] == REST["pitch"] == 0 and not REST["over"] and not REST["belly"]


@pytest.mark.parametrize("leg", range(6))
def test_one_foot_moves_the_others_stay(leg):
    p = lifted(leg)
    assert p["feet"][leg][2] == pytest.approx(60, abs=0.2) and p["down"] == [i for i in range(6) if i != leg]
    for i in p["down"]:
        assert p["feet"][i] == pytest.approx(REST["feet"][i], abs=0.2)


def test_body_moves_on_planted_feet_and_carries_the_raised_one():
    was = lifted(1)
    p = on(was, body={"to": [15, -10, 145], "roll": 4, "pitch": 7, "turn": -9})
    assert [*p["pos"], p["roll"], p["pitch"], p["at"][2]] == pytest.approx([15, -10, 145, 4, 7, -9], abs=0.1)
    for i in p["down"]:
        assert p["feet"][i] == pytest.approx(REST["feet"][i], abs=0.3)
    assert p["angles"][3:6] == was["angles"][3:6]


def test_body_too_far_is_reported():
    assert on(REST, body={"to": [0, 0, 255], "roll": 0, "pitch": 0, "turn": 0})["short"]


def test_same_posture_as_the_robot():
    from ik import solve_body_pose
    ours = on(REST, body={"to": [12, 8, 140], "roll": 5, "pitch": -6, "turn": 7})["angles"]
    theirs = solve_body_pose(dx=12, dy=10, dz=8, roll_deg=5, pitch_deg=-6, yaw_deg=7, body_height=130)
    assert ours == pytest.approx([r[k] for r in theirs for k in ("coxa_deg", "femur_deg", "tibia_deg")], abs=0.1)


@pytest.mark.parametrize("mode, pairs", [("l2r", None), ("r2l", [1]), ("swap", None), ("swap", [2])])
def test_same_mirror_as_the_original(original, mode, pairs):  # noqa: F811
    was = on(lifted(0), foot={"leg": 4, "to": [20, -240, 30]})
    theirs, _ = original.mirror_angles(was["angles"], 130, mode, pairs)
    assert on(was, mirror={"mode": mode, "pairs": pairs})["angles"] == pytest.approx(theirs, abs=0.05)


def test_out_of_balance_he_tips_over():
    p = on(on(lifted(0), mirror={"mode": "l2r", "pairs": [0]}), foot={"leg": 1, "to": [-90, 230, 0]})
    p = on(p, mirror={"mode": "l2r", "pairs": [1]})          # both front feet up, the middle ones moved back
    assert p["pitch"] < -10


@pytest.mark.parametrize("change", [
    {"angles": [0] * 17}, {"at": [0, 0, 0]}, {"foot": {"leg": 6, "to": [0, 0, 0]}}, {"foot": {"leg": 0, "to": [0, 0]}}, {"foot": 3},
    {"body": {"to": [0, 0, float("nan")], "roll": 0, "pitch": 0, "turn": 0}}, {"mirror": {"mode": "x"}}, {"set": [0] * 3}])
def test_wrong_requests_are_refused(change):
    with pytest.raises(ValueError):
        emotes.pose({"angles": REST["angles"], "at": HERE, **change})


# ------------------------------------------------------------ the motion

@pytest.mark.parametrize("name", emotes.ORIGINALS)
def test_film_of_the_original_emotes(original, name):  # noqa: F811
    e = emotes.read(name)
    film = emotes.film({"emote": e})
    assert e["keyframes"][0]["angles"] == pytest.approx(studio.REST, abs=0.011)
    assert not film["falls"] and not any(f["over"] or f["belly"] or f["short"] for f in film["frames"])
    assert [k["angles"] for k in film["keys"]] == [pytest.approx(k["angles"], abs=0.01) for k in e["keyframes"]]
    theirs = original.emote_frames(e, 30)["frames"]
    assert len(theirs) == len(film["frames"]) - 1              # ours also has the very end
    for a, b in zip(film["frames"], theirs):
        assert a["angles"] == pytest.approx(b["angles"], abs=0.011)
    assert hypot(*film["frames"][-1]["at"][:2]) < 8            # back where he started


def test_same_angles_as_the_robot():
    """The robot shifts an emote onto the pose he is in: the studio shows that motion."""
    with open(emotes._path("aggressive_stance"), encoding="utf-8") as f:
        raw = json.load(f)
    rest = {label: tuple(studio.REST[i * 3:i * 3 + 3]) for i, label in enumerate(studio.LABELS)}
    shifted, ours = robot_main._freeze_static_legs(raw, rest), emotes.read("aggressive_stance")
    for t in range(0, 3000, 170):
        assert emote_core.sample_auto(ours, t) == pytest.approx(emote_core.sample_auto(shifted, t), abs=0.02)


def test_a_fall_is_seen_a_quick_move_is_not():
    ahead = REST
    for leg, y in ((1, 230), (4, -230)):
        ahead = on(ahead, foot={"leg": leg, "to": [70, y, 0]})
    up = on(on(ahead, foot={"leg": 0, "to": [230, 145, 90]}), mirror={"mode": "l2r", "pairs": [0]})
    gone = on(up, body={"to": [95, 0, 130], "roll": 0, "pitch": 0, "turn": 0})
    film = emotes.film({"emote": emote(REST, ahead, up, gone)})
    assert film["falls"] and all(film["times"][3][0] <= k * film["total"] / (len(film["frames"]) - 1) for k in film["falls"])
    quick = emote(REST, on(REST, body={"to": [0, 0, 130], "roll": 0, "pitch": 14, "turn": 0}))
    quick["keyframes"][1]["duration_ms"] = 90
    film = emotes.film({"emote": quick})
    assert film["fast"] and not film["falls"]


def test_feet_that_come_off_the_ground_by_themselves():
    up = on(lifted(0, 90), mirror={"mode": "l2r", "pairs": [0]})      # nothing in front to stand on: he leans on them
    assert emotes.film({"emote": emote(REST, up)})["loose"] == [1]
    assert emotes.film({"emote": emote(REST, lifted(0, 90))})["loose"] == []


def test_loop_comes_back_to_the_start():
    e = emote(REST, lifted(3), loop=True)
    film = emotes.film({"emote": e})
    assert film["total"] == 1000 and film["frames"][-1]["angles"] == pytest.approx(REST["angles"], abs=0.01)


@pytest.mark.parametrize("wrong", [
    None, {}, {"keyframes": []}, {"keyframes": [{"angles": [0] * 17}]}, {"keyframes": [3]},
    {"keyframes": [{"angles": [0] * 18, "easing": "bounce"}]}, {"keyframes": [{"angles": [0] * 18, "hold_ms": "long"}]},
    {"keyframes": [{"angles": [0] * 18}] * 101}])
def test_wrong_emotes_are_refused(wrong):
    with pytest.raises(ValueError):
        emotes.check(wrong)


# ------------------------------------------------------------ files

def test_save_rename_delete(folder):
    e = emote(REST, on(REST, body={"to": [0, 0, 130], "roll": 0, "pitch": 9, "turn": 0}), ramp_in_s=1.0)
    e["keyframes"][1]["note"] = "kept"
    assert "bow" in emotes.change({"op": "save", "name": "bow", "new": True, "emote": e})["names"]
    with open(folder / "bow.json", encoding="utf-8") as f:
        saved = json.load(f)
    assert saved["name"] == "bow" and saved["ramp_in_s"] == 1.0 and saved["keyframes"][1]["note"] == "kept"
    assert saved["keyframes"][1]["pose_vals"]["pitch"] == pytest.approx(9, abs=0.1)
    assert [k["angles"] for k in emotes.read("bow")["keyframes"]] == [pytest.approx(k["angles"], abs=0.02) for k in e["keyframes"]]
    with pytest.raises(Refused, match="emote_exists"):
        emotes.change({"op": "save", "name": "Bow", "new": True, "emote": e})
    assert "Bow" in emotes.change({"op": "rename", "name": "bow", "to": "Bow"})["names"]
    assert "Bow" not in emotes.change({"op": "delete", "name": "Bow"})["names"]
    assert sorted(p.name for p in folder.iterdir()) == [f"{n}.json" for n in emotes.ORIGINALS]


@pytest.mark.parametrize("d, why", [
    ({"op": "save", "name": "wave"}, "emote_original"), ({"op": "delete", "name": "Wave"}, "emote_original"),
    ({"op": "rename", "name": "mine", "to": "pee"}, "emote_original"), ({"op": "delete", "name": "../config"}, "emote_name"),
    ({"op": "save", "name": ""}, "emote_name"), ({"op": "delete", "name": "nobody"}, "emote_gone"), ({"op": "rename", "name": "nobody", "to": "me"}, "emote_gone")])
def test_refusals_change_nothing(folder, d, why):
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    with pytest.raises(Refused, match=why):
        emotes.change({"emote": emote(REST), **d})
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_damaged_file_is_said(folder):
    (folder / "bad.json").write_text("{")
    with pytest.raises(Refused, match="emote_broken"):
        emotes.read("bad")


def test_saved_emote_in_the_original_studio(original, folder, monkeypatch):  # noqa: F811
    monkeypatch.setattr(original, "EMOTES_DIR", str(folder))
    emotes.change({"op": "save", "name": "bow", "emote": emote(REST, lifted(2))})
    assert "bow" in original.list_emotes() and len(original.load_emote("bow")["keyframes"]) == 2


# ------------------------------------------------------------ in the simulation

def test_the_simulated_rocky_does_what_the_studio_shows(sim, monkeypatch):  # noqa: F811
    import emote_player
    stand(sim, monkeypatch)
    bow = on(REST, body={"to": [0, 0, 130], "roll": 3, "pitch": 9, "turn": 0})
    e = emotes.check(emote(REST, bow, REST))
    e["keyframes"][1]["hold_ms"] = 600
    seen = []
    with monkeypatch.context() as m:
        m.setattr(emote_player, "time", Clock(sim, lambda: seen.append(sim.world.rotation()[2].copy())))
        sim.robot.play_emote("bow", emote_data=e)
    assert np.degrees(np.arcsin(max(r[0] for r in seen))) == pytest.approx(9, abs=0.7)
    for _ in range(25):
        sim.robot.control_step(DT)
        sim.advance(2)
    assert sim.robot.standing


def test_try_stands_him_up_first(sim, monkeypatch):  # noqa: F811
    done = []
    monkeypatch.setattr(sim.robot, "stand_up", lambda: done.append("up"))
    monkeypatch.setattr(sim.robot, "play_emote", lambda name, emote_data=None: (done.append((name, len(emote_data["keyframes"]))), time.sleep(0.25)))
    assert sim.try_emote({"name": "new", "emote": emote(REST, lifted(0))}) == {"playing": "new"}
    with pytest.raises(Refused, match="emote_refused"):
        sim.try_emote({"emote": emote(REST)})
    for _ in range(100):
        if sim.emote is None:
            break
        time.sleep(0.02)
    assert done == ["up", ("new", 2)] and not sim.notices


def test_routes(sim):  # noqa: F811
    web = sim.server.app.test_client()
    assert web.get("/sim/emote-studio").status_code == 200 and web.get("/sim/emote-studio/meta").json["rest"] == studio.REST
    assert web.get("/sim/emotes").json["originals"] == list(emotes.ORIGINALS)
    assert len(web.get("/sim/emotes/wave").json["keyframes"]) == 9
    assert web.get("/sim/emotes/nobody").json == {"refused": "emote_gone"}
    e = copy.deepcopy(emote(REST, lifted(0)))
    assert len(web.post("/sim/emote-studio/film", json={"emote": e}).json["keys"]) == 2
    assert web.post("/sim/emote-studio/pose", json={"angles": studio.REST, "at": HERE}).json["down"] == list(range(6))
    assert web.post("/sim/emotes", json={"op": "save", "name": "wave", "emote": e}).json == {"refused": "emote_original"}
    assert web.post("/sim/emote-studio/film", json={}).status_code == 400
