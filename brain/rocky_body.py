# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
rocky_body.py -- Rocky's body: runs its actions (LLM tags such as
[point: left] or [look: right]) on the hexapod through hexapod_link.py.

Runs in its own thread: a movement never blocks the voice. The brain (LLM,
~1-2 s per decision) chooses WHAT to do; this module decides HOW, and safety
stays on the robot side (stick watchdog, curious gesture guards, automatic
release).

Actions:
- point: raises a front leg (curious gesture) toward left/center/right, held
         until the end of the reply (end_reply). Leg on the side of the
         thing (left: L1, right: R1, center: one then the other). Rare: at
         most one gesture per point_cooldown seconds AND every point_every
         replies, otherwise it loses its meaning.
- look:  turns in place to look elsewhere.
- nod:   happy body nod (when you give a thumbs up).
- walk / turn / tilt: walking steps, a turn of a given duration, nose up
         (explore / come to you behaviors, see rocky_moves.py).
- pose:  nose, yaw, roll, torso leaning back (see gaze.py), feet fixed.
"""
import json
import os
import queue
import threading
import time

DIRECTIONS = ("left", "center", "right")
# LLM [emote: ...] -> robot emote (see autonomy.ROCKY_EMOTES, the robot's
# whitelist). English names on the LLM side: it picks them better when they
# describe the emotion rather than the gesture.
EMOTES = {"hello": "wave", "impatient": "foot_stomp", "alarmed": "defensive_aggressive",
          "tough": "aggressive_stance"}
EMOTES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot", "emotes")


def emote_seconds(name):
    """Duration of an emote from its file (the robot does not say when it
    ends); 4 s if the file cannot be read."""
    try:
        with open(os.path.join(EMOTES_DIR, name + ".json"), encoding="utf-8") as f:
            frames = json.load(f)["keyframes"]
        return sum(k.get("duration_ms", 0) + k.get("hold_ms", 0) for k in frames) / 1000.0
    except (OSError, ValueError, KeyError):
        return 4.0


# Aim of the "point" gesture (measured with the wide angle camera): a box was
# placed where each held gesture aimed, and its position in the image was
# noted (x in pixels on a 640 wide image, 320 = straight ahead). Signed
# angle: + = to the right, - = to the left. At 0, L1 aims left of the axis
# and R1 right: straight ahead is R1 turned about 6 deg to the left.
# Per elevation (0 = leg low; 30 and 60 measured with the box held in the
# air): with the leg raised, the fan narrows on the sides (R1 +20 aims at
# x=510 on the floor, 416 at 60 deg): it must turn more to aim as far.
POINT_CALIB = {
    "L1": {0: ((50, -30.0), (104, -20.0), (170, -10.0), (228, 0.0), (283, 8.0)),
           30: ((107, -20.0), (226, 0.0), (273, 8.0)),
           60: ((135, -20.0), (223, 0.0), (265, 8.0))},
    "R1": {0: ((300, -8.0), (370, 0.0), (426, 10.0), (510, 20.0), (550, 30.0)),
           30: ((298, -8.0), (333, 0.0), (460, 20.0)),
           60: ((298, -8.0), (340, 0.0), (416, 20.0))},
}
POINT_MAX_DEG = 35.0   # the robot clamps at 40
POINT_HOLD_S = 5.0     # gesture held at least this long (leg travel included)
STATUS_TRIES = 3       # robot status asked up to 3 times (1.5 s each) before giving up a movement
# Nose fully up (tilt 1 = 17 deg, config.POSE_PITCH_MAX_DEG): the image moves
# up by about 17 / 85 of its height (vertical field ~85 deg, estimated from
# the 113 deg measured horizontally; to be checked on the robot).
TILT_IMAGE_SHIFT = 0.2
# Body turned or tilted when the image was taken: the body turning slightly
# shifted the leg, which no longer pointed exactly at the object. Before the
# gesture, _level straightens the body, so aiming must be done in the frame
# of the straight body. Yaw: yaw 1 = 15 deg (config.POSE_YAW_MAX_DEG),
# ~640/113 px per degree at the image center. Pitch: tilt 1 = 17 deg
# (TILT_IMAGE_SHIFT of image height), nose 1 = 5 deg and back 1 = 4 deg nose
# up (control_modes.LEAN_NOSE_DEG, LEAN_BACK_PITCH_DEG).
YAW_DEG = 15.0
IMAGE_PX_PER_DEG = 640 / 113.0
TILT_DEG = 17.0
NOSE_DEG = 5.0
BACK_PITCH_DEG = 4.0


def aim_neutral(px, py, pose):
    """(x in pixels on 640, y as a fraction of height) in the straight body
    frame, for what was at (px, py) (0..1) on an image taken in posture
    `pose` (dict of POSE_KEYS). Body turned right: the thing is further
    right than it looked."""
    x = px * 640 + pose.get("yaw", 0.0) * YAW_DEG * IMAGE_PX_PER_DEG
    pitch = (pose.get("tilt", 0.0) * TILT_DEG + pose.get("nose", 0.0) * NOSE_DEG
             + max(pose.get("back", 0.0), 0.0) * BACK_PITCH_DEG)
    return x, py - pitch * TILT_IMAGE_SHIFT / TILT_DEG
LISTEN_NOD_S = 1.0     # one listening nod: one down and back
LISTEN_NOD_AMP = 0.3   # of the dance nod amplitude (6 deg): ~2 deg
NOD_FADE_S = 1.6       # end fade (control_modes, tau 0.35 s): the robot is only "neutral" after it
INHALE_S = 1.5         # breath in before speaking (control_modes.INHALE_*, + margin)
PERK_S = 1.0           # attention perk (breath in 0.15 + 0.7 s, + margin)
LAUGH_S = 1.3          # laugh (control_modes.LAUGH_COUNT x LAUGH_PERIOD_S, + margin)
POSE_KEYS = ("tilt", "yaw", "roll", "back", "height", "nose")   # rocky_look overlays (see _pose)
LEAN_ROLL_DEG = 8.0    # roll 1 = control_modes.LEAN_ROLL_MAX_DEG
STEPS = ("walk", "turn", "look", "dash")   # actions where the legs move (see stepping)
# The dash goes at full speed (the robot allows it right after ZL, see autonomy.PRANK_FULL_SPEED_S)
DASH_SPEED = 1.0
# Posture layers, so reactions do not step on each other: each reaction has
# its layer, and for each axis the highest priority layer that set it wins
# (see set_layer): backing off when you get close to the camera > examining
# what you show > emotion posture > looking (nose up, body toward you) >
# mirroring your tilted head.
LAYER_ORDER = ("space", "inspect", "mood", "gaze", "mirror")
WIGGLE_S = 1.6         # victory wiggle (fast sway)
POSE_SETTLE_S = 0.15   # after a posture change (the robot smooths it itself)
RHYTHM_TAP_MS = 150    # autonomy.TAP_MIN_MOVE_MS: the first tap comes 3 x this after the start
# Height (R1 straight ahead, box held where the leg aimed): y in the image
# (480 high) -> femur elevation. ~2.6 px per degree up to 40, then ~6 (the
# femur straightens): 60 = a seated face at ~1 m. Above y=91 (60 deg, last
# measurement), the leg does not aim higher.
POINT_ELEV_CALIB = ((91, 60.0), (147, 50.0), (220, 40.0), (245, 30.0), (272, 20.0), (298, 10.0), (323, 0.0))
POINT_SPLIT_X = 288    # left of it: L1, right: R1 (between their most central points)
# Center of each third of the image: what [point: left|center|right] means
POINT_X = {"left": 107, "center": 320, "right": 533}


def point_elevation(y, height=480):
    """Elevation (femur degrees) to point at what is y pixels from the top of
    an image `height` high: 0 below the base pose, at most the top of
    POINT_ELEV_CALIB."""
    y = y * 480.0 / height
    pts = POINT_ELEV_CALIB
    if y <= pts[0][0]:
        return pts[0][1]
    if y >= pts[-1][0]:
        return 0.0
    (y0, e0), (y1, e1) = next((p, q) for p, q in zip(pts, pts[1:]) if p[0] <= y <= q[0])
    return round(e0 + (e1 - e0) * (y - y0) / (y1 - y0), 1)


def _angle_at(pts, x):
    """Angle to aim at x from an (x, angle) table: interpolation, extended
    beyond the end points."""
    if x <= pts[0][0]:
        (x0, a0), (x1, a1) = pts[0], pts[1]
    elif x >= pts[-1][0]:
        (x0, a0), (x1, a1) = pts[-2], pts[-1]
    else:
        (x0, a0), (x1, a1) = next((p, q) for p, q in zip(pts, pts[1:]) if p[0] <= x <= q[0])
    return a0 + (a1 - a0) * (x - x0) / (x1 - x0)


def point_command(x, width=640, elevation=0.0):
    """(leg, direction, angle) to point at what is x pixels from the left
    edge of an image `width` wide, leg raised by `elevation` deg:
    POINT_CALIB interpolated between the measured elevations, clamped."""
    x = x * 640.0 / width
    leg = "L1" if x < POINT_SPLIT_X else "R1"
    layers = sorted(POINT_CALIB[leg].items())
    e = min(max(elevation, layers[0][0]), layers[-1][0])
    (e0, p0), (e1, p1) = next((a, b) for a, b in zip(layers, layers[1:]) if a[0] <= e <= b[0])
    w = (e - e0) / (e1 - e0)
    angle = (1 - w) * _angle_at(p0, x) + w * _angle_at(p1, x)
    angle = max(-POINT_MAX_DEG, min(POINT_MAX_DEG, angle))
    if abs(angle) < 0.5:
        return leg, None, 0.0
    return leg, ("right" if angle > 0 else "left"), round(abs(angle), 1)


class RockyBody:
    def __init__(self, link, point_amount=20.0, turn_seconds=0.6, turn_rate=0.8, settle_seconds=1.0,
                 walk_speed=0.4, point_cooldown=60.0, point_every=4, log=print, clock=time.time, locate=None):
        self.link = link
        # locate(thing) -> (x, y) between 0 and 1 in the image, or None: for
        # [point: the red box] (fine aim, see rocky_voice.locate)
        self.locate = locate
        # On the real robot it pointed far too often, one gesture after
        # another. The prompt alone is not enough ([point] on 11 replies out
        # of 12): these two limits enforce it.
        self.point_cooldown = point_cooldown
        self.point_every = point_every
        self.replies_since_point = point_every
        self.point_leg = "L1"   # center: alternates (starts with R1)
        self.clock = clock
        self.last_point = -1e9
        self.point_amount = point_amount
        self.turn_seconds = turn_seconds
        self.turn_rate = turn_rate
        self.walk_speed = walk_speed
        self.settle_seconds = settle_seconds
        self.log = log
        self.queue = queue.Queue()
        self.pointing = False
        self.point_t0 = 0.0
        self.point_asked = False
        self.tilt = 0.0   # nose up (0..1), last sent
        self.yaw = 0.0    # body turned with feet fixed (-1..1, + = right), last sent
        self.roll = 0.0   # body tilted (-1..1, + = toward its right), last sent
        self.back = 0.0   # torso back (0..1) or forward (negative), last sent
        self.height = 0.0  # body higher or lower (-1..1), last sent
        self.nose = 0.0   # nose up or down from the emotion (-1..1), last sent
        self.layers = {}  # layer -> (values, end or None), see LAYER_ORDER
        self._expiring = set()
        self.idle_since = time.time()   # end of the last movement (its echo in the mic, see rocky_voice)
        self.nod_until = 0.0   # end of the fade of the last listening nod or breath in
        self.flourish_until = 0.0   # end of the current breath in or laugh (see _flourish)
        self.working = False
        self.stepping = False   # walking or turning (a STEPS action running or queued)

        self.pointed_this_reply = False
        # cancel_moves() while the thread prepares a movement already taken
        # from the queue (waiting for the leg to come back...): it still
        # started after the "stop" (a 0.6 s turn after "Stop.").
        self._cancel_seq = 0
        self._item_seq = 0
        threading.Thread(target=self._worker, daemon=True).start()

    # -------------------------------------------------------------- inputs

    def handle_tag(self, name, value):
        """Tag sent by the LLM. Returns True if it is a valid action."""
        value = value.strip().lower()
        if name == "emote":
            if value not in EMOTES or self.pointed_this_reply:
                return False
            self.pointed_this_reply = True   # one gesture per reply
            self.queue.put(("emote", EMOTES[value]))
            return True
        # [point: <thing>]: the thing is located on the image for a fine aim;
        # left/center/right are still accepted.
        is_thing = name == "point" and value not in DIRECTIONS and 1 < len(value) <= 60 and self.locate
        if value not in DIRECTIONS and not is_thing:
            return False
        if name == "point":
            if self.pointed_this_reply or (not self.point_asked and (
                    self.clock() - self.last_point < self.point_cooldown
                    or self.replies_since_point < self.point_every)):
                return False
            self.pointed_this_reply = True
            self.replies_since_point = 0
            self.last_point = self.clock()
            self.queue.put(("point", value))
            return True
        if name == "look" and value != "center":
            self.move("look", value)
            return True
        return False

    def point_at(self, x, y, label="the thing shown"):
        """Points right away at what is at (x, y) in the image (0..1), already
        located (you asked it to show: the gesture starts before its reply).
        Counts as THE gesture of the reply."""
        if self.pointed_this_reply:
            return False
        self.pointed_this_reply = True
        self.replies_since_point = 0
        self.last_point = self.clock()
        self.queue.put(("point", (label, x, y)))
        return True

    def ask_point(self):
        """You ask it to point (see rocky_moves.wants_point): no gesture
        frequency limit for this reply."""
        self.point_asked = True

    def end_reply(self):
        """The reply is over (audio played): lower the leg."""
        self.replies_since_point += 1
        self.pointed_this_reply = False
        self.point_asked = False
        self.queue.put(("release", None))

    def look_and_wait(self, direction):
        """Turn to look elsewhere, blocking (observation sweep: wait to be
        steady before looking at the new scene)."""
        done = threading.Event()
        self.move("look", direction)
        self.queue.put(("signal", done))
        done.wait(timeout=10)

    def move(self, action, value):
        """Behavior movement: ("walk", seconds), ("turn", (direction,
        seconds)) or ("tilt", 0..1). Non blocking."""
        if action in STEPS:
            self.stepping = True
        self.queue.put((action, value))

    def cancel_moves(self):
        """Drops the pending movements and stops the current one (gestures
        and the leg release stay queued)."""
        kept = []
        while True:
            try:
                item = self.queue.get_nowait()
            except queue.Empty:
                break
            if item[0] not in ("walk", "dash", "turn", "wait", "look"):
                kept.append(item)
        for item in kept:
            self.queue.put(item)
        if not self.working:
            self.stepping = False
        self._cancel_seq += 1   # movement already taken from the queue but not started: cancelled too
        self.link.abort()

    def wait_idle(self, timeout=20):
        """Waits for the queued movements to finish (and settle)."""
        done = threading.Event()
        self.queue.put(("signal", done))
        done.wait(timeout=timeout)

    def marker(self):
        """Event set when the body queue reaches this point: what was asked
        before is done, what follows starts (prank: the dash starts)."""
        reached = threading.Event()
        self.queue.put(("signal", reached))
        return reached

    def close(self):
        done = threading.Event()
        self.queue.put(("release", None))
        self.queue.put(("signal", done))
        done.wait(timeout=3)
        self.link.close()

    # -------------------------------------------------------------- worker

    def busy(self):
        """A movement running or pending (the nose does not move over it)."""
        return self.working or self.pointing or not self.queue.empty()

    def posed(self):
        """A rocky_look overlay is active (nose up, body turned, tilted, leaning back)."""
        return self.tilt > 0.05 or any(abs(getattr(self, k)) > 0.02 for k in POSE_KEYS[1:])

    def forget_pose(self):
        """The robot levels everything when leaving autonomous mode: forget the pose."""
        for k in POSE_KEYS:
            setattr(self, k, 0.0)
        self.layers = {}

    # ---- posture layers (see LAYER_ORDER) ----

    def set_layer(self, name, values=None, seconds=None, merge=False):
        """Layer `name` asks for these axes (POSE_KEYS -> value) for `seconds`
        (None: until further notice); values None = remove it. merge: add
        these axes to those the layer already asks for. Non blocking."""
        until = time.time() + seconds if seconds else None
        self.queue.put(("layer", (name, values, until, merge)))

    def clear_layers(self, keep_tilt=True):
        """Everything level before walking or turning, except the nose raised
        to see a standing human (keep_tilt): otherwise on every "back up" or
        "turn right" it lowered its nose and raised it again (7 times in
        1 min 30)."""
        self.queue.put(("layers_clear", keep_tilt))

    def layer(self, name):
        """Axes asked for by this layer (dict, empty if none)."""
        entry = self.layers.get(name)
        return dict(entry[0]) if entry else {}

    def expire(self, now=None):
        """Removes the layers whose time is up (called regularly)."""
        now = time.time() if now is None else now
        for name, (_, until) in list(self.layers.items()):
            if until is not None and now > until and name not in self._expiring:
                self._expiring.add(name)
                self.queue.put(("layer", (name, None, None, False)))

    def effective(self):
        """Resulting posture: for each axis, the highest priority layer that sets it."""
        out = {}
        for k in POSE_KEYS:
            out[k] = next((self.layers[n][0][k] for n in LAYER_ORDER if n in self.layers and k in self.layers[n][0]),
                          0.0)
        return out

    def _flourish(self, cmd, seconds, **fields):
        """Small body movement played by the robot alone (breath in, laugh...):
        not over a movement or gesture; the next gestures wait for its end."""
        now = time.time()
        # another one still running: the robot would restart it from zero (jerk)
        if self.link.dry_run or not self.link.autonomous or self.busy() or now < self.flourish_until:
            return False
        self.link.send(cmd, quiet=True, **fields)
        self.flourish_until = now + seconds
        self.nod_until = max(self.nod_until, now + seconds)
        return True

    def inhale(self):
        """About to speak: a breath in (the body rises a little, see control_modes.inhale)."""
        return self._flourish("rocky_inhale", INHALE_S)

    def perk(self):
        """You call it: attention perk, a short quick breath in."""
        return self._flourish("rocky_inhale", PERK_S, rise=0.15, fall=0.7, amp=1.3)

    def laugh(self):
        """It laughs with you: small body bounces (see control_modes.laugh)."""
        return self._flourish("rocky_laugh", LAUGH_S)

    def _level(self):
        """Nose level and body straight before a gesture or emote: otherwise
        the robot is not "neutral" and refuses them (main.py, is_neutral)."""
        if self.posed():
            self.link.look_tilt(**{k: 0.0 for k in POSE_KEYS})
            self.forget_pose()
            time.sleep(0.8)
        self.layers = {}   # posture reactions will ask again if needed
        time.sleep(max(0.0, self.nod_until - time.time()))   # end of a listening nod or breath in

    def _worker(self):
        while True:
            action, value = self.queue.get()
            self._item_seq = self._cancel_seq
            self.working = True
            try:
                if action == "point":
                    self._point(value)
                elif action == "look":
                    self._look(value)
                elif action == "release":
                    if self.pointing:
                        self._release(hold=True)   # end of reply: the gesture completes
                        time.sleep(1.0)            # the leg comes back, then the posture resumes
                        self._apply()
                elif action == "walk":
                    self._walk(value)
                elif action == "dash":
                    self._walk(value, DASH_SPEED)
                elif action == "turn":
                    self._turn(*value)
                elif action in ("tilt", "yaw"):   # nose up, body turned (behaviors, gaze)
                    self._set_layer("gaze", {action: value}, None, True)
                elif action == "pose":
                    self._set_layer("gaze", value, None, True)
                elif action == "layer":
                    self._set_layer(*value)
                elif action == "layers_clear":
                    self._clear_layers(value)
                elif action == "wiggle":
                    self._wiggle()
                elif action == "rhythm":
                    self._rhythm(value)
                elif action == "listen_nod":
                    self._listen_nod()
                elif action == "wait":
                    time.sleep(value)
                elif action == "emote":
                    self._emote(value)
                elif action == "nod":
                    self._nod()
                elif action == "signal":
                    value.set()
            except Exception as e:  # noqa: BLE001 -- a body problem must not kill Rocky
                self.log(f"[body] error on {action}: {e}")
            finally:
                self.working = False
                if action in STEPS and not any(item[0] in STEPS for item in list(self.queue.queue)):
                    self.stepping = False
                if action not in ("signal", "layer") and self.queue.empty():
                    self.idle_since = time.time()

    def _ready(self, need_walk_mode):
        if not self.link.autonomous:
            self.log("[body] not in autonomous mode -- action ignored")
            return False
        # WiFi gap of a few seconds: retry before giving up (3 turns out of 9
        # were lost during one search).
        st = None
        for _ in range(STATUS_TRIES):
            st = self.link.status()
            if st is not None or self._cancelled():
                break
        if st is None:
            self.log("[body] robot unreachable -- action ignored")
            return False
        if not st.get("standing"):
            self.log("[body] robot not standing -- action ignored")
            return False
        if need_walk_mode and (st.get("mode") != "marche" or not st.get("armed", True)):
            self.log(f"[body] mode {st.get('mode')!r}, armed={st.get('armed')} -- turn ignored")
            return False
        return True

    def _point(self, direction):
        if self.pointing:
            return
        if not self._ready(need_walk_mode=False):
            return
        if not self.link.wait_still():
            self.log("[body] the robot is still moving -- gesture ignored")
            return
        elevation = 0.0
        # Image taken nose up, body turned or tilted: aim brought back to the
        # straight body (see aim_neutral), the posture it will have during
        # the gesture (_level).
        pose = {k: getattr(self, k) for k in POSE_KEYS}
        if isinstance(direction, tuple):   # already located (point_at)
            direction, px, py = direction
            x, y = aim_neutral(px, py, pose)
            elevation = point_elevation(y * 480)
        elif direction in DIRECTIONS:
            x = POINT_X[direction]
        else:
            pos = self.locate(direction) if self.locate else None
            if pos is None:
                self.log(f"[body] '{direction}' not found on the image -- no gesture")
                return
            x, y = aim_neutral(pos[0], pos[1], pose)
            elevation = point_elevation(y * 480)
        if pose.get("yaw"):
            self.log(f"[body] aim corrected for the turned body ({pose['yaw'] * YAW_DEG:+.0f} deg)")
        self._level()
        self.point_leg, side, amount = point_command(x, elevation=elevation)
        self.log(f"[body] points at {direction} (leg {self.point_leg}, {side or 'straight'} {amount:.0f} deg"
                 + (f", raised {elevation:.0f} deg)" if elevation else ")"))
        self.link.curious(True, side, amount, self.point_leg, elevation=elevation)
        self.pointing = True
        self.point_t0 = time.time()

    def _release(self, hold=False):
        """hold (end of reply): the gesture is held at least POINT_HOLD_S from
        its start. It starts after the localization, so often at the end of
        the sentence, and the leg was called back before even reaching its
        position (it seemed to point anywhere)."""
        if self.pointing:
            if hold:
                time.sleep(max(0.0, self.point_t0 + POINT_HOLD_S - time.time()))
            self.link.curious(False)
            self.pointing = False

    def _ready_to_move(self):
        if self.pointing:
            # The curious gesture holds the servo driver until it is back at
            # rest: let it finish before asking for a turn.
            self._release()
            time.sleep(1.0)
        return self._ready(need_walk_mode=True)

    def _look(self, direction):
        self._turn(direction, self.turn_seconds)

    def _cancelled(self):
        return self._item_seq != self._cancel_seq

    def _turn(self, direction, seconds):
        if self._ready_to_move() and not self._cancelled():
            self.link.turn(direction, seconds, self.turn_rate)
            time.sleep(self.settle_seconds)

    def _walk(self, seconds, speed=None):
        """seconds < 0: walk backward ("back up a little"). Cut short
        (cancel_moves): no settling wait, what follows starts at once (blue
        screen prank: it collapses as soon as it "crashes")."""
        if self._ready_to_move() and not self._cancelled():
            if self.link.walk(abs(seconds), speed or self.walk_speed, backward=seconds < 0) is not False:
                time.sleep(self.settle_seconds)


    def _emote(self, name):
        if self.pointing:
            self._release()
            time.sleep(1.0)
        if not self._ready(need_walk_mode=False):
            return
        if not self.link.wait_still():
            self.log("[body] the robot is still moving -- emote ignored")
            return
        self._level()
        self.log(f"[body] emote {name}")
        self.link.send("rocky_emote", name=name)
        time.sleep(emote_seconds(name) + 0.5)

    def _nod(self, seconds=2.0):
        """Happy body nod back and forth (your thumbs up): the "nod" dance
        step, two back and forths, then still."""
        if self.pointing:
            self._release()
            time.sleep(1.0)
        if not self._ready(need_walk_mode=False):
            return
        self._level()   # the nod would add to the raised nose
        self.log("[body] nods its body (happy)")
        self.link.send("rocky_dance", style="nod", period=0.8)
        time.sleep(seconds)
        self.link.send("rocky_dance")

    def _set_layer(self, name, values, until, merge):
        self._expiring.discard(name)
        if values is None:
            self.layers.pop(name, None)
        else:
            axes = dict(self.layers[name][0]) if merge and name in self.layers else {}
            axes.update({k: float(v) for k, v in values.items() if k in POSE_KEYS})
            self.layers[name] = (axes, until)
        self._apply()

    def _clear_layers(self, keep_tilt):
        tilt = self.layer("gaze").get("tilt") if keep_tilt else None
        self.layers = {"gaze": ({"tilt": tilt}, None)} if tilt else {}
        self._apply()

    def _apply(self):
        """Sends the resulting layer posture (see effective) if it changed.
        Leg raised: it waits (the robot does not like moving the body under a
        gesture), resumed when the leg comes back."""
        new = self.effective()
        if all(abs(new[k] - getattr(self, k)) < 0.01 for k in POSE_KEYS) or self.pointing:
            return
        # No status asked from the robot (see _ready): it ignores rocky_look
        # outside autonomous mode, and these settings must not delay a "back
        # up" queued behind them. The robot smooths the posture itself.
        if not self.link.autonomous:
            return
        self.link.look_tilt(**new)
        for k, v in new.items():
            setattr(self, k, v)
        time.sleep(POSE_SETTLE_S)

    def _wiggle(self):
        """Small victory wiggle (it found it): fast sway."""
        if self.pointing:
            self._release()
            time.sleep(1.0)
        if not self._ready(need_walk_mode=False):
            return
        self._level()
        self.log("[body] victory wiggle")
        self.link.send("rocky_dance", style="sway", period=0.8, amp=0.6)
        time.sleep(WIGGLE_S)
        self.link.send("rocky_dance")
        self.nod_until = time.time() + NOD_FADE_S

    def _rhythm(self, intervals):
        """Repeats your rhythm by tapping its foot (see autonomy.make_rhythm_emote);
        waits for the end (same duration as the robot: too fast, it slows it all)."""
        if not intervals or not self._ready(need_walk_mode=False) or not self.link.wait_still():
            return
        self._level()
        gaps = [max(0.05, min(1.5, float(g))) for g in intervals][:15]
        slow = max([1.0] + [2 * RHYTHM_TAP_MS / 1000 / g for g in gaps])
        self.log(f"[body] repeats your rhythm ({len(gaps) + 1} taps)")
        self.link.send("rocky_tap", intervals=[round(g, 3) for g in gaps])
        time.sleep(3 * RHYTHM_TAP_MS / 1000 + sum(gaps) * slow + 0.4 + 0.5)   # + ramps + margin

    def _listen_nod(self):
        """Small "yes" nod while you speak (see gaze.Gaze.nod): a nod at
        LISTEN_NOD_AMP of the dance amplitude (~2 deg), nose down first, then
        the fade brings it back to rest."""
        if self.link.dry_run or not self.link.autonomous:
            return
        self.link.send("rocky_dance", quiet=True, style="nod", period=LISTEN_NOD_S, amp=LISTEN_NOD_AMP)
        time.sleep(LISTEN_NOD_S)
        self.link.send("rocky_dance", quiet=True)
        self.nod_until = time.time() + NOD_FADE_S
