# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
behaviors.py -- Behavior state machine for the HAL 9000 eye.

States:
  walk    : follows the left/right direction of movement, lively eye
  idle    : standing, still -- breathes, glances around
  drowsy  : standing, still for a long time -- calms down, gaze drifts down
  sleep   : robot NOT standing (lying down/relaxed) -- eyelid closed, pulsing glow
  waking  : the robot just stood up -- eyelid reopens, gaze recenters

Automatic PERIODIC blinking (walk/idle/manual look) was removed: the
blink() method still exists ("drowsy" state, currently unreachable, still
uses it) but nothing triggers it anymore in normal use.

Transitions are tied to the robot's ACTUAL state, not a timer:
  - sleep is driven BY posture (standing/lying down), not by inactivity:
    waking up = the robot stands up, sleeping = it sits/lies down.
  - idle -> drowsy is still based on STANDING inactivity (a bit of calm if
    the robot stays put without walking), but never closes the eye on its own.
  - walk only follows the left/right axis (gy always 0): never any up/down
    movement tied to locomotion (see robot_activity.py). Right stick
    (rotation, omega) takes priority if active; otherwise follows strafe
    (lr, left stick). Replaces an earlier "turret" effect (counter-rotation
    integrated over time) that felt "weird" in practice (abrupt reset after
    ~1.5s of sustained rotation, see TURRET_GAIN); direct following is
    simpler and more natural.

set_standing(bool) and set_activity(moving, lr, omega) are called on every
tick by the skin (see skins.py::HalSkin), which itself reads
robot_state.is_standing() and robot_activity.read_activity(). Run standalone
-> scripted auto demo (no robot).

set_button_activity(recent) (see button_activity.py): any gamepad button
pressed recently takes the eye out of idle, exactly like robot movement
(same is_active variable in _transitions()) -- the delay before returning to
idle after the last activity signal (movement OR button) is
WALK_EXIT_GRACE_S (2.0s of stillness before idle).

Manual look (L2 held on the gamepad, see set_manual_look()): takes priority
over the state above, only overrides gx/gy. AUTONOMOUS (no longer driven by
the right stick, which now drives the body's yaw instead, see
control_modes.py::set_look()): gaze stays almost straight with an
occasional erratic glance ("stare straight at someone", not the ambient
curiosity of idle).
"""
import math
import random
import time

from hal9000 import Hal9000


class HalBehavior:
    IDLE_TO_DROWSY = 6.0      # s in idle (standing, still) before drowsiness
    WAKE_DUR = 0.6            # s for the eyelid to open on waking
    WALK_TURN_THRESHOLD = 0.15   # |omega| above which it counts as turning
                                  # (otherwise "straight", see _st_walk)
    WALK_WANDER_AMP_X = 0.18     # amplitude of the slight continuous movement
    WALK_WANDER_AMP_Y = 0.10     # while walking straight (see _st_walk)
    # Governs both exiting "walk" on movement stopping AND the delay after a
    # button press (see set_button_activity below, same _active_grace_until
    # mechanism).
    WALK_EXIT_GRACE_S = 2.0      # continuous inactivity before leaving "walk"
    RY_DEADZONE = 0.15           # |ry| below this, no vertical command
    # Range (not a fixed value) to avoid a metronome effect (a predictable
    # rhythm the viewer anticipates), tight enough to chain glances quickly
    # without becoming periodic.
    GLANCE_MIN_S = 0.3
    GLANCE_MAX_S = 0.8
    # Manual look (L2 held): "mostly straight ahead, with an occasional
    # erratic glance" -- excursions much SMALLER and much more SPACED OUT
    # than idle's big glances (GLANCE_MIN_S/MAX_S/+-0.9 above), on purpose:
    # this is "staring at someone", not idle's ambient curiosity.
    LOOK_GLANCE_MIN_S = 1.5
    LOOK_GLANCE_MAX_S = 4.0
    LOOK_GLANCE_AMP = 0.35
    # Default blink duration (the blink() method itself is kept, see below
    # -- only the automatic PERIODIC triggers in walk/idle/manual look were
    # removed).
    BLINK_DUR_S = 0.30
    # Look toward what Rocky is looking at (see _rocky_gaze): image edge ->
    # 0.9 (the wide angle camera sees more than the eye can show), with a
    # slight drift around it.
    ROCKY_LOOK_GAIN = 0.9
    ROCKY_DRIFT = 0.05

    def __init__(self, hal):
        self.hal = hal
        self.state = "sleep"          # at boot, robot_state default = not standing
        self.ts = 0.0                 # time spent in the current state
        self.gx = self.gy = 0.0       # gaze target
        self.intensity = 1.0
        self.lid_base = 0.0           # eyelid (outside blinking) -- closed at boot
        self.blink_t = 1e9            # time since the blink started
        self.blink_dur = 0.0
        self.next_glance = 1.0
        self.lr = 0.0                  # current left/right direction (-1..1)
        self.omega = 0.0               # commanded pure rotation (-1..1, raw stick)
        self.ry = 0.0                  # right stick vertical (-1..1, down..up) --
                                        # drives the up/down gaze
        self._moving = False
        self._standing = False
        # ABSOLUTE clock, never reset to zero (unlike self.ts, reset on
        # every state change). Replaces an earlier discrete timer
        # (_walk_next_glance) for walking straight: that timer could become
        # STALE during a turn (self.ts keeps advancing even in _st_walk's
        # "turning" branch, which never consumes it) and triggered an
        # abrupt gaze jump as soon as walking straight resumed. A continuous
        # function of self._abs_t cannot go stale (always up to date, no
        # state to catch up on).
        self._abs_t = 0.0
        self._active_grace_until = 0.0   # see _transitions() -- anti-oscillation walk/idle
        # Manual look (L2 held on the gamepad) -- see set_manual_look().
        # Takes priority over the normal gx/gy computation (walk/idle/etc.
        # state machine) while active, applied last in update() -- does not
        # disturb lid/intensity/breathing, which keep following the normal
        # state. No longer driven by the stick (which now drives the body's
        # yaw instead, see control_modes.py::set_look()): AUTONOMOUS gaze,
        # see LOOK_GLANCE_*.
        self._manual_look = False
        self._look_ts = 0.0             # time since activation (reset on rising edge)
        self._look_next_glance = 1e9    # never reached while inactive
        self._look_gx = self._look_gy = 0.0
        # RECENT gamepad button press (see button_activity.py) -- any
        # button takes the eye out of idle, same mechanism as is_active
        # (movement/rotation) in _transitions().
        self._button_recent = False
        # Rocky's state, the PC brain (see rocky_face.py and set_rocky()):
        # overlay applied last in update().
        self._rocky_state = None
        self._rocky_level = 0.0
        self._rocky_look = None
        self._rocky_expr = None
        self._rocky_beat = None
        self._rocky_blink = None

    # ---------- integration API ----------
    def set_rocky(self, state, level=0.0, look=None, expr=None, beat=None, blink=None):
        """state: None (no Rocky / stale), "standby", "listening",
        "thinking" or "speaking"; level = its voice level (0..1). Fast
        attack / slower release smoothing: a readable pulse, not a flicker
        at the sample rate. look: what Rocky is looking at (see
        rocky_face.write_face): (x, y) in its camera image, "ahead" or
        None. blink: counter; when it changes, the eye blinks (a pause in
        its voice)."""
        if blink is not None and self._rocky_blink is not None and blink != self._rocky_blink:
            self.blink()
        self._rocky_blink = blink
        self._rocky_state = state
        self._rocky_look = look
        self._rocky_expr = expr   # "happy" / "surprised" / None, read by the "rocky" skin
        self._rocky_beat = beat   # (beat duration, phase, time) while dancing, read by the "rocky" skin
        k = 0.6 if level > self._rocky_level else 0.2
        self._rocky_level += (level - self._rocky_level) * k

    def _rocky_gaze(self):
        """Gaze (gx, gy) toward what Rocky is looking at, or None. In
        autonomous mode, the eye looks at what Rocky looks at (your face,
        the thing it points at), otherwise stays calmly ahead: no more
        random glances. Camera: x on the right of the image = on the
        robot's right = negative gx (see _st_walk, gx = -omega). A slight
        drift keeps the eye alive."""
        look = getattr(self, "_rocky_look", None)
        if look is None:
            return None
        t = self._abs_t
        drift = (self.ROCKY_DRIFT * math.sin(t * 0.6), 0.7 * self.ROCKY_DRIFT * math.sin(t * 0.45 + 1.3))
        if look == "ahead":
            return drift
        x, y = look
        gx = max(-0.9, min(0.9, -(x - 0.5) * 2.0 * self.ROCKY_LOOK_GAIN))
        gy = max(-0.8, min(0.8, (y - 0.5) * 2.0 * self.ROCKY_LOOK_GAIN))
        return gx + drift[0] * 0.5, gy + drift[1] * 0.5

    def _apply_rocky(self):
        """Speaking: pulses at its voice rate while looking at you.
        Thinking: gaze up and to the side, slight flicker. Listening: gaze
        straight ahead, a bit livelier. Standby: normal behavior. While
        walking or turning, the gaze keeps following direction (_st_walk):
        only brightness follows Rocky. What it looks at (_rocky_gaze) takes
        priority, except while thinking."""
        st = self._rocky_state
        t = self._abs_t
        if self.state == "walk":
            if st == "speaking":
                self.intensity = 0.75 + 0.6 * self._rocky_level
            return
        gaze = self._rocky_gaze() if st != "thinking" else None
        if gaze is not None:
            self.hal.gaze_slew = 0.2
            self.gx, self.gy = gaze
            if st == "speaking":
                self.intensity = 0.75 + 0.6 * self._rocky_level
            elif st == "listening":
                self.intensity = 1.1
            return
        if st == "speaking":
            self.hal.gaze_slew = 0.2
            self.gx = 0.06 * math.sin(t * 0.9)
            self.gy = 0.04 * math.sin(t * 0.7)
            self.intensity = 0.75 + 0.6 * self._rocky_level
        elif st == "thinking":
            self.hal.gaze_slew = 0.06
            self.gx, self.gy = 0.45, -0.45   # gy < 0 = upward (see _st_sleep)
            self.intensity = 0.95 + 0.08 * math.sin(t * 9.0)
        elif st == "listening":
            self.hal.gaze_slew = 0.25
            self.gx = 0.05 * math.sin(t * 0.5)
            self.gy = 0.0
            self.intensity = 1.1

    def set_standing(self, standing):
        self._standing = bool(standing)

    def set_button_activity(self, recent):
        """recent=True if a gamepad button was pressed recently (freshness
        decided by the caller, see skins.py) -- takes the eye out of
        idle/drowsy, exactly like robot movement (see _transitions())."""
        self._button_recent = bool(recent)

    def set_manual_look(self, active):
        active = bool(active)
        if active and not self._manual_look:
            # Rising edge -- reset the glance timer (same pitfall as
            # idle/_enter(): a stale next_glance from a previous activation
            # would prevent any glance for a long time).
            self._look_ts = 0.0
            self._look_next_glance = random.uniform(self.LOOK_GLANCE_MIN_S, self.LOOK_GLANCE_MAX_S)
            self._look_gx = self._look_gy = 0.0
        self._manual_look = active

    def set_activity(self, moving, lr=None, omega=None, ry=None):
        self._moving = moving
        if lr is not None:
            self.lr = max(-1.0, min(1.0, lr))
        if omega is not None:
            self.omega = max(-1.0, min(1.0, omega))
        if ry is not None:
            self.ry = max(-1.0, min(1.0, ry))

    def blink(self, dur=None):
        # dur=None (not a literal default) so ALL calls without an
        # explicit duration (idle, walk, L2 look) benefit uniformly from
        # BLINK_DUR_S -- only drowsy (explicit 0.5s, currently unreachable
        # state) stays unchanged.
        self.blink_t = 0.0
        self.blink_dur = dur if dur is not None else self.BLINK_DUR_S

    def _enter(self, s):
        if s != self.state:
            print(f"[HAL] {self.state} -> {s}")
            self.state = s
            self.ts = 0.0
            if s == "idle":
                # Avoids a stale next_glance from a previous idle session
                # (compared against self.ts which just reset to 0) -- bug
                # found on real hardware: without this reset, next_glance
                # could stay at an old value much larger than the new
                # self.ts, preventing any glance for a long time.
                self.next_glance = random.uniform(self.GLANCE_MIN_S, self.GLANCE_MAX_S)

    # ---------- loop ----------
    def update(self, dt):
        self.ts += dt
        self._abs_t += dt
        self.blink_t += dt
        self._look_ts += dt
        self._transitions()
        getattr(self, "_st_" + self.state)(dt)

        # Manual look (L2 held): overrides gx/gy computed by the current
        # state, LAST -- lid/intensity/breathing keep following the normal
        # state (walk/idle/etc.), only gaze direction is taken over. No
        # longer driven by the stick (which now drives the body's yaw
        # instead, see control_modes.py::set_look()): AUTONOMOUS gaze,
        # "mostly straight ahead, occasional erratic glance", same
        # mechanism as idle (timer + random excursion) but noticeably
        # smaller and more spaced out (LOOK_GLANCE_* vs GLANCE_*, see class
        # header).
        if self._manual_look:
            self.hal.gaze_slew = 0.35   # responsive but not instant
            if self._look_ts >= self._look_next_glance:
                self._look_gx = random.uniform(-self.LOOK_GLANCE_AMP, self.LOOK_GLANCE_AMP)
                self._look_gy = random.uniform(-self.LOOK_GLANCE_AMP, self.LOOK_GLANCE_AMP) * 0.7
                self._look_next_glance = self._look_ts + random.uniform(
                    self.LOOK_GLANCE_MIN_S, self.LOOK_GLANCE_MAX_S)
            self.gx, self.gy = self._look_gx, self._look_gy

        if self._rocky_state and self._standing and self.state not in ("sleep", "waking"):
            self._apply_rocky()

        # blink: quick eyelid dip layered over lid_base
        if self.blink_t < self.blink_dur:
            bf = 1.0 - math.sin(math.pi * self.blink_t / self.blink_dur)  # 1->0->1
        else:
            bf = 1.0
        self.hal.lid = max(0.0, self.lid_base * bf)
        self.hal.set_mood(self.intensity)
        self.hal.set_gaze(self.gx, self.gy)

    def _transitions(self):
        s = self.state
        if not self._standing:
            if s != "sleep":
                self._enter("sleep")
            return
        # A rotation in place must count as walking, independent of
        # self._moving (the "moving" flag sent by the control layer may not
        # trigger on a pure rotation depending on the path taken) --
        # otherwise the eye stays in idle (big random glances) DURING a
        # turn instead of following it, which read as a gaze jump.
        turning = abs(self.omega) > self.WALK_TURN_THRESHOLD
        # _button_recent included: any gamepad button press takes the eye
        # out of idle, same mechanism as movement/rotation above (see
        # set_button_activity()).
        is_active = self._moving or turning or self._button_recent
        # Anti-oscillation: without a grace delay, an activity signal
        # wavering near the threshold (stick noise / ~10Hz write rate vs
        # ~30fps read) caused RAPID flip-flopping between walk/idle several
        # times per second (seen in logs: "walk -> idle -> walk -> idle..."
        # in bursts) -- each return to idle instantly switches gaze_slew
        # (0.85, very lively), perceived as a gaze jump. Only leave "walk"
        # after CONTINUOUS inactivity of WALK_EXIT_GRACE_S (same principle
        # as WALK_DEADMAN_S on the control side), on self._abs_t (never
        # reset to zero).
        if is_active:
            self._active_grace_until = self._abs_t + self.WALK_EXIT_GRACE_S
        if s == "sleep":
            self._enter("waking")
        elif s == "waking" and self.ts > self.WAKE_DUR:
            self._enter("walk" if is_active else "idle")
        elif is_active and s in ("idle", "drowsy"):
            self._enter("walk")
        elif s == "walk" and not is_active and self._abs_t >= self._active_grace_until:
            self._enter("idle")
        # idle -> drowsy removed: idle should stay idle (erratic glances)
        # for as long as the robot stands still, regardless of how long,
        # and only go into the sleepy look when it actually lies down.
        # "drowsy" stays in the code (_st_drowsy, IDLE_TO_DROWSY) but is no
        # longer reached automatically -- can still be triggered manually
        # later if needed.

    # ---------- states ----------
    def _st_walk(self, dt):
        self.lid_base = 1.0
        self.intensity = 1.0   # constant: a brightness change between walking
                                # and standing still was distracting
        self.hal.breath_period = 2.2
        # Sign convention: "we ARE the screen" (first person view, the eye
        # looks IN the direction the robot moves), not "we look at a face"
        # (which would mirror left/right). The direct sign went the wrong way
        # on the real robot.
        # ry (right stick vertical) drives gy directly as soon as it leaves
        # its dead zone, overriding the default of each branch (turning or
        # straight) while the stick is held. Direct "+" sign: "-" was
        # inverted on the real robot.
        ry_active = abs(self.ry) > self.RY_DEADZONE
        ry_gy = self.ry if ry_active else None

        if abs(self.omega) > self.WALK_TURN_THRESHOLD:
            # turning: follow the rotation (right stick)
            self.hal.gaze_slew = 0.16      # smooth follow of the direction
            self.gx = -self.omega
            self.gy = ry_gy if ry_gy is not None else 0.0
            return

        # straight (or strafe, omega near zero): look ahead with a SLIGHT
        # continuous movement so the eye does not look frozen (NOT the big
        # random glances of idle). A continuous function of self._abs_t
        # (never reset) rather than a discrete timer: this removes by design
        # the jump when coming out of a turn (no timer that can go stale
        # during the "turning" branch above, see self._abs_t in __init__).
        self.hal.gaze_slew = 0.10
        self.gx = self.WALK_WANDER_AMP_X * math.sin(self._abs_t * 0.35)
        self.gy = ry_gy if ry_gy is not None else \
            self.WALK_WANDER_AMP_Y * math.sin(self._abs_t * 0.23 + 1.7)

    def _st_idle(self, dt):
        self.lid_base = 1.0
        self.intensity = 1.0
        self.hal.breath_period = 3.2
        self.hal.gaze_slew = 0.55          # quick saccades; higher values
                                            # converge in 2-3 frames, the path
                                            # is not visible ("teleport" look)
        if self.ts >= self.next_glance:
            self.gx = random.uniform(-0.9, 0.9)
            self.gy = random.uniform(-0.8, 0.8)
            self.next_glance = self.ts + random.uniform(self.GLANCE_MIN_S, self.GLANCE_MAX_S)

    def _st_drowsy(self, dt):
        # keep the brightness; the gaze calms down and starts to drop; slow blinks
        self.intensity = 1.0
        self.hal.breath_period = 4.5
        self.hal.gaze_slew = 0.07          # slow movements
        self.gx = 0.0
        self.gy = 0.55                     # starts looking down
        if self.blink_t > 4.0:             # 1.5 s gave a blink about every 2 s,
            self.blink(0.5)                # too frequent for "slow and spaced"

    def _st_sleep(self, dt):
        # full brightness kept; gaze down; eyelid coming down from the top
        self.intensity = 1.0
        self.hal.gaze_slew = 0.05
        self.gx = 0.0
        self.gy = 0.9                      # looks down
        self.hal.breath_period = 6.0
        # close the eyelid over ~1.6 s, then keep a thin pulsing slit
        slit = 0.05 + 0.03 * (0.5 + 0.5 * math.sin(self.ts * 2 * math.pi / 5.0))
        self.lid_base = max(slit, 1.0 - self.ts / 1.6)

    def _st_waking(self, dt):
        self.intensity = min(1.1, 0.6 + 1.2 * self.ts)
        self.hal.gaze_slew = 0.3
        self.gx = 0.0
        self.gy = 0.0                      # raise the gaze
        self.lid_base = min(1.0, self.ts / self.WAKE_DUR)


def _demo(fps=60):
    hal = Hal9000()
    beh = HalBehavior(hal)
    print(">>> HAL behavior demo. Ctrl+C to turn off.")
    dt_target = 1.0 / fps
    t0 = time.monotonic()
    prev = t0
    nd = t0 + dt_target
    try:
        while True:
            now = time.monotonic()
            dt = now - prev
            prev = now
            t = now - t0
            # demo script (no real robot): lying 2 s, standing+translation 3.5 s (lr
            # sweeps left/right), standing+rotation 3.5 s (constant omega, "turret"
            # demo), standing still 6 s (idle then drowsy), then lies down, loop
            phase = t % 21.0
            standing = phase >= 2.0
            translating = 2.0 <= phase < 5.5
            rotating = 5.5 <= phase < 9.0
            moving = translating or rotating
            lr = math.sin(t * 0.9) if translating else 0.0
            omega = 0.6 if rotating else 0.0
            beh.set_standing(standing)
            beh.set_activity(moving, lr, omega)
            beh.update(dt)
            hal.render(t)
            now2 = time.monotonic()
            if nd - now2 > 0:
                time.sleep(nd - now2)
            nd += dt_target
    except KeyboardInterrupt:
        pass
    finally:
        hal.close()
        print("\nHAL offline.")


if __name__ == "__main__":
    _demo()
