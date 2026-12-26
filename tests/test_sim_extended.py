# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Extended simulator (sim/extended/run.py): the real robot code on the simulated body.

Most tests run on simulated time: the sleeps of the robot code advance the body.
"""
import json
import os
import socket
import sys
import threading
import time
import urllib.request
from math import degrees, hypot

import pytest

pytest.importorskip("flask_sock")
pytest.importorskip("PIL")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.join(ROOT, "sim"))      # after robot/: both have a server.py
sys.path.append(os.path.join(ROOT, "brain"))

import button_activity  # noqa: E402
import config  # noqa: E402
import robot_state  # noqa: E402
import startup  # noqa: E402
import tof  # noqa: E402
from extended import configurations, emotes  # noqa: E402
from extended.esp32 import SENTINEL_DEG, VirtualEsp32  # noqa: E402
from extended.robot import Simulator  # noqa: E402

DT = 1.0 / config.CONTROL_LOOP_HZ


@pytest.fixture
def sim(monkeypatch, tmp_path):
    monkeypatch.setattr(robot_state, "STATE_PATH", str(tmp_path / "state.json"))
    monkeypatch.setattr(button_activity, "BUTTON_ACTIVITY_PATH", str(tmp_path / "button.json"))
    monkeypatch.setattr(tof, "_singleton", None)
    monkeypatch.setattr(configurations, "PATH", str(tmp_path / "configurations.json"))
    return Simulator(os.path.join(ROOT, "robot"), sound=False)


def stand(sim, monkeypatch):
    class Clock:
        sleep = staticmethod(lambda s: sim.advance(max(1, round(s * 100))))
    with monkeypatch.context() as m:
        m.setattr(startup, "time", Clock)
        sim.robot.stand_up()
    for _ in range(25):        # the control loop always runs a while before the first stick move
        sim.robot.control_step(DT)
        sim.advance(2)


def drive(sim, seconds, **sticks):
    """Sticks held for that long, then released until he stands still."""
    slip = 0.0
    for k in range(round((seconds + 2.0) / DT)):
        on = k * DT < seconds
        sim.robot.modes.set_sticks(*(sticks.get(a, 0.0) if on else 0.0 for a in ("lx", "ly", "rx", "ry")))
        sim.robot.control_step(DT)
        sim.advance(2)
        slip = max(slip, sim.world.slip_mm_s)
    return slip


def test_firmware_smoothing_relax_and_ping():
    esp = VirtualEsp32()
    esp.write(b"S " + b" ".join([b"10.0"] * 17 + [b"999.0"]) + b"\n")
    esp.tick()
    assert esp.current[0] == pytest.approx(3.5) and esp.current[17] == SENTINEL_DEG
    assert esp.shaft[0] == pytest.approx(1.875)       # the servo turns slower than it is asked to
    esp.write(b"D 100 " + b" ".join([b"20.0"] * 18) + b"\n")
    for _ in range(10):
        esp.tick()
    assert esp.current[0] == pytest.approx((3.5 + 20.0) / 2)
    esp.reset_input_buffer()
    esp.write(b"A 2\n")
    assert b"DBG:ALPHA_ERR" in esp.read(100)
    esp.write(b"R\n")
    assert not any(esp.powered(i) for i in range(18))


def test_stands_at_the_height_of_config(sim, monkeypatch):
    assert sim.world.height() < 0.03 and not sim.robot.standing
    stand(sim, monkeypatch)
    assert sim.robot.standing and all(sim.world.contacts)
    assert sim.world.height() * 1000 == pytest.approx(config.BODY_HEIGHT_DEFAULT, abs=1.0)


@pytest.mark.parametrize("sticks, check", [
    ({"ly": -1.0}, lambda x, y, yaw: x > 0.3 and abs(y) < 0.02 and abs(yaw) < 3),      # forward
    ({"ly": 1.0}, lambda x, y, yaw: x < -0.3 and abs(y) < 0.02 and abs(yaw) < 3),      # backward
    ({"lx": 1.0}, lambda x, y, yaw: y < -0.2 and abs(x) < 0.02 and abs(yaw) < 3),      # to his right
    ({"rx": 1.0}, lambda x, y, yaw: yaw < -30 and abs(x) < 0.02 and abs(y) < 0.02),    # turns right
])
def test_sticks_move_him_the_right_way(sim, monkeypatch, sticks, check):
    stand(sim, monkeypatch)
    slip = drive(sim, 2.0, **sticks)
    assert check(*sim.world.pos, degrees(sim.world.yaw)), (sim.world.pos, degrees(sim.world.yaw))
    assert slip < 100 and sim.world.height() * 1000 == pytest.approx(130, abs=3)


def test_walls_and_obstacles_stop_him(sim, monkeypatch):
    stand(sim, monkeypatch)
    sim.world.person = {"x": 0.6, "y": 0.0, "on": True}
    drive(sim, 4.0, ly=-1.0)
    assert hypot(0.6 - sim.world.pos[0], sim.world.pos[1]) >= 0.18 + 0.20 - 1e-6 and sim.world.pos[0] > 0.1


def test_emergency_stop_drops_the_body(sim, monkeypatch):
    stand(sim, monkeypatch)
    sim.robot.emergency_stop()
    sim.advance(100)
    assert sim.world.height() < 0.03 and not any(sim.world.contacts)


def test_shutdown_never_reaches_this_computer(sim, monkeypatch):
    import server
    monkeypatch.setattr(server.subprocess, "run", lambda *a, **k: pytest.fail("shutdown was run"))
    sim.server.handle_command({"cmd": "shutdown_pi"})
    time.sleep(0.05)
    assert sim.notices == {"shutdown": 1}


def test_a_page_at_rest_leaves_the_sticks_to_the_phone(sim):
    sim.pad.sticks("page", {"ly": 0.0})
    sim.robot.modes.set_sticks(0.0, -1.0, 0.0, 0.0)
    time.sleep(0.4)
    assert sim.robot.modes.get_sticks()["ly"] == -1.0
    sim.pad.sticks("page", {"rx": 0.5})
    assert sim.robot.modes.get_sticks()["rx"] == 0.5


def test_distance_sensor_sees_the_person_and_not_the_ground(sim, monkeypatch):
    stand(sim, monkeypatch)
    assert sim.world.tof_mm() is None
    sim.world.person = {"x": 0.7, "y": 0.0, "on": True}
    assert sim.world.tof_mm() == pytest.approx(700 - 180 - 100, abs=3)


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _until(cond, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_the_real_brain_link_drives_him(sim, monkeypatch):
    """brain/hexapod_link.py over a real WebSocket: heartbeat, hand over with
    L1 + B, walk, STOP. In real time."""
    pytest.importorskip("websocket")
    pytest.importorskip("requests")
    from hexapod_link import HexapodLink
    stand(sim, monkeypatch)
    sim.start_body()
    port = _free_port()
    sim.server.start_telemetry_thread()
    threading.Thread(target=lambda: sim.server.app.run("127.0.0.1", port, threaded=True), daemon=True).start()
    assert _until(lambda: socket.socket().connect_ex(("127.0.0.1", port)) == 0, 30)
    link = HexapodLink(f"ws://127.0.0.1:{port}/ws", log=lambda *_: None)
    try:
        assert not link.walk(0.3, 0.6), "refused: he does not have control yet"
        link.start_heartbeat()
        assert _until(sim.autonomy.rocky_alive, 3)
        for name in ("L1", "B"):
            sim.pad.button(name, True)
        for name in ("B", "L1"):
            sim.pad.button(name, False)
        assert _until(lambda: link.autonomous, 3) and link.ws_heartbeat
        assert link.status()["standing"] is True
        assert link.walk(1.5, 0.6)
        assert link.wait_still(4) and sim.world.pos[0] > 0.05
        seq = link.halt_seq
        sim.pad.button("A", True)
        sim.pad.button("A", False)
        assert _until(lambda: link.halted_since(seq), 2) and sim.autonomy.active
        sim.pad.button("-", True)
        assert _until(lambda: not link.autonomous, 2)
    finally:
        link.close()


def test_camera_stream_is_not_readable_by_other_sites(sim):
    port = _free_port()
    server = sim.camera.serve("127.0.0.1", port)
    try:
        for origin, allowed in ((f"http://127.0.0.1:{port + 1}", True), ("https://example.com", False)):
            req = urllib.request.Request(f"http://127.0.0.1:{port}/stream?fps=10", headers={"Origin": origin})
            with urllib.request.urlopen(req, timeout=3) as r:
                assert ("Access-Control-Allow-Origin" in r.headers) == allowed
                assert r.headers["Content-Type"].startswith("multipart/x-mixed-replace")
                assert b"\xff\xd8" in r.read(200)
    finally:
        server.shutdown()


def test_emote_from_the_page(sim, monkeypatch):
    calls = []
    monkeypatch.setattr(sim.robot, "play_emote", lambda name, emote_data=None: (calls.append(name), time.sleep(0.25 if len(calls) == 2 else 0)))
    assert "wave" in emotes.names()
    sim.play_emote("../../robot/config")
    assert sim.emote is None and calls == []
    sim.play_emote("wave")                         # first try refused (lock taken), second one played
    assert sim.state(None)["emote"] == "wave"
    sim.play_emote("pee")                          # one at a time
    for _ in range(100):
        if sim.emote is None:
            break
        time.sleep(0.02)
    assert calls == ["wave", "wave"] and sim.notices == {}


def test_emote_refused_when_he_is_lying(sim):
    sim.play_emote("wave")
    for _ in range(100):
        if sim.emote is None:
            break
        time.sleep(0.02)
    assert sim.notices == {"emote_refused": 1}


def test_control_loop_is_not_shown_as_a_move(sim):
    """It takes the driver lock 50 times per second: the page must not flicker to "moving"."""
    lock = sim.robot._driver_busy
    assert lock.acquire(blocking=False)
    assert not lock.acquire(blocking=False)
    assert sim.state(None)["busy"] is False
    lock.since -= 1.0                              # held for one second: standing up, emote...
    assert sim.state(None)["busy"] is True
    lock.release()
    assert sim.state(None)["busy"] is False


def test_state_sent_to_the_page_is_json(sim):
    s = json.loads(json.dumps(sim.state(None)))
    assert len(s["joints"]) == 18 and len(s["rot"]) == 9 and s["standing"] is False
