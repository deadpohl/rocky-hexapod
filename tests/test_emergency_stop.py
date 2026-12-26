# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""The emergency stop relaxes the servos and nothing switches them on again:
not an emote, a curious gesture, a stand up or a sit down in progress, not even
the control tick being computed. Real main_serial.SerialHexapod, fake driver."""
import threading
import time

import pytest

import emote_now
import robot_activity
import robot_state
from config import LEG_MOUNTS
from main_serial import SerialHexapod

OFF = 999.0


class FakeDriver:
    """Same interface as SerialServoDriver; remembers whether the servos have torque."""

    def __init__(self):
        self.angles = {m[4]: (OFF, OFF, OFF) for m in LEG_MOUNTS}
        self.powered = False
        self.commits = 0

    def set_leg_angles(self, leg, coxa, femur, tibia, smooth=True):
        self.angles[leg] = (coxa, femur, tibia)

    def relax_leg(self, leg):
        self.angles[leg] = (OFF, OFF, OFF)

    def commit(self, duration_ms=None):
        self.commits += 1
        self.powered = any(a != (OFF, OFF, OFF) for a in self.angles.values())

    def relax(self):
        self.angles = {leg: (OFF, OFF, OFF) for leg in self.angles}
        self.powered = False


@pytest.fixture
def robot(monkeypatch, tmp_path):
    monkeypatch.setattr(robot_state, "STATE_PATH", str(tmp_path / "state.json"))
    monkeypatch.setattr(emote_now, "PATH", str(tmp_path / "emote.json"))
    monkeypatch.setattr(robot_activity, "ACTIVITY_PATH", str(tmp_path / "activity.json"))
    r = SerialHexapod(driver=FakeDriver())
    r.standing = True
    r.control_step(0.02)
    assert r.driver.powered
    return r


def curious(robot):
    robot.set_curious_hold(True)
    robot._curious_thread.join(timeout=10.0)


MOVES = {
    "emote": lambda r: r.play_emote("wave"),
    "curious": curious,
    "stand_up": lambda r: r.stand_up(),
    "sit_down": lambda r: r.sit_down(),
    "stand_up_theatrical": lambda r: r.stand_up_theatrical(),
    "sit_down_theatrical": lambda r: r.sit_down_theatrical(),
}


def start(robot, name):
    """Starts the move and waits until it writes to the servos."""
    before = robot.driver.commits
    move = threading.Thread(target=MOVES[name], args=(robot,), daemon=True)
    move.start()
    deadline = time.monotonic() + 5.0
    while robot.driver.commits < before + 2 and time.monotonic() < deadline:
        time.sleep(0.005)
    assert robot.driver.commits >= before + 2
    return move


@pytest.mark.parametrize("name", MOVES)
def test_stop_ends_the_move_and_the_servos_stay_relaxed(robot, name):
    move = start(robot, name)
    robot.emergency_stop()
    commits = robot.driver.commits
    move.join(timeout=1.5)
    assert not move.is_alive()
    assert not robot.driver.powered and robot.driver.commits == commits
    assert not robot._driver_busy.locked()
    if "stand" in name or "sit" in name:
        assert not robot.standing and not robot_state.is_standing()


def test_rearming_at_once_does_not_resume_the_emote(robot):
    move = start(robot, "emote")
    robot.emergency_stop()
    robot.modes.arm()
    move.join(timeout=1.5)
    assert not move.is_alive() and not robot.driver.powered
    robot.control_step(0.02)            # armed again: the control loop holds him as before
    assert robot.driver.powered


def test_no_emote_or_gesture_while_stopped(robot):
    robot.emergency_stop()
    robot.play_emote("wave")
    robot.set_curious_hold(True)
    robot._curious_thread.join(timeout=1.0)
    assert not robot.driver.powered
    assert not robot._driver_busy.locked()


@pytest.mark.parametrize("duration_mode", [False, True])
def test_stop_during_a_control_tick(robot, monkeypatch, duration_mode):
    """Stop pressed while the angles of the tick are being computed."""
    import main
    solve = main.solve_body_pose

    def stop_then_solve(*args, **kwargs):
        robot.emergency_stop()
        return solve(*args, **kwargs)
    robot.duration_mode = duration_mode
    monkeypatch.setattr(main, "solve_body_pose", stop_then_solve)
    robot.control_step(0.02)
    assert not robot.driver.powered
    assert not robot._driver_busy.locked()


def test_a_complete_emote_still_plays(robot):
    robot.play_emote("foot_stomp")
    assert robot.driver.powered and robot.driver.commits > 50
    assert not robot._driver_busy.locked()
