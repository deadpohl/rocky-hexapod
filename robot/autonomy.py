# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
autonomy.py -- Autonomous mode: Rocky, the brain running on the PC
(see brain/rocky_voice.py), drives the robot.

- At startup the robot is in normal gamepad control.
- Hold L1 + B (see gamepad_bridge.py): switches to autonomous mode IF Rocky
  is running on the PC (recent heartbeat on GET /rocky/heartbeat, see
  server.py) and the robot is standing. Otherwise refused.
- In autonomous mode, any button returns to manual control. The sticks move
  the robot WITHOUT leaving the mode: while the gamepad drives (and for
  USER_DRIVE_GRACE_S after), Rocky's moves are ignored and he drops what he
  was doing (halt_seq, like STOP). At rest the gamepad stays silent
  (otherwise its zeros would override Rocky's sticks). Rocky is obeyed
  (rocky_sticks, curious_hold, rocky_look, see server.py) ONLY in this mode.
- Exception, the STOP button (A): the robot stops dead and Rocky cannot move
  for HALT_HOLD_S, but keeps control (he still talks and looks around). The
  PC sees it in the heartbeat (halt_seq) and drops what it was doing
  (exploring, coming to you).
- X asks Rocky to describe what he sees right now (describe_seq in the
  heartbeat); he keeps control too.
- Walking safeguards, enforced on the robot whatever the PC asks: stick
  capped at ROCKY_MAX_STICK, and no more than ROCKY_MAX_BURST_S of continuous
  translation (then a forced pause of ROCKY_BURST_PAUSE_S). The STOP button
  is the last line of defense.
- ToF (see tof.py): obstacle ahead -> Rocky's FORWARD walk is cancelled
  (turning and backing up stay allowed). The floor is calibrated each time
  autonomous mode starts (robot standing: keep the way ahead clear).
- If the PC stops responding, automatic return to manual control, robot
  stopped.
"""
import threading
import time

import tof

# Rocky sends a heartbeat every 0.5 s, and every rocky_* command received over
# WebSocket counts too (see server.py). The Pi's WiFi has gaps of 1 to 4.2 s
# when the camera stream loads it (measured ping 100-1500 ms, gaps of 2.5-4.2 s
# about every 4 min): shorter timeouts dropped autonomous mode on their own.
# Safe: walking already stops 0.8 s after the last command (STICKS_TIMEOUT_S).
ROCKY_TIMEOUT_S = 8.0
USER_DRIVE_STICK = 0.2      # stick pushed beyond this (on -1..1) = the gamepad is driving
USER_DRIVE_GRACE_S = 1.0    # ... and Rocky stays ignored for this long after release
ROCKY_MAX_STICK = 0.6   # Rocky never walks faster than 60% of max speed...
ROCKY_MAX_TURN = 0.9    # turning in place: faster, it does not approach anything
ROCKY_MAX_BURST_S = 4.0     # max continuous translation...
ROCKY_BURST_PAUSE_S = 1.0   # ... then a forced pause
HALT_HOLD_S = 3.0       # after STOP, Rocky's moves are ignored for this long
# Emotes Rocky may play on his own (rocky_emote command). The "pee" gag stays
# gamepad-only.
ROCKY_EMOTES = ("wave", "foot_stomp", "defensive_aggressive", "aggressive_stance")
_TRANSLATE_EPS = 0.05

TAP_LEG = "R1"
TAP_FEMUR_DEG = 44.0    # dance tap: femur raised to 44 deg
TAP_MIN_MOVE_MS = 150   # measured (foot_stomp): below this the servo cannot keep up

_create_lock = threading.Lock()


def make_tap_emote(current, period_s, count, femur_deg=TAP_FEMUR_DEG, leg=TAP_LEG):
    """Rhythmic leg taps (Rocky's dance): on each beat, the femur of `leg`
    rises to femur_deg during the first half of the beat and taps during the
    second. Tempo too fast for the servo: one tap every two beats.
    current = actual {label: (coxa, femur, tibia)} (the rest of the body
    does not move)."""
    from config import LEG_MOUNTS
    labels = [m[4] for m in LEG_MOUNTS]
    base = [float(v) for lab in labels for v in current[lab]]
    up = list(base)
    up[labels.index(leg) * 3 + 1] = float(femur_deg)
    period_ms = float(period_s) * 1000.0
    count = max(1, int(count))
    if period_ms / 2 < TAP_MIN_MOVE_MS:
        # One tap every two beats, and half as many taps: the duration stays
        # count * period_s, which the PC waits for before the next step
        # (otherwise it doubled and the dance fell behind).
        period_ms *= 2
        count = max(1, round(count / 2))
    half = period_ms / 2

    def kf(angles, dur, easing):
        return {"angles": angles, "duration_ms": dur, "hold_ms": 0, "easing": easing}

    frames = [kf(base, 0, "linear")]
    for _ in range(count):
        frames += [kf(up, half, "ease_in_out"), kf(base, half, "linear")]
    return {"name": "tape_rythme", "loop": False, "keyframes": frames, "ramp_in_s": 0.2, "ramp_out_s": 0.2}


PAD_LOST_SIT_DELAY_S = 1.0     # gamepad lost: walking stops (sticks at 0), then he lies down
PAD_LOST_SIT_TIMEOUT_S = 15.0  # ... waiting at most this long for a running emote to end

RHYTHM_MAX_TAPS = 16
RHYTHM_MAX_GAP_S = 1.5


def make_rhythm_emote(current, intervals, femur_deg=TAP_FEMUR_DEG, leg=TAP_LEG):
    """Rocky repeats a rhythm you tapped: one tap, then one tap after each of
    the `intervals` (seconds). Between two taps the femur rises during half
    the gap and taps during the other half. Too fast for the servo (half <
    TAP_MIN_MOVE_MS): the whole rhythm is played slower, same proportions."""
    from config import LEG_MOUNTS
    labels = [m[4] for m in LEG_MOUNTS]
    base = [float(v) for lab in labels for v in current[lab]]
    up = list(base)
    up[labels.index(leg) * 3 + 1] = float(femur_deg)
    gaps = []
    for g in list(intervals)[:RHYTHM_MAX_TAPS - 1]:
        try:
            gaps.append(min(max(float(g), 0.05), RHYTHM_MAX_GAP_S) * 1000.0)
        except (TypeError, ValueError):
            break
    slow = max([1.0] + [2 * TAP_MIN_MOVE_MS / g for g in gaps])
    gaps = [g * slow for g in gaps]

    def kf(angles, dur, easing):
        return {"angles": angles, "duration_ms": round(dur), "hold_ms": 0, "easing": easing}

    frames = [kf(base, 0, "linear"), kf(up, 2 * TAP_MIN_MOVE_MS, "ease_in_out"), kf(base, TAP_MIN_MOVE_MS, "linear")]
    for g in gaps:
        frames += [kf(up, g / 2, "ease_in_out"), kf(base, g / 2, "linear")]
    return {"name": "tape_rythme", "loop": False, "keyframes": frames, "ramp_in_s": 0.2, "ramp_out_s": 0.2}


def _clamp(v, lim):
    return max(-lim, min(lim, float(v)))


class Autonomy:
    def __init__(self, robot):
        self.robot = robot
        self.active = False
        self.rocky_last_seen = 0.0
        self.halt_seq = 0
        self._halt_until = 0.0
        self._burst_start = None
        self._burst_block_until = 0.0
        self._user_drive_t = 0.0
        self.pad_lost_seq = 0   # changes on each gamepad loss (Rocky says it, see pad_lost)
        self._prank_until = 0.0  # full speed allowed until (see PRANK_FULL_SPEED_S)
        self.fresh_seq = 0      # changes on each L1 + Y: Rocky starts from scratch (see enter)
        self.describe_seq = 0   # changes on each X press in autonomous mode (see describe)
        self.tof = tof.get()
        self._lock = threading.Lock()
        threading.Thread(target=self._watchdog, daemon=True).start()

    def pad_lost(self, sit_delay_s=PAD_LOST_SIT_DELAY_S, sit_timeout_s=PAD_LOST_SIT_TIMEOUT_S):
        """Gamepad lost (e.g. the Pi's Bluetooth chip crashed: no STOP button
        any more). Rocky loses control at once, and the robot lies down if
        standing, for safety. Lying down waits for walking to stop
        (sit_delay_s) and for a running emote to end (up to sit_timeout_s)."""
        self.pad_lost_seq += 1
        self.exit("gamepad lost")
        self.robot.modes.set_sticks(0.0, 0.0, 0.0, 0.0)
        if not self.robot.standing:
            return
        print("[AUTONOMY] Gamepad lost -- the robot lies down for safety.")

        def lie_down():
            time.sleep(sit_delay_s)
            until = time.monotonic() + sit_timeout_s
            while self.robot.standing and time.monotonic() < until:
                self.robot.sit_down()   # busy (emote running): retry
                if self.robot.standing:
                    time.sleep(0.5)
        threading.Thread(target=lie_down, daemon=True).start()


    def rocky_alive(self):
        return time.monotonic() - self.rocky_last_seen < ROCKY_TIMEOUT_S

    def heartbeat(self):
        self.rocky_last_seen = time.monotonic()

    def enter(self, fresh=False):
        """L1 + B: Rocky takes control. fresh (L1 + Y, for a new video take): he
        starts from scratch, conversation and memories forgotten. Only the
        signal here, read with the heartbeat along with "autonomous"."""
        with self._lock:
            if self.active:
                return True
            if not self.rocky_alive():
                print("[AUTONOMY] Refused -- Rocky is not running on the PC.")
                return False
            if not self.robot.standing:
                print("[AUTONOMY] Refused -- robot not standing.")
                return False
            self.robot.modes.set_sticks(0.0, 0.0, 0.0, 0.0)
            self._burst_start = None
            if fresh:
                self.fresh_seq += 1   # before active: Rocky sees both in the same heartbeat
            self.active = True
        self.robot.modes.breathe = True   # breathing at rest (see control_modes.BREATHE_*)
        self.tof.calibrate_floor()
        print(f"[AUTONOMY] ON{' (fresh: Rocky starts from scratch)' if fresh else ''} -- Rocky drives (sticks = "
              f"move him, A = stop, any other button = take back control).")
        return True


    def exit(self, reason):
        with self._lock:
            if not self.active:
                return
            self.active = False
        self.robot.modes.breathe = False
        self.robot.modes.set_sticks(0.0, 0.0, 0.0, 0.0)
        self.robot.modes.set_look(False)
        self.robot.modes.set_lean(0.0, 0.0)
        self.robot.modes.set_dance(None)
        self.robot.set_curious_hold(False)
        print(f"[AUTONOMY] OFF ({reason}) -- manual control.")

    def describe(self):
        """X in autonomous mode: Rocky describes what he sees right now, he
        keeps control. Only the signal here, read with the heartbeat."""
        self.describe_seq += 1
        print("[AUTONOMY] X -- Rocky is asked to describe what he sees.")

    def halt(self):
        """STOP button: dead stop, Rocky keeps control but does not move for
        HALT_HOLD_S. A raised nose stays as is (harmless)."""
        self.halt_seq += 1
        self._halt_until = time.monotonic() + HALT_HOLD_S
        self.robot.modes.set_sticks(0.0, 0.0, 0.0, 0.0)
        self.robot.modes.set_dance(None)
        self.robot.set_curious_hold(False)
        print("[AUTONOMY] STOP -- Rocky stops (he keeps control).")

    def user_sticks(self, lx, ly, rx, ry, now=None):
        """Gamepad sticks in autonomous mode. True = the gamepad is driving: pass
        them through as is (zeros included during USER_DRIVE_GRACE_S, to stop
        the robot on release). When the user takes over, Rocky drops what he
        was doing (halt_seq) and puts away his leg and dance."""
        now = time.monotonic() if now is None else now
        if max(abs(v) for v in (lx, ly, rx, ry)) < USER_DRIVE_STICK:
            return self.user_driving(now)
        if not self.user_driving(now):
            self.halt_seq += 1
            self.robot.modes.set_dance(None)
            self.robot.set_curious_hold(False)
            print("[AUTONOMY] Gamepad sticks -- you are moving Rocky (he stays in autonomous mode).")
        self._user_drive_t = now
        return True

    def user_driving(self, now=None):
        now = time.monotonic() if now is None else now
        return now - self._user_drive_t < USER_DRIVE_GRACE_S

    def rocky_may_move(self):
        """Rocky may move: autonomous mode, and the gamepad is not driving."""
        return self.active and not self.user_driving()

    def filter_sticks(self, lx, ly, rx, ry, now=None):
        """Sticks requested by Rocky -> sticks applied (safeguards)."""
        now = time.monotonic() if now is None else now
        if now < self._halt_until:
            return 0.0, 0.0, 0.0, 0.0
        lim = 1.0 if now < self._prank_until else ROCKY_MAX_STICK   # prank: full speed (see PRANK_FULL_SPEED_S)
        lx, ly, ry = (_clamp(v, lim) for v in (lx, ly, ry))
        rx = _clamp(rx, ROCKY_MAX_TURN)
        if ly < -_TRANSLATE_EPS and self.tof.blocked():
            ly = 0.0   # forward = ly < 0 (control_modes: vx = -ly)
        if abs(lx) > _TRANSLATE_EPS or abs(ly) > _TRANSLATE_EPS:
            if now < self._burst_block_until:
                return 0.0, 0.0, rx, ry
            if self._burst_start is None:
                self._burst_start = now
            elif now - self._burst_start > ROCKY_MAX_BURST_S:
                self._burst_start = None
                self._burst_block_until = now + ROCKY_BURST_PAUSE_S
                print(f"[AUTONOMY] Continuous walk > {ROCKY_MAX_BURST_S:.0f}s -- forced pause.")
                return 0.0, 0.0, rx, ry
        else:
            self._burst_start = None
        return lx, ly, rx, ry

    def _watchdog(self):
        while True:
            time.sleep(0.5)
            if self.active and not self.rocky_alive():
                self.exit("Rocky stopped responding")


def of(robot):
    """Single instance attached to the robot, created on first call (gamepad
    or server, in any order)."""
    with _create_lock:
        aut = getattr(robot, "autonomy", None)
        if aut is None:
            aut = Autonomy(robot)
            robot.autonomy = aut
        return aut
