# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
main.py -- entry point of the hexapod robot.

Sets up the whole system, runs the control loop and the web server.
"""

import json
import os
import signal
import sys
import threading
import time
from math import exp, hypot, cos, sin, radians

from config import (
    BODY_HEIGHT_DEFAULT, STEP_LENGTH_DEFAULT, STEP_HEIGHT_DEFAULT, SPEED_DEFAULT,
    DEFAULT_GAIT, GAIT_FREQUENCIES, GAIT_SWING_RATIOS, CONTROL_LOOP_HZ,
    SAFETY_SPEED_LIMIT, SAFETY_ENABLE, LEG_MOUNTS, LEG_INDEX,
    CROSSING_STEP_HEIGHT_MM, CROSSING_SPEED_SCALE,
    CROSSING_BODY_HEIGHT_BOOST_MM, POSE_DY_UP_MM, POSE_PITCH_MAX_DEG,
    CROSSING_BLEND_TAU_S, GAIT_SWITCH_BLEND_S,
    FOOT_GROUNDED_EPS_MM, STOP_STEP_THRESHOLD_MM, WALK_FINISH_STEP_MAX_S,
    REST_REACH, POSE_DY_UP_REACH_COMPENSATION_MM,
    TEST_HIGH_STEP_HEIGHT_MM, TURBO_BLEND_TAU_S,
)
from ik import solve_leg, get_rest_foot_position, solve_body_pose, unsolve_body_pose
from gait import compute_all_foot_positions_velocity, get_leg_phase
from servo_driver import ServoDriver
from server import HexapodServer
from control_modes import (ControlModes, _dz, gait_step_height_cap,
                            gait_step_max_cap, gait_rot_max_cap,
                            gait_speed_cap, gait_omega_cap, crossing_freq_cap,
                            gait_radial_amplitude, turbo_params)
from startup import (
    boot_sequence, boot_sequence_theatrical,
    sit_down as startup_sit_down,
    sit_down_theatrical as startup_sit_down_theatrical,
    rest_pose,
)
from emote_player import play_on_driver
from emote_core import clamp_to_limits
from robot_activity import write_activity
from display_state import read_display_on
from trajectory import TrajectoryRecorder
from pose_builder import PoseBuilder
from robot_state import write_state

ALL_LEGS = [m[4] for m in LEG_MOUNTS]
EMOTES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "emotes")


def _freeze_static_legs(emote, reference):
    """Return a copy of the emote SHIFTED onto the robot's REAL current pose
    (reference): each joint gets a CONSTANT offset (reference - keyframe_0)
    applied to EVERY keyframe. The relative shape of the motion (the intended
    choreography) is kept exactly, only the ABSOLUTE starting value changes.

    Why: keyframe 0 is meant to be the neutral starting pose, but it no longer
    matches the real rest pose after a recalibration (body height, ground
    level calibration...). The ramp-in (emote_player.py::_ramp_with_lift)
    then saw EVERY leg as moving (from != to) and lifted them all at once,
    before the intended choreography even started. Correcting only the legs
    that never move in the file was not enough: in an emote where every leg
    moves at some point (e.g. defensive_aggressive) nothing got corrected.
    A truly static leg (same value in every keyframe) simply ends up frozen
    on `reference`; a moving leg restarts from the right base while its
    RELATIVE motion (the gap between its own keyframes) stays the same."""
    kfs = emote.get("keyframes", [])
    if not kfs:
        return emote
    n_legs = len(kfs[0]["angles"]) // 3
    first = kfs[0]["angles"]
    offset = [0.0] * (n_legs * 3)
    for i, label in enumerate(ALL_LEGS):
        for j in range(3):
            idx = i * 3 + j
            offset[idx] = reference[label][j] - first[idx]
    out = json.loads(json.dumps(emote))
    for kf in out["keyframes"]:
        kf["angles"] = [a + o for a, o in zip(kf["angles"], offset)]
    return out


# Recorded trajectories ("Big Red Button"): 18-angle format.
TRAJECTORIES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trajectories")


class MoveStopped(Exception):
    """Emergency stop while a move was writing to the servos."""


class StoppableDriver:
    """The robot's driver for one move (emote, stand up, one control tick...).

    These moves write to the driver from their own thread. After an emergency
    stop their next frame would switch the relaxed servos on again, so from
    then on every call raises MoveStopped, which ends the move. Re-arming does
    not bring an interrupted move back."""

    def __init__(self, robot):
        self._robot = robot
        self._count = robot._stop_count

    def __getattr__(self, name):
        method = getattr(self._robot.driver, name)

        def call(*args, **kwargs):
            with self._robot._stop_lock:
                if self._robot._stop_count != self._count:
                    raise MoveStopped
                return method(*args, **kwargs)
        return call


class Hexapod:
    """Central robot state and control loop."""

    def __init__(self, mock_servos=False, driver=None):
        # Injectable driver (e.g. SerialServoDriver to the ESP32)
        self.driver = driver if driver is not None else ServoDriver(mock=mock_servos)

        # Walking state
        self.walking = False
        self.gait = DEFAULT_GAIT
        self.speed = SPEED_DEFAULT
        self.body_height = BODY_HEIGHT_DEFAULT
        self.step_length = STEP_LENGTH_DEFAULT
        self.step_height = STEP_HEIGHT_DEFAULT

        # Raw motion commands (-1 to +1), as received from the joystick,
        # BEFORE filtering.
        self.move_x = 1.0
        self.move_z = 0.0
        self.rotation = 0.0

        # Driving modes layer: sticks -> commands mapping shared by gamepad and
        # web, 6DOF body pose, deadman, watchdog. It drives control_step (single
        # path); the old commands (set_move/start/stop) are translated into it
        # for compatibility.
        self.modes = ControlModes()
        self._did_output = False   # True if this tick sent angles (see SerialHexapod)

        # Gait phase
        self.gait_time = 0.0

        # Stance memory per leg (see gait.py, "STANCE WITH MEMORY" block). A
        # grounded foot is no longer repositioned from the command: its
        # position is integrated tick by tick, so moving the stick no longer
        # drags the feet already on the ground. Cleared on every event that
        # makes the stored position stale (walk stop, gait change), otherwise
        # the next tick would start from an outdated contact.
        self._gait_anchors = {}

        # Telemetry
        self.last_angles = {}
        self.last_feet = []
        self._activity_tick = 0   # throttles write_activity (see control_step)

        # Lock for concurrent changes
        self.lock = threading.Lock()

        # Standing / lying down. A separate lock from self.lock (which guards
        # short attribute reads/writes): this one stays held for the WHOLE of
        # stand_up()/sit_down() (several seconds, staged) so that
        # control_step() cannot write to the driver AT THE SAME TIME.
        #
        # Defaults to False: at power-up the robot lies inert on the floor,
        # legs in any position (no torque). Going straight to rest
        # (go_to_rest(), smooth=False, without relax()) would send a sudden
        # unstaged move from an unknown real position, exactly the jump
        # stand_up()/boot_sequence() exist to avoid (relax first, THEN smooth
        # ground->rest interpolation). The robot stays inert until an explicit
        # stand_up() (gamepad TRIGGER button, or web button, see server.py
        # "toggle_stand").
        self.standing = False
        self._driver_busy = threading.Lock()
        # Emergency stop: number of stops so far, and the lock that puts each
        # servo write either before the stop or nowhere (see StoppableDriver).
        self._stop_count = 0
        self._stop_lock = threading.RLock()

        # "Rough ground" high step (D-pad down toggle, see gamepad_bridge.py).
        # ON by default: the normal walk (per gait cap, see
        # GAIT_STEP_HEIGHT_MM) dragged the feet too much, so the high lift is
        # the everyday setting. The D-pad down toggle now switches BACK to the
        # lower per gait lift. See config.py::TEST_HIGH_STEP_HEIGHT_MM and
        # set_high_step_test().
        self.high_step_test = True

        # Trajectory recorder ("Big Red Button").
        self.recorder = TrajectoryRecorder(hz=20)

        # "Crossing" mode, HELD on X: active only while the button is held
        # (see pad_mapping.py, "crossing"). Reduced speed, raised
        # body and feet lifted much higher, to pass a one-off obstacle (cable,
        # door sill, rug), then walk on normally when released. Does NOT touch
        # the persistent settings (gait/speed): nothing to restore, so nothing
        # to forget in a degraded mode.
        self.crossing_hold = False

        # Turbo while a button is held (R3), see config.TURBO_GAITS: longer steps
        # and a faster cadence, blended in progressively (_turbo_blend 0..1).
        self.turbo_hold = False
        self._turbo_blend = 0.0

        # _last_target_feet = positions sent on the previous tick (BODY frame).
        self._last_gait = self.gait
        self._last_target_feet = None

        # Gait change without sliding (see control_step): the gait that REALLY
        # drives the legs (self.gait = the one requested, adopted only when the
        # 6 feet are on the ground) and the speed ramp (old cap / new cap -> 1).
        self._walk_gait = None
        self._switch_v = None
        self._resync_now = False   # gait just adopted: realign the phase

        # Walk extension to FINISH THE CURRENT STEP (see
        # config.py::FOOT_GROUNDED_EPS_MM). The deadman cuts the walk at an
        # arbitrary instant of the cycle: a leg can be in the air, and it used
        # to be slammed to the ground in one tick. Time already granted,
        # bounded by WALK_FINISH_STEP_MAX_S.
        self._finish_step_s = 0.0
        # Cadence frozen while stopping (see control_step). None = stick
        # held, normal speed driven cadence.
        self._stop_freq = None
        # Feet held when stopping (see control_step, STOP block): the robot
        # stops on the pose it is in, not on the rest pose.
        # None = no hold active. Reset to None by _reset_foot_state() as soon
        # as the feet are repositioned outside control_step.
        self._hold_feet = None
        # Last 6DOF pose really applied by solve_body_pose (see
        # control_step), needed by unsolve_body_pose to rebuild a foot
        # position from wire angles written outside the cycle (emote, curious
        # gesture). None before the first tick.
        self._last_pose_out = None

        # Progressive blend of the crossing mode: 0.0=normal, 1.0=full
        # crossing. Switching body_h/step_h/speed at once made the feet jump
        # by up to 42.6mm; ramped like the pose instead, see control_step().
        self._crossing_blend = 0.0

        # Firmware interpolation mode (anti-jitter test):
        # False = "S"/ALPHA (default), True = "D"/bounded duration. Only
        # relevant with SerialHexapod (main_serial.py), the only one that
        # calls driver.commit(), see set_interp_mode().
        self.duration_mode = False

        # Held "curious" gesture: unlike play_emote() (fixed sequence, not
        # interruptible), R1 reaches forward while the button is held and goes
        # back to rest as soon as it is released, at any point of the
        # trajectory. See set_curious_hold().
        self._curious_pressed = False
        self._curious_thread = None

        # Live "pose builder" driving (see pose_builder.py): build a sequence
        # by hand directly on the real robot, joint by joint
        # plus body posture with fixed feet, because a sequence computed in
        # simulation alone cannot be validated (real stability is not
        # captured by the joint margins). Separate file, almost no logic here.
        self.pose_builder = PoseBuilder(self)

    def go_to_rest(self):
        """Put the robot in its rest pose (standing, feet on the ground)."""
        for i in range(6):
            foot = get_rest_foot_position(i, self.body_height)
            result = solve_leg(i, foot, self.body_height)
            label = LEG_MOUNTS[i][4]
            self.driver.set_leg_angles(
                label, result["coxa_deg"], result["femur_deg"], result["tibia_deg"],
                smooth=False  # direct move for the rest pose
            )


    def _current_wires(self):
        """Wire angles REALLY commanded on the last tick (6 legs), or the
        clamped rest pose if no tick has run yet. Used to know the real
        starting pose before writing to the driver outside the control
        cycle."""
        if self.last_angles:
            return {lab: (self.last_angles[lab]["coxa"],
                          self.last_angles[lab]["femur"],
                          self.last_angles[lab]["tibia"])
                    for lab in ALL_LEGS}
        current_raw = rest_pose()
        current_flat, _ = clamp_to_limits(
            [v for lab in ALL_LEGS for v in current_raw[lab]])
        return {lab: tuple(current_flat[i*3:i*3+3])
                for i, lab in enumerate(ALL_LEGS)}

    def _reset_foot_state(self, hold_wires=None):
        """Forget the feet held at stop AND the stance memory.

        Call it as soon as the feet are repositioned OUTSIDE control_step
        (stand up, sit down, emote, curious gesture): those sequences write
        directly to the driver, so without this the next tick would force the
        feet back where they were before (see gait.py, "STANCE WITH MEMORY"
        block).

        hold_wires: {label: (coxa,femur,tibia)}. If given, the feet held at
        stop are updated to the REAL pose this sequence just left, instead of
        being forgotten. Without it (hold_wires=None), the next tick falls
        back to get_rest_foot_position() (the true rest pose) WHEREVER the
        robot was, in one instant jump. Right for stand up/sit down (they END
        at the real rest pose, see startup.py), wrong for an emote or gesture
        that hands back control in any pose (the robot snapped to neutral
        right after an emote).

        WARNING: converting wire angles to a foot position is NOT a plain FK:
        solve_body_pose applies a rotation (permanent chassis trim, ALWAYS
        active, see BODY_ROLL_TRIM_DEG/PITCH_TRIM_DEG) before the IK, and a
        raw FK does not undo it (a version that ignored it jumped 16.7mm on
        the next tick while nothing had moved). unsolve_body_pose() (ik.py)
        applies the exact inverse of that rotation, with the pose REALLY
        captured on the last tick (self._last_pose_out), not an assumed one."""
        if hold_wires is not None:
            p = self._last_pose_out or {"dx": 0.0, "dy": 0.0, "dz": 0.0,
                                        "roll": 0.0, "pitch": 0.0, "yaw": 0.0}
            wires_list = [hold_wires[lab] for lab in ALL_LEGS]
            self._hold_feet = unsolve_body_pose(
                wires_list, p["dx"], p["dy"], p["dz"],
                p["roll"], p["pitch"], p["yaw"], body_height=self.body_height)
        else:
            self._hold_feet = None
        self._finish_step_s = 0.0
        self._gait_anchors.clear()

    def stoppable_driver(self):
        """The driver, for ONE move: raises MoveStopped after an emergency stop."""
        return StoppableDriver(self)

    def _stopped_lying(self, what):
        """Emergency stop while standing up or sitting down: the servos are
        relaxed, he is on the floor. Marked as not standing, so that the next
        stand up starts from the ground."""
        self.standing = False
        write_state(False)
        self._reset_foot_state()
        print(f"[CMD] {what} interrupted by the emergency stop.")

    def stand_up(self):
        """Safe stand up sequence (staged, see startup.py), NOT go_to_rest()
        which is a direct unstaged move. Holds _driver_busy during the whole
        sequence: control_step() does not touch the driver until it ends."""
        if not self._driver_busy.acquire(blocking=False):
            print("[CMD] Already moving, stand up ignored.")
            return
        try:
            boot_sequence(self.stoppable_driver(), relax_wait=0.0)
            self.standing = True
            self._reset_foot_state()
            print("[CMD] Standing.")
        except MoveStopped:
            self._stopped_lying("Stand up")
        finally:
            self._driver_busy.release()

    def stand_up_theatrical(self):
        """"Theatrical wake up" (video effect): legs unfolded one by one
        instead of all together, eye on from the start. See
        startup.py::stand_up_theatrical() for the details and why only the
        "legs not yet loaded" phase is staged (the real lift stays
        simultaneous, otherwise the chassis tips over instead of rising)."""
        if not self._driver_busy.acquire(blocking=False):
            print("[CMD] Already moving, theatrical wake up ignored.")
            return
        try:
            boot_sequence_theatrical(self.stoppable_driver())
            self.standing = True
            self._reset_foot_state()
            print("[CMD] Standing (theatrical wake up).")
        except MoveStopped:
            self._stopped_lying("Theatrical wake up")
        finally:
            self._driver_busy.release()

    def sit_down(self):
        """Reverse of stand_up(): smooth descent (see startup.sit_down)."""
        if not self._driver_busy.acquire(blocking=False):
            print("[CMD] Already moving, sit down ignored.")
            return
        try:
            startup_sit_down(self.stoppable_driver())
            self.standing = False
            self._reset_foot_state()
            print("[CMD] Lying down.")
        except MoveStopped:
            self._stopped_lying("Sit down")
        finally:
            self._driver_busy.release()

    def sit_down_theatrical(self):
        """"Theatrical shutdown" (video effect, counterpart of
        stand_up_theatrical()): legs released one by one after the descent,
        eye off from the start. See startup.py::sit_down_theatrical() for
        the details."""
        if not self._driver_busy.acquire(blocking=False):
            print("[CMD] Already moving, theatrical shutdown ignored.")
            return
        try:
            startup_sit_down_theatrical(self.stoppable_driver())
            self.standing = False
            self._reset_foot_state()
            print("[CMD] Lying down (theatrical shutdown).")
        except MoveStopped:
            self._stopped_lying("Theatrical shutdown")
        finally:
            self._driver_busy.release()

    def play_emote(self, name, emote_data=None):
        """emote_data: an already built emote (dict, e.g. the rhythmic taps of
        the dance, see autonomy.make_tap_emote) played instead of the file;
        None (gamepad) = play the file.

        Plays emotes/<name>.json on the real driver, holding _driver_busy
        (like stand_up()/sit_down()): control_step() skips its ticks for the
        whole emote. Blocking (call it from a thread, see
        pad_mapping.py).

        Emotes captured with Emote Studio store ABSOLUTE angles. If the trim
        or calibration changed since, the legs meant to stay on the ground
        no longer match the real rest pose and they all jumped at once at
        start. _freeze_static_legs() shifts the emote onto the REAL current
        pose; ramp_from below also adds a smooth transition (instead of an
        instant jump) for the legs that REALLY move in the emote."""
        if not self.standing:
            print(f"[CMD] Emote '{name}' ignored (robot not standing).")
            return
        # self.walking is checked next to is_neutral(): is_neutral()
        # (ControlModes) becomes true as soon as the deadman cuts the walk,
        # but self.walking (Hexapod, see control_step) stays true longer, up
        # to WALK_FINISH_STEP_MAX_S (2.5s), while the "finish stopping"
        # extension brings the legs to the ground near rest (see
        # config.py::STOP_STEP_THRESHOLD_MM). Without this guard an emote
        # started in that window captures (_current_wires()) a leg IN THE AIR
        # as if it were grounded: wrong starting pose, small jerk at the end.
        if self.walking or not self.modes.is_neutral():
            print(f"[CMD] Emote '{name}' ignored (body not neutral/"
                  f"still -- walk/pose/hula in progress).")
            return
        if not self._driver_busy.acquire(blocking=False):
            print("[CMD] Already moving, emote ignored.")
            return
        try:
            driver = self.stoppable_driver()
            if not self.modes.armed:      # read after: a stop in between is caught by the driver
                print(f"[CMD] Emote '{name}' ignored (emergency stop).")
                return
            if emote_data is not None:
                emote = emote_data
            else:
                path = os.path.join(EMOTES_DIR, name + ".json")
                with open(path, "r", encoding="utf-8") as f:
                    emote = json.load(f)
            # Start/end point = the angles REALLY commanded on the last tick,
            # not a hard coded rest_pose(): stopping the walk HOLDS the feet
            # where they are (see control_step, STOP block), so assuming the
            # rest pose would start from a fictitious ramp and jump.
            # _current_wires() also clamps the fallback rest pose like the
            # emote files are clamped (L2/R2/R3 exceed their tibia limit at
            # rest): an unclamped start differed from the clamped keyframes by
            # several degrees and L2/R3 made a parasitic back and forth.
            current = self._current_wires()
            emote = _freeze_static_legs(emote, current)
            print(f"[CMD] Emote : {name}")
            try:   # the screen reacts to it (frowning eyebrows, see emote_now.py), purely cosmetic
                from emote_core import total_duration_ms
                from emote_now import write_emote
                write_emote(name, total_duration_ms(emote) / 1000.0
                            + emote.get("ramp_in_s", 0.4) + emote.get("ramp_out_s", 0.4))
            except Exception as e:  # noqa: BLE001
                print(f"[CMD] emote_now : {e}")
            # ramp_in_s/ramp_out_s: optional in the JSON (default 0.4s), to
            # slow down the entry/exit of one emote (e.g. curious_touch)
            # without touching the others.
            play_on_driver(emote, driver, hz=50, legs=ALL_LEGS,
                           ramp_from=current, ramp_in_s=emote.get("ramp_in_s", 0.4),
                           ramp_to=current, ramp_s=emote.get("ramp_out_s", 0.4),
                           body_height=emote.get("body_height"))
            # The emote moved the legs directly in the driver and came back
            # exactly to `current` (ramp_to=current above): hold the feet ON
            # THIS real pose (see _reset_foot_state), not None, which would
            # jump to the true rest pose on the next tick.
            self._reset_foot_state(hold_wires=current)
            print(f"[CMD] Emote '{name}' done.")
        except MoveStopped:
            print(f"[CMD] Emote '{name}' interrupted by the emergency stop.")
        except FileNotFoundError:
            print(f"[CMD] ⚠️ emote not found: emotes/{name}.json")
        finally:
            self._driver_busy.release()

    def _curious_reach_target(self):
        """R1 'position 3' pose (leg stretched out, touching) of
        curious_touch.json: target of the held gesture (see
        set_curious_hold). Read from the emote rather than duplicated, so it
        stays in sync if the emote is edited."""
        path = os.path.join(EMOTES_DIR, "curious_touch.json")
        with open(path, "r", encoding="utf-8") as f:
            emote = json.load(f)
        return tuple(emote["keyframes"][1]["angles"][9:12])

    def set_curious_hold(self, pressed, direction=None, amount_deg=0.0, leg="R1", elevation_deg=0.0):
        """Held 'curious' gesture (Y button held, see gamepad_bridge.py): while
        pressed=True, R1 moves towards the 'touch' pose (position 3 of
        curious_touch.json) and stays there; as soon as pressed=False, R1
        goes back to rest. INTERRUPTIBLE at any point of the trajectory,
        unlike play_emote() which plays a fixed sequence to the end.

        direction/amount_deg (for Rocky, through server.py): points the leg
        'left'/'right' by turning the coxa (see curious_aim.py). Gamepad
        default: no aiming.

        leg: 'R1' (default) or 'L1', same pose mirrored
        (curious_aim.mirror_r1_to_l1), to point on the side of the thing seen.

        elevation_deg: femur raised by that much more, to point higher (see
        curious_aim.aim_target)."""
        self._curious_pressed = bool(pressed)
        t = self._curious_thread
        deadline = time.monotonic() + 1.0
        while (pressed and t and t is not threading.current_thread() and t.is_alive()
               and getattr(self, "_curious_exiting", False) and time.monotonic() < deadline):
            # Pressed again while the previous gesture is finishing (it saw
            # the release and is already ending): without waiting, the new
            # press was lost (thread still alive, then dead without seeing it).
            t.join(timeout=0.05)
        if pressed and not (self._curious_thread and self._curious_thread.is_alive()):
            # Same guard as play_emote (see its docstring): self.walking
            # stays true during the "finish stopping" extension.
            if not self.standing or self.walking or not self.modes.is_neutral():
                print("[CMD] Curious gesture ignored (not standing or not neutral).")
                self._curious_pressed = False
                return
            self._curious_aim = (direction, amount_deg, elevation_deg)
            self._curious_leg = leg if leg in ("R1", "L1") else "R1"
            self._curious_exiting = False
            self._curious_thread = threading.Thread(target=self._curious_loop, daemon=True)
            self._curious_thread.start()

    def _curious_loop(self):
        if not self._driver_busy.acquire(blocking=False):
            print("[CMD] Curious gesture ignored (already moving).")
            self._curious_pressed = False
            return
        try:
            driver = self.stoppable_driver()
            if not self.modes.armed:
                print("[CMD] Curious gesture ignored (emergency stop).")
                self._curious_pressed = False
                return
            from ik import solve_leg
            from fk import fk_leg
            leg = getattr(self, "_curious_leg", "R1")
            i = LEG_INDEX[leg]
            bh = BODY_HEIGHT_DEFAULT
            # Pose of the 5 OTHER legs BEFORE this gesture touches R1. They
            # never move here, but their real pose is needed to hold the feet
            # once the gesture ends (see _reset_foot_state below), otherwise
            # they would also jump to the true rest pose, even unchanged.
            pre_wires = self._current_wires()
            # "_r1" names are historical: this is the chosen leg (R1 or L1).
            rest_r1 = rest_pose()[leg]
            target_r1 = self._curious_reach_target()
            # Optional aiming (Rocky, see curious_aim.py). Without a
            # direction (gamepad), aim_target returns the target unchanged.
            from curious_aim import aim_target, mirror_r1_to_l1
            if leg == "L1":
                target_r1 = mirror_r1_to_l1(target_r1, bh)
            direction, amount, elevation = getattr(self, "_curious_aim", (None, 0.0, 0.0))
            target_r1 = aim_target(target_r1, leg, bh, direction, amount, elevation)
            current = rest_r1
            hz = 50
            dt = 1.0 / hz
            LIFT_CLEARANCE_MM = 40.0
            # FIXED lift height (computed once from the real rest/target, NOT
            # recomputed from the current position each tick): otherwise it is
            # circular, fy_lift = f(fy0_current) + fy0_current grows every
            # tick and never converges (the leg rose forever in testing).
            # Approach speed: fraction of the remaining path covered per
            # tick, so it slows down naturally near the target (asymptotic
            # ease), no overshoot possible. 0.10 = ~90% of the path in ~22
            # ticks (~0.44s at 50Hz), consistent with the 0.4-1.0s ramps of
            # the other emotes, not measured.
            STEP_FRAC = 0.10
            # 2 phase state machine with a LATCH (not a condition recomputed
            # every tick: a condition on the current height oscillated forever
            # between "rise" and "advance" once the target height dropped
            # below the lift threshold during the sweep). "lift": rises
            # straight to a FROZEN lift point (X/Z of the position where the
            # lift started, never recomputed during this phase); once reached,
            # latches on "sweep" (advance to the real target) until the NEXT
            # goal change.
            last_goal = None
            phase = "sweep"
            lift_waypoint = None
            print("[CMD] Curious gesture: reaching...")
            while True:
                pressed = self._curious_pressed
                goal = target_r1 if pressed else rest_r1
                if goal != last_goal:
                    # New goal (the button just changed state): plan a fresh
                    # lift from the REAL current position (not from the fixed
                    # rest/target: current can be anywhere if interrupted
                    # mid way).
                    fx, fy0, fz = fk_leg(i, *current, bh)["foot"]
                    _, fy1, _ = fk_leg(i, *goal, bh)["foot"]
                    fy_lift = max(fy0, fy1) + LIFT_CLEARANCE_MM
                    if pressed and (direction in ("left", "right") or elevation):
                        # Rocky's aimed gesture: only clear the ground, then
                        # go to the target in one motion. Rising straight to
                        # the target height first looked like "height, then
                        # side". Simulated: the foot stays >= 40 mm above
                        # rest during the sweep.
                        fy_lift = fy0 + LIFT_CLEARANCE_MM
                    r = solve_leg(i, (fx, fy_lift, fz), bh)
                    lift_waypoint = (r["coxa_deg"], r["femur_deg"], r["tibia_deg"])
                    phase = "lift"
                    last_goal = goal
                if all(abs(a - b) < 0.3 for a, b in zip(current, goal)):
                    current = goal
                    driver.set_leg_angles(leg, *current, smooth=False)
                    driver.commit()
                    if not pressed:
                        # Signal the end THEN read the button again: a press
                        # that arrived in between is seen here, or by
                        # set_curious_hold, which then waits for the end.
                        self._curious_exiting = True
                        if self._curious_pressed:
                            self._curious_exiting = False
                            continue
                        break
                    time.sleep(dt)
                    continue
                if phase == "lift" and all(abs(a - b) < 1.0 for a, b in zip(current, lift_waypoint)):
                    phase = "sweep"
                waypoint = lift_waypoint if phase == "lift" else goal
                current = tuple(c + (w - c) * STEP_FRAC for c, w in zip(current, waypoint))
                driver.set_leg_angles(leg, *current, smooth=False)
                driver.commit()
                time.sleep(dt)
            # Same reason as play_emote: R1 was moved directly in the driver,
            # and the break above guarantees current == rest_r1, so the feet
            # are held on this real pose (the 5 other legs keep their value
            # from before the gesture, never touched here).
            hold_wires = dict(pre_wires)
            hold_wires[leg] = current
            self._reset_foot_state(hold_wires=hold_wires)
            print("[CMD] Curious gesture: done (released).")
        except MoveStopped:
            self._curious_pressed = False
            print("[CMD] Curious gesture interrupted by the emergency stop.")
        finally:
            self._driver_busy.release()

    def toggle_recording(self):
        """Start/stop the trajectory recorder: captures the 18 wire angles
        really committed on each tick (see trajectory.py). Saved
        automatically under a timestamped name when stopped."""
        if self.recorder.active:
            self.recorder.stop()
            os.makedirs(TRAJECTORIES_DIR, exist_ok=True)
            name = "traj_" + time.strftime("%Y%m%d_%H%M%S")
            path = os.path.join(TRAJECTORIES_DIR, name + ".json")
            n = self.recorder.save(path, name=name)
            print(f"[CMD] Recording stopped: {n} samples -> {path}")
        else:
            self.recorder.start()
            print("[CMD] Recording started.")

    def set_crossing_hold(self, on):
        """Crossing mode, HELD on X (see
        pad_mapping.py, "crossing"). While held: reduced speed,
        raised body, feet lifted much higher, to cross rough ground. Changes
        NO persistent setting: everything is applied on the fly in
        control_step(), so releasing gives back exactly the previous
        behavior with nothing to restore."""
        on = bool(on)
        if on != self.crossing_hold:
            self.crossing_hold = on
            print(f"[CMD] Crossing (X held) -> {'ON' if on else 'off'}")

    def set_turbo_hold(self, on):
        """Turbo while the button is held (R3), see config.TURBO_GAITS."""
        on = bool(on)
        if on != self.turbo_hold:
            self.turbo_hold = on
            print(f"[CMD] Turbo (R3 held) -> {'ON' if on else 'off'}")

    def set_high_step_test(self, on):
        """"Rough ground" toggle (D-pad down). Unlike set_crossing_hold() this
        is a real toggle, not a hold: press = ON, press again = OFF. While on,
        replaces the per gait lift cap (gait_step_height_cap) by
        TEST_HIGH_STEP_HEIGHT_MM whatever the current gait. Touches NEITHER
        the speed NOR the body height, unlike crossing. Validated in dynamic
        simulation (same speed and slip at 60mm vs 35mm in tripod)."""
        on = bool(on)
        if on != self.high_step_test:
            self.high_step_test = on
            print(f"[CMD] High step for rough ground (test) -> {'ON' if on else 'off'}")

    def start_walking(self):
        # Classic UI compatibility: explicit walk (ignores the deadman). Also
        # re-arms (Start restarted the robot after an emergency_stop).
        self.modes.arm()
        self.modes.force_walk = True
        print(f"[CMD] Start walking (gait={self.gait}, speed={self.speed})")

    def stop_walking(self):
        self.modes.force_walk = False
        print("[CMD] Stop walking")

    def emergency_stop(self):
        self.modes.estop()          # disarms: NO frame is sent any more
        with self.lock:
            self.walking = False
            self.move_x = 0.0
            self.move_z = 0.0
            self.rotation = 0.0
        self._crossing_blend = 0.0   # otherwise the height/speed boost would
                                      # linger a little after re-arming
        self._turbo_blend = 0.0      # same
        self._switch_v = None        # same: no leftover speed ramp
        print("[CMD] !!! EMERGENCY STOP !!!")
        with self._stop_lock:
            self._stop_count += 1    # every move in progress ends at its next write
            self.driver.relax()

    def set_gait(self, gait):
        """Request a gait. control_step adopts it as soon as the 6 feet are on
        the ground (standing still: at once)."""
        if gait in GAIT_FREQUENCIES:
            with self.lock:
                self.gait = gait
            print(f"[CMD] Gait → {gait}")

    def set_alpha(self, value):
        """Diagnostic (anti-jitter test): relays to the ESP32 firmware with
        the serial command "A" (RAM only, see esp32_hexapod.ino). Silent
        no-op if the driver has no .raw() (e.g. legacy ServoDriver, PC
        only)."""
        value = max(0.1, min(1.0, value))
        if hasattr(self.driver, "raw"):
            self.driver.raw(f"A {value:.2f}")
            print(f"[CMD] ALPHA -> {value:.2f}")

    def set_interp_mode(self, duration_mode):
        """Diagnostic (anti-jitter test): switches between the ALPHA mode
        ("S") and the bounded duration interpolation ("D", see
        esp32_hexapod.ino/serial_driver.py), an A/B test without reflashing.
        In D mode the real dt of each tick is sent as the duration (see
        SerialHexapod.control_step in main_serial.py), not a fixed nominal
        value."""
        self.duration_mode = bool(duration_mode)
        print(f"[CMD] Interpolation mode -> {'bounded duration (D)' if self.duration_mode else 'ALPHA (S)'}")

    def set_speed(self, speed):
        with self.lock:
            if SAFETY_ENABLE:
                speed = min(speed, SAFETY_SPEED_LIMIT)
            self.speed = max(0.1, min(3.0, speed))

    def set_height(self, height):
        """Ignored: the body height only changes through the postures (dy), so
        that BODY_HEIGHT_DEFAULT stays the one reference."""
        print(f"[CMD] set_height({height}) ignored: use the postures (dy)")

    def set_step_length(self, value):
        with self.lock:
            self.step_length = max(5, min(200, value))

    def set_step_height(self, value):
        with self.lock:
            self.step_height = max(2, min(50, value))

    def set_move(self, x, z, rotation):
        with self.lock:
            self.move_x = max(-1, min(1, x))
            self.move_z = max(-1, min(1, z))
            self.rotation = max(-1, min(1, rotation))
        # Translated into the modes layer (sticky: event command from the
        # classic UI, no watchdog): x=+1 forward -> left stick up,
        # z=+1 right -> left stick right, rotation=+1 clockwise -> right stick right.
        self.modes.set_sticks(lx=z, ly=x, rx=rotation, ry=0.0, sticky=True)

    def control_step(self, dt):
        """One iteration of the control loop.

        Single path: the modes layer gives the walking speeds (body velocity
        gait + cadence/amplitude mixing law, validated in the physics
        simulation) and the 6DOF body pose (solve_body_pose; feet = gait
        output when walking, rest otherwise). When stopped and armed, frames
        keep being sent (live pose holding); disarmed (estop), no frame at all.

        Silent until the robot is marked as standing (self.standing), and
        only writes to the driver if _driver_busy is free: stand_up()/
        sit_down() hold it for their whole sequence so they never write at
        the same time as a normal tick (see their docstrings).
        """
        self._did_output = False
        if not self.standing:
            return
        with self.lock:
            gait_req = self.gait
            speed = self.speed
            body_h = self.body_height
            step_h = self.step_height
            crossing = self.crossing_hold
            turbo = self.turbo_hold

        # ---- GAIT CHANGE WITHOUT SLIDING. Blending the foot positions of two
        # gaits dragged planted feet (100 to 320 mm per change, in simulation)
        # and could lift 4 legs at once. So the requested gait is only ADOPTED
        # at an instant when the 6 feet are on the ground; until then no leg
        # lifts off and the ones in the air finish their step (at most one swing
        # to wait). The feet then stay where they are, the phase is realigned
        # (see "RESUMING" below) and only the SPEED moves smoothly from the old
        # cap to the new one, never the positions.
        if self._walk_gait is None or not self.walking:
            if self._walk_gait is not None and self._walk_gait != gait_req:
                print(f"[CMD] Gait → {gait_req} (standing still, immediate)")
            self._walk_gait = gait_req
        pending_gait = False
        if gait_req != self._walk_gait:
            anch = self._gait_anchors
            if len(anch) == 6 and all(st["stance"] for st in anch.values()):
                old = self._walk_gait
                self._switch_v = (gait_speed_cap(old) / max(1e-6, gait_speed_cap(gait_req)),
                                  gait_omega_cap(old) / max(1e-6, gait_omega_cap(gait_req)))
                self._walk_gait = gait_req
                self._resync_now = True
                print(f"[CMD] Gait {old} → {gait_req} : adopted, 6 feet on the ground")
            else:
                pending_gait = True
        gait = self._walk_gait

        # Held crossing mode: PROGRESSIVE BLEND, not a hard switch (see
        # set_crossing_hold). Switching at once made the feet jump by up to
        # 42.6mm. self._crossing_blend (0..1) follows the target with a ramp
        # (CROSSING_BLEND_TAU_S); speed/step_h_capped/dy (below) are
        # interpolated on it. The hard cap (POSE_DY_UP_MM on dy) is always
        # respected, even mid transition.
        target_blend = 1.0 if crossing else 0.0
        blend_alpha = (1.0 - exp(-dt / CROSSING_BLEND_TAU_S)
                      if CROSSING_BLEND_TAU_S > 0 and dt > 0 else 1.0)
        self._crossing_blend += blend_alpha * (target_blend - self._crossing_blend)
        cb = self._crossing_blend
        speed = speed + cb * (speed * CROSSING_SPEED_SCALE - speed)
        # Same treatment for the "rough ground" high step (D-pad down) when
        # it applies to metachronal: reuses the crossing constants AS IS
        # (CROSSING_SPEED_SCALE here, crossing_freq_cap(gait,1.0) below),
        # already sized for a much higher lift (85mm) than this one (60mm),
        # so a safety margin by construction. Validated in simulation: total
        # slip 722->445mm, "after landing" 32%->16%. Without this slowdown the
        # feet hit the ground violently in metachronal at 60mm. Not needed on
        # tripod/tetrapod (fine as is on the robot): only metachronal (short
        # swing window, see GAIT_STEP_HEIGHT_MM) needs it. Instant, no ramp
        # (unlike crossing): the toggle itself is instant and works fine.
        high_step_metachronal = self.high_step_test and gait == "metachronal"
        if high_step_metachronal:
            speed *= CROSSING_SPEED_SCALE
        # Turbo: ramp like the crossing mode, off during it. The lift is the
        # highest of the current one and the turbo one.
        turbo_target = 1.0 if (turbo and not crossing and not high_step_metachronal) else 0.0
        turbo_alpha = (1.0 - exp(-dt / TURBO_BLEND_TAU_S)
                       if TURBO_BLEND_TAU_S > 0 and dt > 0 else 1.0)
        self._turbo_blend += turbo_alpha * (turbo_target - self._turbo_blend)
        if self._turbo_blend < 1e-3 and not turbo_target:
            self._turbo_blend = 0.0
        tp = turbo_params(gait, self._turbo_blend)
        step_max_now = tp[2] if tp else gait_step_max_cap(gait)
        # The crossing body raise does NOT go through body_h: the foot target
        # AND the "neutral" reference used for the offset (see
        # ik.py::_neutral_offsets) are BOTH computed with
        # get_rest_foot_position(i, body_h), with the SAME body_h. Their
        # difference (which sets the angle really commanded) is therefore
        # always ZERO whatever body_h is, at rest or walking. Only `dy` (the
        # pose parameter, see solve_body_pose) really moves the foot target
        # relative to that neutral reference, exactly like the left stick in
        # posture2 (POSE_DY_UP_MM), so the same is reused here (see below, on
        # `pose["dy"]`).

        if not self._driver_busy.acquire(blocking=False):
            return   # stand_up()/sit_down() running: this tick writes nothing
        try:
            self._tick_driver = self.stoppable_driver()
            cmds = self.modes.update(dt, gait, speed_scale=speed)
            if not cmds["armed"]:
                return   # estop: total silence until re-armed (arm)
            if tp:   # turbo
                cmds["vx"] *= tp[0]
                cmds["vz"] *= tp[0]
                cmds["freq"] *= tp[1]
            # Gait change: start from the speed of the old gait, join the new one
            if self._switch_v is not None:
                a_sw = (1.0 - exp(-dt / GAIT_SWITCH_BLEND_S)
                        if GAIT_SWITCH_BLEND_S > 0 and dt > 0 else 1.0)
                kv, ko = (1.0 + (r - 1.0) * (1.0 - a_sw) for r in self._switch_v)
                self._switch_v = None if abs(kv - 1) < 1e-3 and abs(ko - 1) < 1e-3 else (kv, ko)
                cmds["vx"] *= kv
                cmds["vz"] *= kv
                cmds["omega"] *= ko

            # Crossing: dedicated frequency cap, guarantees enough real swing
            # time for CROSSING_STEP_HEIGHT_MM on ANY gait (tripod has no floor
            # of its own, see control_modes.py::crossing_freq_cap). Never
            # lowers the gait's normal cap (cb<=0 -> inf, no-op).
            freq_cap = crossing_freq_cap(gait, cb)
            if high_step_metachronal:
                freq_cap = min(freq_cap, crossing_freq_cap(gait, 1.0))
            if freq_cap < cmds["freq"]:
                cmds["freq"] = freq_cap

            # Per gait lift cap (see gait_step_height_cap, same idea as
            # gait_speed_cap for vx/vz), computed here because the phase
            # matching below needs it too. On short swing gaits the swing
            # window is too short to reach the full step_h and the foot lands
            # far from its target (forced slip, measured in simulation).
            step_h_capped = min(step_h, gait_step_height_cap(gait))
            # "Rough ground" high step (D-pad down, see set_high_step_test()):
            # like crossing it IGNORES the per gait lift cap, but WITHOUT
            # touching speed/body height. max() rather than a plain
            # assignment: if crossing (higher, just below) is also active, it
            # still wins. On metachronal the 60mm alone made the feet hit
            # hard; the dedicated slowdown above (high_step_metachronal)
            # makes it usable there too.
            if self.high_step_test and gait in ("tripod", "tetrapod", "metachronal"):
                step_h_capped = max(step_h_capped, TEST_HIGH_STEP_HEIGHT_MM)
            # Held crossing: deliberately IGNORES the per gait lift cap above,
            # that is the whole point of the mode (a less smooth gait is
            # accepted while passing the obstacle). See
            # config.py::CROSSING_STEP_HEIGHT_MM. Blended in progressively
            # (cb, see above), not switched.
            if cb > 0:
                step_h_capped = step_h_capped + cb * (CROSSING_STEP_HEIGHT_MM - step_h_capped)
            if tp and tp[3] > step_h_capped:
                step_h_capped += self._turbo_blend * (tp[3] - step_h_capped)

            # ---- STICK RELEASE. Detected on the RAW stick, not on the
            # filtered speed, which takes ~0.5s to drop: too late, the deadman
            # cuts at 0.5s.
            s_raw = self.modes.get_sticks()
            sticks_idle = not (_dz(s_raw["lx"]) or _dz(s_raw["ly"])
                               or _dz(s_raw["rx"]))

            # NO SCRAPING. A grounded foot is NEVER dragged back to rest
            # (tried with a stance memory release, then a position ramp:
            # rejected on the robot, it audibly scrapes and strains the
            # servos). Moving a GROUNDED foot always rubs it, however gentle
            # the ramp, so a foot only moves LIFTED. Hence the rule (see
            # config.py::STOP_STEP_THRESHOLD_MM): below the threshold nothing
            # moves, above it the leg takes ONE real step.
            # `hold_legs` = the legs kept on the ground. Recomputed every
            # tick: a leg that just landed near rest joins it at once and will
            # not go for a useless extra step.
            hold_legs = None
            if sticks_idle and self._last_target_feet is not None:
                rest_ref = [get_rest_foot_position(i, body_h, REST_REACH)
                            for i in range(6)]
                hold_legs = {
                    i for i, (f, r) in enumerate(zip(self._last_target_feet, rest_ref))
                    if f[1] <= FOOT_GROUNDED_EPS_MM
                    and hypot(f[0] - r[0], f[2] - r[2]) <= STOP_STEP_THRESHOLD_MM}
            if pending_gait:   # waiting for 6 feet on the ground: nobody lifts off
                hold_legs = (hold_legs or set()) | {
                    i for i, st in self._gait_anchors.items() if st["stance"]}

            # The CADENCE is FROZEN at its value at release: only the stride
            # shrinks (step_length = v·(1-swing_ratio)/freq, and v decays).
            # The robot takes shorter and shorter steps at the same rhythm,
            # like someone slowing down to a stop. Without this freeze the
            # cadence also collapses towards FREQ_LOW_FRACTION x cap: a swing
            # in progress stretches up to 2.8s in tripod, the leg is still in
            # the air when everything stops, and it is slammed down (measured:
            # 26mm high, 77mm jump). A freeze, not a floor: the held cadence is
            # exactly the last commanded tick's, so no jump, even when
            # releasing from an already slow walk.
            if sticks_idle:
                if self._stop_freq is None:
                    self._stop_freq = cmds["freq"]
                cmds["freq"] = self._stop_freq
            else:
                self._stop_freq = None

            # ---- FINISH STOPPING. The deadman cuts the walk 0.5s after the
            # release, at an arbitrary instant of the cycle: a leg can be IN
            # THE AIR (slammed down in one tick, up to 45mm measured) and
            # others still too far from rest to stay there. So the walk is
            # extended until each of them is grounded AND held (`hold_legs`),
            # i.e. at most one step per leg concerned. Legs already held do
            # not move meanwhile: no stepping on the spot.
            real_walk = cmds["walk"]   # BEFORE the extension
            walk_now = real_walk
            if not walk_now and hold_legs is not None:
                # At least one cycle plus one swing at the frozen cadence: a leg
                # may have to wait for the start of its next swing (see gait.py).
                # With a fixed 2.5 s, a slow ripple stopped with a leg in the air.
                sr_now = GAIT_SWING_RATIOS.get(gait, 0.5)
                finish_max = max(WALK_FINISH_STEP_MAX_S,
                                 (1.0 + sr_now) / max(cmds["freq"], 1e-3) + 0.3)
                if len(hold_legs) < 6 and self._finish_step_s < finish_max:
                    walk_now = True
                    self._finish_step_s += dt
            if cmds["walk"]:
                self._finish_step_s = 0.0
            cmds["walk"] = walk_now
            if cmds["walk"]:
                # Phase advanced at the REAL cadence chosen by the mixing law;
                # must match the freq passed to the gait (step_length = v/freq).
                self.gait_time = (self.gait_time + dt * cmds["freq"]) % 1.0
            self._last_gait = gait

            if cmds["walk"]:
                # The stop hold is lifted as soon as walking resumes, otherwise
                # it stays armed and the next stop would start from a stale
                # snapshot. The stance memory stays valid: the feet did not
                # move while stopped.
                self._hold_feet = None
                # RESUMING WITH THE FEET ON THE GROUND (start, restart, gait just
                # adopted). First, remember where the planted feet really are.
                if not self._gait_anchors and self._last_target_feet is not None:
                    for i, f in enumerate(self._last_target_feet):
                        if f[1] <= FOOT_GROUNDED_EPS_MM:
                            self._gait_anchors[i] = {"stance": True, "pos": (f[0], f[2]),
                                                     "lift": None, "phase": None}
                if (len(self._gait_anchors) == 6
                        and all(st["stance"] for st in self._gait_anchors.values())):
                    # Then start at a phase where no leg is in mid swing (they
                    # would all have to wait) and, among those, the one that lets
                    # the planted feet drift the least before their next lift-off.
                    sr = GAIT_SWING_RATIOS.get(gait, 0.5)
                    du = dt * cmds["freq"] / sr
                    def _mid_swing(tt):
                        us = [get_leg_phase(gait, i, tt) / sr for i in range(6)
                              if get_leg_phase(gait, i, tt) < sr]
                        return max([u for u in us if u > 2.0 * du] or [0.0])
                    rest_ref = [get_rest_foot_position(i, body_h, REST_REACH) for i in range(6)]
                    f_now = max(cmds["freq"], 1e-3)
                    vx_, vz_, om_ = cmds["vx"], cmds["vz"], cmds["omega"]
                    def _worst_at_lift(tt):
                        worst = 0.0
                        for i in range(6):
                            ph = get_leg_phase(gait, i, tt)
                            wait = 0.0 if ph < sr else (1.0 - ph) / f_now
                            x, z = self._gait_anchors[i]["pos"]
                            n = max(1, int(wait / 0.05))
                            h = wait / n
                            for _ in range(n):
                                x, z = x - (om_ * z + vx_) * h, z + (om_ * x - vz_) * h
                            worst = max(worst, hypot(x - rest_ref[i][0], z - rest_ref[i][2]))
                        return worst
                    if _mid_swing(self.gait_time) > 0.0 or self._resync_now:
                        self._resync_now = False
                        cands = [((self.gait_time + k / 200.0) % 1.0) for k in range(200)]
                        m_min = min(round(_mid_swing(tt), 3) for tt in cands)
                        cands = [tt for tt in cands if round(_mid_swing(tt), 3) == m_min]
                        best = min(cands, key=lambda tt: (round(_worst_at_lift(tt), 0),
                                                          (tt - self.gait_time) % 1.0))
                        self.gait_time = best
                        for st in self._gait_anchors.values():
                            st["phase"] = None
                # Per gait step AMPLITUDE cap (see config.py::GAIT_STEP_MAX_MM):
                # long steps mean a large coxa sweep under load on L2/R2 (which
                # push ~90% with the coxa alone) and slip. gait_speed_cap()
                # derives from the same cap, so speed and amplitude stay
                # consistent. rot_max_deg: ANGULAR amplitude budget, SEPARATE
                # from step_max (step amplitude), see gait.py and
                # config.py::GAIT_ROT_MAX_DEG.
                target_feet = compute_all_foot_positions_velocity(
                    gait, self.gait_time, cmds["vx"], cmds["vz"], cmds["omega"],
                    step_h_capped, body_height=body_h,
                    freq=cmds["freq"], step_max=step_max_now,
                    rot_max_deg=gait_rot_max_cap(gait),
                    radial_amplitude=gait_radial_amplitude(gait),
                    anchors=self._gait_anchors, dt=dt, hold_legs=hold_legs)
            else:
                # Empirical compensation, standing still: in posture2 the feet
                # spread apart as the body rises (dy). No cause found (IK
                # clamp, firmware clamp, real PWM range checked): reduces the
                # reach (horizontal foot distance) in proportion to dy, see
                # config.py::POSE_DY_UP_REACH_COMPENSATION_MM. Only applied
                # when stopped (never reported as a problem while walking).
                dy_now = cmds["pose"]["dy"]
                reach_now = REST_REACH
                if dy_now > 0 and POSE_DY_UP_MM > 0:
                    reach_now = REST_REACH - POSE_DY_UP_REACH_COMPENSATION_MM * min(dy_now, POSE_DY_UP_MM) / POSE_DY_UP_MM
                # ---- STOPPED: the feet STAY where they are.
                # Each one is less than STOP_STEP_THRESHOLD_MM from rest (the
                # extension above guaranteed it), which is the normal walking
                # support polygon. Bringing them exactly to rest would mean
                # dragging them: the scraping that was just removed.
                if self.walking and self._last_target_feet is not None:
                    self._hold_feet = list(self._last_target_feet)
                if self._hold_feet is not None:
                    # Spread compensation applied to the held feet: `reach`
                    # moves the foot along its mount axis (see
                    # ik.get_rest_foot_position), so a plain radial offset has
                    # the same effect, whether the foot is at rest or not.
                    d_reach = REST_REACH - reach_now
                    if abs(d_reach) > 1e-9:
                        target_feet = []
                        for i, f in enumerate(self._hold_feet):
                            a = radians(LEG_MOUNTS[i][2])
                            target_feet.append((f[0] - cos(a) * d_reach, f[1],
                                                f[2] - sin(a) * d_reach))
                    else:
                        target_feet = list(self._hold_feet)
                else:
                    target_feet = [get_rest_foot_position(i, body_h, reach_now)
                                   for i in range(6)]
                    self._gait_anchors.clear()
            self.walking = bool(cmds["walk"])
            # Positions of this tick for the next one. BODY frame, comparable even if body_height changed in
            # between (crossing, posture2...).
            self._last_target_feet = target_feet

            # Body pose on top (zero pose = exact identity = plain solve_leg)
            pose = cmds["pose"]
            # Crossing: body raise through dy (ADDITIVE overlay, see the
            # comment above on why body_h alone does nothing), same mechanism
            # as the left stick in posture2. Capped at POSE_DY_UP_MM (checked
            # without clamp on the 6 legs) in case a non zero dy is already
            # active (frozen posture2).
            if cb > 0:
                pose["dy"] = min(pose["dy"] + cb * CROSSING_BODY_HEIGHT_BOOST_MM, POSE_DY_UP_MM)
            # EXACT pose (permanent chassis trim included) under which
            # solve_body_pose will interpret target_feet, captured for
            # _reset_foot_state/unsolve_body_pose (see their docstrings):
            # rebuilding an equivalent foot position from wire angles written
            # outside the cycle (emote, gesture) requires knowing EXACTLY the
            # pose that will be applied again on the next tick.
            self._last_pose_out = dict(pose)
            results = solve_body_pose(
                pose["dx"], pose["dy"], pose["dz"],
                pose["roll"], pose["pitch"], pose["yaw"],
                body_height=body_h, feet_world=target_feet)

            angles = {}
            wires = []   # 18 wire angles, LEG_MOUNTS order (L1,L2,L3,R1,R2,R3), see trajectory.py
            for i, result in enumerate(results):
                label = LEG_MOUNTS[i][4]
                self._tick_driver.set_leg_angles(
                    label,
                    result["coxa_deg"],
                    result["femur_deg"],
                    result["tibia_deg"],
                    smooth=False  # real time smoothing is done by the ESP32 (ALPHA)
                )
                wires += [result["coxa_deg"], result["femur_deg"], result["tibia_deg"]]
                angles[label] = {
                    "coxa":    round(result["coxa_deg"], 1),
                    "femur":   round(result["femur_deg"], 1),
                    "tibia":   round(result["tibia_deg"], 1),
                    "valid":   result["valid"],
                    "clamped": result["clamped"],
                }
            self._did_output = True
            self.recorder.maybe_record(wires)   # no-op when not recording

            # HAL9000 eye (see robot_activity.py): throttled (~every 5 ticks)
            # so the SD card is not worn at CONTROL_LOOP_HZ. lr = current raw
            # sticks (left/right combined), omega = pure rotation command.
            self._activity_tick += 1
            if self._activity_tick >= 5:
                self._activity_tick = 0
                s = self.modes.get_sticks()
                # Deadzone BEFORE use (get_sticks() returns raw values):
                # without it, a stick drift at rest (never exactly 0) makes the
                # eye integrate turret_gaze continuously (see behaviors.py::
                # _st_walk) until a sudden reset at the stop, with no rotation
                # wanted (the eye suddenly snapped back).
                lx, rx = _dz(s["lx"]), _dz(s["rx"])
                ry = _dz(s["ry"])   # right stick vertical: unused by the walk
                                    # itself, reused for the eye's up/down gaze
                lr = max(-1.0, min(1.0, lx + rx))
                write_activity(cmds["walk"], lr, omega=rx, ry=ry)
        except MoveStopped:
            self._did_output = False
            return
        finally:
            self._driver_busy.release()

        # --- DEBUG: L1 state ~2x per second, only while walking ---
        if CONTROL_STEP_DBG and cmds["walk"]:
            self._dbg_tick = getattr(self, "_dbg_tick", 0) + 1
            if self._dbg_tick % max(1, CONTROL_LOOP_HZ // 2) == 0:
                fx, fy, fz = target_feet[0]
                a1 = angles["L1"]
                flags = []
                if not a1["valid"]:  flags.append("OUT-OF-REACH")
                if a1["clamped"]:    flags.append("CLAMP")
                print(f"[DBG] t={self.gait_time:.2f} f={cmds['freq']:.2f}Hz "
                      f"v=({cmds['vx']:5.1f},{cmds['vz']:5.1f})mm/s om={cmds['omega']:+.2f} "
                      f"L1 coxa={a1['coxa']:6.1f} femur={a1['femur']:6.1f} "
                      f"tibia={a1['tibia']:6.1f} {' '.join(flags)}")

        self.last_angles = angles
        self.last_feet = target_feet

    def get_status(self):
        with self.lock:
            return {
                "walking":     self.walking,
                "gait":        self.gait,
                "speed":       self.speed,
                "body_height": self.body_height,
                "step_length": self.step_length,
                "step_height": self.step_height,
                "move_x":      self.move_x,
                "move_z":      self.move_z,
                "rotation":    self.rotation,
                # DIAGNOSTIC fields (read only, additive). The fields above are
                # the old classic UI attributes (set_move), not the real
                # gamepad driving state: they keep their defaults even while
                # the robot walks, which made /status useless for diagnosis.
                # These reflect the REAL state: armed, standing, raw sticks
                # received, and whether the tick actually sent angles.
                "armed":       self.modes.armed,
                "standing":    self.standing,
                "mode":        self.modes.mode,
                "sticks":      {k: round(v, 3)
                                for k, v in self.modes.get_sticks().items()},
                "did_output":  self._did_output,
                "gait_phase":  round(self.gait_time, 3),
            }

    def get_telemetry(self):
        """Data sent to the client in real time."""
        t = {
            "type":     "telemetry",
            "walking":  self.walking,
            "gait":     self.gait,
            "speed":    self.speed,
            "body_height": self.body_height,
            "step_height": self.step_height,
            "angles":   self.last_angles,
            "feet":     self.last_feet,
            "gait_phase": round(self.gait_time, 3),
            "standing":   self.standing,
            "display_on": read_display_on(),   # see display_state.py: GC9A01 screen (separate process)
            "recording":  self.recorder.active,
            "pose_builder": self.pose_builder.get_state(),
        }
        t.update(self.modes.get_state())   # mode, armed, legend, pose
        return t


CONTROL_STEP_DBG = False   # see the [DBG] print in control_step: verbose, enable when needed
CONTROL_LOOP_DIAG = False  # loop timing measured clean (20.1ms +-0.03ms, no spike >30ms
                           # on a real session): off so it does not spam the console
CONTROL_LOOP_DIAG_PERIOD_S = 5.0


def control_loop(robot):
    """Control loop, in a separate thread.

    Timing instrumentation: an earlier measurement (when this loop drove the
    PCA9685 directly over I2C, heavy work per tick) showed GIL contention
    (sigma ~4.3ms, 41ms spikes). Today the loop only sends a light serial
    frame. Aggregated log every CONTROL_LOOP_DIAG_PERIOD_S (not per tick, so
    the print cost does not skew the measurement): mean/std/max dt and % of
    spikes >30ms. CONTROL_LOOP_DIAG=False disables it without removing the
    code."""
    dt = 1.0 / CONTROL_LOOP_HZ
    # time.monotonic(), not time.time(): the Pi has no RTC and resyncs over
    # NTP at boot and periodically; a wall clock jump could restart every
    # smoothing as an "instant jump" (negative or huge elapsed) or make the
    # gait phase jump mid step. monotonic() never goes back or jumps. Also,
    # elapsed is bounded to [0, 0.5]s in case a long blocked thread (serial
    # I/O, etc.) gives control_step an absurd dt.
    last_t = time.monotonic()
    diag_samples = []
    diag_t0 = last_t
    while True:
        now = time.monotonic()
        elapsed = min(max(now - last_t, 0.0), 0.5)
        last_t = now
        if CONTROL_LOOP_DIAG:
            diag_samples.append(elapsed)
        try:
            robot.control_step(elapsed)
        except Exception as e:
            print(f"[CONTROL] Error: {e}")
        if CONTROL_LOOP_DIAG and now - diag_t0 >= CONTROL_LOOP_DIAG_PERIOD_S and diag_samples:
            n = len(diag_samples)
            mean = sum(diag_samples) / n
            var = sum((s - mean) ** 2 for s in diag_samples) / n
            std = var ** 0.5
            mx = max(diag_samples)
            spikes = sum(1 for s in diag_samples if s > 0.030)
            print(f"[DIAG] tick dt over {n} ticks: mean={mean*1000:.2f}ms "
                  f"std={std*1000:.2f}ms max={mx*1000:.1f}ms "
                  f"spikes>30ms={spikes} ({100*spikes/n:.1f}%)")
            diag_samples = []
            diag_t0 = now
        time.sleep(max(0, dt - (time.monotonic() - now)))


def main():
    print("=" * 50)
    print("  🦾 HEXAPOD CONTROL SYSTEM v0.1")
    print("=" * 50)

    # Setup
    robot = Hexapod(mock_servos=False)

    # Control loop in a thread
    ctrl_thread = threading.Thread(target=control_loop, args=(robot,), daemon=True)
    ctrl_thread.start()
    print(f"[OK] Control loop started ({CONTROL_LOOP_HZ}Hz)")

    # Ctrl+C handler: clean shutdown
    def signal_handler(sig, frame):
        print("\n[STOP] Ctrl+C detected, clean shutdown...")
        robot.emergency_stop()
        time.sleep(0.5)
        robot.go_to_rest()
        time.sleep(0.5)
        robot.driver.relax()
        sys.exit(0)
    signal.signal(signal.SIGINT, signal_handler)

    # Web server (blocking)
    server = HexapodServer(robot)
    server.run()


if __name__ == "__main__":
    main()
