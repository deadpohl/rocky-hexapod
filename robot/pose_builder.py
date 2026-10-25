# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
pose_builder.py -- Live control tool for the real robot, joint by joint AND
body posture, to build a sequence by hand (climbing or other) that no joint
margin computation can validate alone (real static/dynamic stability).

Kept in a SEPARATE file to touch main.py/server.py/control_modes.py as little
as possible. Reuses mechanisms already proven on the robot:
  - main.py::Hexapod.play_emote(): how to coexist with control_step
    (_driver_busy lock, direct driver writes, _reset_foot_state on exit).
  - main.py::Hexapod.enter_videogame_pose()/exit_videogame_pose(): precedent
    for touching ControlModes._pose_target/.mode from outside
    control_modes.py.
  - ik.py::solve_body_pose()/unsolve_body_pose(): the "fixed feet" mechanism
    used everywhere else (gait, emotes, postures).
  - emote_core.clamp_to_limits() / config.joint_limits(): the existing
    safety clamp, same limits as the rest of the robot.

CENTRAL INVARIANT: self.feet_world (6 world positions) must ALWAYS match the
real position of the feet.
  - nudge_pose(): moves the body via solve_body_pose(feet_world=...),
    feet_world DOES NOT CHANGE (fixed feet by construction).
  - nudge_joint(): moves a raw wire angle of ONE leg (bypasses IK). AFTERWARDS
    feet_world is fully recomputed via unsolve_body_pose(), so that a
    following nudge_pose() starts from the REAL position of that leg, not a
    stale value. This keeps both kinds of nudge consistent.
  - nudge_foot(): moves the FOOT of ONE leg via IK (frame x=forward, y=up,
    z=left, same convention as solve_body_pose). Here feet_world[i] IS the
    chosen target, no inverse FK needed as for nudge_joint. The other 5 legs
    keep their feet_world (fixed feet), like nudge_pose.

Deliberate simplification: the transient overlays of control_modes.py ("look"
tilt _look_tilt/_look_yaw, hula) are NOT replicated here, only the permanent
chassis trim (BODY_ROLL_TRIM_DEG/PITCH_TRIM_DEG). No effect as long as those
overlays are near zero on entry (the normal case when building a climbing
sequence); to revisit if the pose builder ever needs to start during an
active idle animation.
"""

import os
import re
import json

from config import LEG_MOUNTS, BODY_HEIGHT_DEFAULT, joint_limits, BODY_ROLL_TRIM_DEG, BODY_PITCH_TRIM_DEG
from ik import solve_body_pose, unsolve_body_pose
from emote_core import clamp_to_limits

ALL_LEGS = [m[4] for m in LEG_MOUNTS]
JOINTS = ("coxa", "femur", "tibia")
POSE_AXES = ("dx", "dy", "dz", "roll", "pitch", "yaw")
_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
EMOTES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "emotes")

_ZERO_POSE = {k: 0.0 for k in POSE_AXES}

# A commit() WITHOUT duration (firmware "S" command, instant jump) made violent
# transitions on the real robot. The firmware "D" mode (also used continuously
# by main.py::SerialHexapod.control_step for walking) interpolates linearly
# over the given duration instead. Short fixed value: a nudge is a small step
# (1-10 deg/mm), long enough to smooth, short enough to stay responsive to
# repeated clicks.
NUDGE_DURATION_MS = 180.0


class PoseBuilder:
    """Driven by server.py, acts on the Hexapod instance given at construction.
    One client at a time (no dedicated internal lock: _driver_busy, held for
    the whole active session, is enough)."""

    def __init__(self, hexapod):
        self.hx = hexapod
        self.active = False
        self.body_height = BODY_HEIGHT_DEFAULT
        self.pose = dict(_ZERO_POSE)   # WITHOUT chassis trim, ControlModes.pose convention
        self.feet_world = None
        self._wires = None            # {label: (coxa,femur,tibia)} actually commanded
        self._pre_mode = None
        self.keyframes = []

    # ------------------------------------------------------------------ #
    # Enter / exit, same pattern as play_emote() + enter_videogame_pose()
    # ------------------------------------------------------------------ #
    def enter(self):
        """Starts a session from the robot's ACTUAL current pose (whatever it
        is: no need to be at rest/neutral, that is the point: resuming a
        climb in progress). Returns True if the session started."""
        if self.active:
            return True
        if not self.hx.standing or self.hx.walking:
            return False
        if not self.hx._driver_busy.acquire(blocking=False):
            return False
        self.active = True
        self.body_height = self.hx.body_height
        current = self.hx._current_wires()             # {label: (c,f,t)}
        full = self.hx._last_pose_out or dict(_ZERO_POSE)
        # Remove the permanent chassis trim to get back to the "raw pose"
        # convention of ControlModes.pose (see _full_pose below).
        self.pose = dict(full)
        self.pose["roll"] -= BODY_ROLL_TRIM_DEG
        self.pose["pitch"] -= BODY_PITCH_TRIM_DEG
        wires_list = [current[lab] for lab in ALL_LEGS]
        self.feet_world = unsolve_body_pose(
            wires_list, full["dx"], full["dy"], full["dz"],
            full["roll"], full["pitch"], full["yaw"], body_height=self.body_height)
        self._wires = dict(current)
        # Force the "marche" (walk) mode (same pattern as
        # enter_videogame_pose): no direct effect while control_step is not
        # running, but it stops a stick left in "posture"/"posture2" mode from
        # overwriting _pose_target as soon as the session ends.
        self._pre_mode = self.hx.modes.mode
        self.hx.modes.mode = "marche"
        # Sync the telemetry right away (without writing to the driver,
        # nothing changed yet): otherwise last_angles stays empty/stale until
        # the first nudge (found by a unit test).
        self.hx.last_angles = {
            lab: {"coxa": round(c, 2), "femur": round(f, 2), "tibia": round(t, 2), "clamped": False}
            for lab, (c, f, t) in self._wires.items()
        }
        self.hx.last_feet = self.feet_world
        return True

    def exit(self):
        """Hands control back to control_step WITHOUT a jump: reconciles the
        ControlModes state with what this session actually left on the robot
        BEFORE calling _reset_foot_state (otherwise the next tick restarts
        from the old pose: the 16.7 mm jump bug documented in
        ik.py::unsolve_body_pose)."""
        if not self.active:
            return
        self.hx.modes.pose = dict(self.pose)
        self.hx.modes._pose_target = dict(self.pose)
        self.hx.modes._pose_rate = dict(_ZERO_POSE)
        self.hx._last_pose_out = self._full_pose()
        self.hx._reset_foot_state(hold_wires=self._wires)
        if self._pre_mode is not None:
            self.hx.modes.mode = self._pre_mode
            self._pre_mode = None
        self.active = False
        self.hx._driver_busy.release()

    def _full_pose(self):
        """Pose with the permanent chassis trim: what solve_body_pose takes and
        what goes into hx._last_pose_out (same convention as
        control_step::pose_out, see control_modes.py::update())."""
        p = dict(self.pose)
        p["roll"] += BODY_ROLL_TRIM_DEG
        p["pitch"] += BODY_PITCH_TRIM_DEG
        return p

    # ------------------------------------------------------------------ #
    # Nudges
    # ------------------------------------------------------------------ #
    def nudge_pose(self, axis, delta):
        """Moves the body one step on ONE axis, feet fixed at feet_world
        (their CURRENT position, whatever it is)."""
        if not self.active or axis not in POSE_AXES or not self.hx.modes.armed:
            return None
        new_pose = dict(self.pose)
        new_pose[axis] += float(delta)
        p = dict(new_pose)
        p["roll"] += BODY_ROLL_TRIM_DEG
        p["pitch"] += BODY_PITCH_TRIM_DEG
        results = solve_body_pose(
            dx=p["dx"], dy=p["dy"], dz=p["dz"],
            roll_deg=p["roll"], pitch_deg=p["pitch"], yaw_deg=p["yaw"],
            body_height=self.body_height, feet_world=self.feet_world)
        self.pose = new_pose
        self._commit_results(results)
        return self._summary(results)

    def nudge_joint(self, leg, joint, delta):
        """Moves ONE joint by raw wire angle (bypasses IK), clamped to the real
        physical limits. Resyncs feet_world afterwards."""
        if not self.active or leg not in ALL_LEGS or joint not in JOINTS or not self.hx.modes.armed:
            return None
        c, f, t = self._wires[leg]
        vals = {"coxa": c, "femur": f, "tibia": t}
        lo, hi = joint_limits(leg, joint)
        raw = vals[joint] + float(delta)
        vals[joint] = max(lo, min(hi, raw))
        self._wires[leg] = (vals["coxa"], vals["femur"], vals["tibia"])
        clamped_idx = self._push_wires()
        p = self._full_pose()
        wires_list = [self._wires[lab] for lab in ALL_LEGS]
        self.feet_world = unsolve_body_pose(
            wires_list, p["dx"], p["dy"], p["dz"],
            p["roll"], p["pitch"], p["yaw"], body_height=self.body_height)
        return {"leg": leg, "joint": joint, "value": round(vals[joint], 2),
                "clamped": raw != vals[joint] or bool(clamped_idx)}

    def nudge_foot(self, leg, axis, delta):
        """Moves the foot of ONE leg via IK, one step on one axis (x=forward,
        y=up, z=left, same convention as solve_body_pose). The other legs
        stay fixed at their current feet_world."""
        if not self.active or leg not in ALL_LEGS or axis not in ("x", "y", "z") or not self.hx.modes.armed:
            return None
        i = ALL_LEGS.index(leg)
        fx, fy, fz = self.feet_world[i]
        if axis == "x":
            fx += float(delta)
        elif axis == "y":
            fy += float(delta)
        else:
            fz += float(delta)
        self.feet_world[i] = (fx, fy, fz)
        p = self._full_pose()
        results = solve_body_pose(
            dx=p["dx"], dy=p["dy"], dz=p["dz"],
            roll_deg=p["roll"], pitch_deg=p["pitch"], yaw_deg=p["yaw"],
            body_height=self.body_height, feet_world=self.feet_world)
        self._commit_results(results)
        r = results[i]
        return {"leg": leg, "foot": [round(v, 2) for v in self.feet_world[i]],
                "valid": r["valid"], "clamped": r["clamped"]}

    def _commit_results(self, results):
        for i, r in enumerate(results):
            self._wires[ALL_LEGS[i]] = (r["coxa_deg"], r["femur_deg"], r["tibia_deg"])
        self._push_wires()

    def _push_wires(self):
        """Safety clamp (defense in depth, same net as emote_player.py), then
        the real driver write + telemetry update (control_step does not run
        during the session, without this last_angles/last_feet would stay
        frozen)."""
        flat = [v for lab in ALL_LEGS for v in self._wires[lab]]
        safe, clamped_idx = clamp_to_limits(flat)
        angles = {}
        for i, lab in enumerate(ALL_LEGS):
            c, f, t = safe[i * 3], safe[i * 3 + 1], safe[i * 3 + 2]
            self._wires[lab] = (c, f, t)
            self.hx.driver.set_leg_angles(lab, c, f, t, smooth=False)
            angles[lab] = {"coxa": round(c, 2), "femur": round(f, 2), "tibia": round(t, 2),
                          "clamped": any(idx in clamped_idx for idx in (i * 3, i * 3 + 1, i * 3 + 2))}
        self.hx.driver.commit(duration_ms=NUDGE_DURATION_MS)
        self.hx.last_angles = angles
        self.hx.last_feet = self.feet_world
        return clamped_idx

    def _summary(self, results):
        return {"pose": dict(self.pose),
                "legs": [{"label": ALL_LEGS[i], "valid": r["valid"], "clamped": r["clamped"]}
                         for i, r in enumerate(results)]}

    # ------------------------------------------------------------------ #
    # Keyframes / emote export
    # ------------------------------------------------------------------ #
    def capture_keyframe(self, duration_ms=600, hold_ms=200, easing="ease_in_out",
                          lift=False, note=""):
        if not self.active:
            return None
        angles = [v for lab in ALL_LEGS for v in self._wires[lab]]
        kf = {"angles": angles, "duration_ms": float(duration_ms), "hold_ms": float(hold_ms),
              "easing": easing, "body_height": self.body_height}
        if lift:
            kf["lift"] = True
        if note:
            kf["note"] = note
        self.keyframes.append(kf)
        return kf

    def delete_keyframe(self, index):
        if 0 <= index < len(self.keyframes):
            del self.keyframes[index]

    def clear_keyframes(self):
        self.keyframes = []

    def export_emote(self, name, loop=False):
        if not _NAME_RE.match(name or ""):
            raise ValueError("invalid name (letters/digits/_/- only, 1-60 characters)")
        if not self.keyframes:
            raise ValueError("no keyframe captured")
        os.makedirs(EMOTES_DIR, exist_ok=True)
        emote = {"name": name,
                 "description": "Captured with pose_builder.py (climbing mode)",
                 "body_height": self.body_height,
                 "loop": bool(loop),
                 "keyframes": self.keyframes}
        path = os.path.join(EMOTES_DIR, name + ".json")
        with open(path, "w", encoding="utf-8") as fp:
            json.dump(emote, fp, indent=2, ensure_ascii=False)
        return path

    # ------------------------------------------------------------------ #
    # Telemetry
    # ------------------------------------------------------------------ #
    def get_state(self):
        return {
            "active": self.active,
            "pose": dict(self.pose) if self.active else None,
            "keyframes": [{"i": i, "note": k.get("note", ""), "duration_ms": k["duration_ms"],
                          "hold_ms": k["hold_ms"], "lift": k.get("lift", False)}
                         for i, k in enumerate(self.keyframes)],
        }
