# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
gaze.py -- Where Rocky looks, for the robot's eye and its nose.

- The eye (see rocky_face.py on the robot side): the thing it is pointing at
  or just found, for THING_S, otherwise the largest face in the image,
  otherwise "ahead" (calm, straight ahead). Not awake: None, the eye keeps
  its normal behavior (random glances). This avoids erratic eye movements in
  autonomous mode.
- The nose: a face right at the top of the image (UP_HITS times in a row)
  means a standing human whose lower body only is visible: it raises its
  nose (PERSON_TILT) to see them fully (a human standing on one foot was
  otherwise called sitting). It lowers the nose again when the face moves
  down in the image or has not been seen for NO_FACE_S. Never during a move,
  a gesture or a dance.

More lively behaviors (each one gated separately, see features.py):
- thoughtful look: while it searches for an answer, the eyes drift up to one
  side, then come back to you when it speaks (think);
- personal space: your face gets close to the camera, it leans its torso
  back, then returns; if you stay close, it gets used to it after
  SPACE_HOLD_MAX_S (space);
- imitation: you tilt your head, it tilts its body the same way (mirrored),
  a bit later and smaller (mirror);
- leaving the frame: your face disappears past an edge, it turns that way to
  find you again (gone);
- shared attention: you turn your head toward something, its eyes then its
  body go the same way (attend);
- you call it: its body turns to you right away, without waiting (perk).

Pure logic (clock and faces are passed in); the thread that drives it is in
rocky_voice.py (gaze_loop).
"""
import math
import random
THING_S = 6.0          # the pointed-at or found thing is looked at for this long
EVERY_S = 0.25         # faces looked for 4 times a second (detection only, ~10 ms)
PERSON_TILT = 0.8      # nose raised to see a standing human (~14 deg out of 17)
UP_Y = 0.22            # face center above this (fraction of height): raises the nose
DOWN_Y = 0.70          # below this, with the nose raised: lowers it
UP_HITS = 2
NO_FACE_S = 20.0
# Body follow: feet fixed, the body turns toward your face. 1 = the robot's
# max yaw (15 deg); the camera turns with it, so the face comes back toward
# the center.
YAW_RANGE_DEG = 15.0
YAW_MAX = 0.8          # 12 deg at most
YAW_DEADZONE_DEG = 6.0
YAW_GAIN = 0.6         # fraction of the offset corrected each time (no oscillation)
YAW_EVERY_S = 1.0
YAW_RETURN_S = 15.0    # nothing to look at for this long: body straightens
HFOV_DEG = 113.0
# It listens with its body: a small nod when you pause while speaking, like
# someone following along. At most one every NOD_EVERY_S, and only if you
# have been talking for NOD_MIN_TALK_S.
NOD_PAUSE_S = 0.3
NOD_MIN_TALK_S = 1.5
NOD_EVERY_S = 4.0
# Thoughtful look: after THINK_DELAY_S of thinking (no back-and-forth for an
# immediate answer), upward, to a side picked at random each time.
THINK_DELAY_S = 0.3
THINK_X = 0.32         # offset from the center of the image
THINK_Y = 0.12
# Personal space. Face width (fraction of the image, wide angle lens):
# ~0.08 at 1 m (see rocky_moves.CLOSE_FACE_PX), ~0.26 at 30 cm.
CLOSE_W = 0.25         # wider than this: too close, it backs away
RELAX_W = 0.18         # narrower than this (~45 cm): it can back away again next time
SPACE_RETURN_S = 1.5   # not too close for this long: it comes back
SPACE_HOLD_MAX_S = 8.0  # you stay close: it gets used to it and comes back anyway
# Imitation of your tilted head (angle of the eye line in the image)
MIRROR_MIN_DEG = 10.0  # head tilted less than this: nothing
MIRROR_GAIN = 0.5      # it tilts half as much as you...
MIRROR_MAX_DEG = 8.0   # ... and at most this much (control_modes.LEAN_ROLL_MAX_DEG)
MIRROR_HOLD_S = 0.8    # tilted for this long: it imitates (a bit later)
MIRROR_STRAIGHT_S = 1.0  # head straight (or no more face) for this long: it straightens up
MIRROR_STEP_DEG = 1.5  # smaller change than this: nothing is sent
MIRROR_SMOOTH = 0.5    # smoothing of the measurement (every frame, 4 per second)
# Leaving the frame: face last seen less than EDGE_X from an edge and gone
# for GONE_S: it turns that way (at most every FOLLOW_EVERY_S).
EDGE_X = 0.15
GONE_S = 1.0
FOLLOW_EVERY_S = 20.0
# Shared attention: your head rotation = the nose's offset from the midpoint
# of the eyes, in eye-to-eye distances (~0 face-on, ~0.5 at three-quarters).
SHARE_MIN_EYES_PX = 10  # eyes closer than this (face far away): measurement too noisy
SHARE_TURN = 0.35      # head turned beyond this...
SHARE_HOLD_S = 1.2     # ... for this long: it looks the same way
SHARE_BODY_S = 0.8     # then its body follows
SHARE_MAX_S = 6.0      # at most this long, then it looks at you again
SHARE_END_S = 0.6      # you have not looked that way for this long: over
SHARE_EVERY_S = 10.0
SHARE_LOOK_X = 0.4     # its eyes: toward the edge of the image on that side
SHARE_LOOK_Y = 0.4
PERK_S = 1.5           # you call it: the body turns to you without waiting, the full offset at once


def face_center(box, width, height):
    """Box x,y,w,h in pixels -> center (x, y) between 0 and 1."""
    x, y, w, h = box
    return (x + w / 2) / width, (y + h / 2) / height


def eye_roll(eye_a, eye_b):
    """Head tilt from the two eyes (x, y points in the image, in any order):
    degrees, + = head tilted toward the right of the image (right eye
    lower)."""
    (x0, y0), (x1, y1) = sorted((tuple(eye_a), tuple(eye_b)))
    return math.degrees(math.atan2(y1 - y0, x1 - x0))


def head_turn(eyes, nose, box=None, width=None):
    """Head rotation: the nose's offset from the midpoint of the eyes, in
    eye-to-eye distances; + = you are looking toward the right of the image.
    None if the face is too small or cut off by the edge of the image (box,
    width): the measurement is worthless there (checked against the
    robot's images)."""
    (xa, ya), (xb, yb) = eyes
    d = math.hypot(xb - xa, yb - ya)
    if d < SHARE_MIN_EYES_PX or (box and width and (box[0] <= 2 or box[0] + box[2] >= width - 2)):
        return None
    return (nose[0] - (xa + xb) / 2) / d


class Gaze:
    def __init__(self):
        self.thing = None
        self.t_thing = -THING_S
        self.t_face = -NO_FACE_S
        self.t_target = -YAW_RETURN_S
        self.t_yaw = -YAW_EVERY_S
        self.t_nod = -NOD_EVERY_S
        self.up_hits = 0
        self.t_think = None     # start of the current thinking
        self.think_side = 1
        self.t_back = self.t_close = 0.0
        self.space_armed = True
        self.roll = None        # your head tilt, smoothed (its own tilt is derived from this)
        self.t_roll = None      # how long your head has been tilted
        self.t_straight = 0.0   # last time your head was tilted (or seen tilted)
        self.edge = None        # (side, time): face seen near an edge
        self.t_follow = -FOLLOW_EVERY_S
        self.turn = (0, 0.0)    # (side -1/0/1, since when) of your head
        self.share = None       # (side, start): it looks where you look
        self.t_share = -SHARE_EVERY_S
        self.t_perk = -PERK_S

    def perk(self, now):
        """You just called it (see yaw)."""
        self.t_perk = now

    def attend(self, now, turn, free):
        """Shared attention. turn: head_turn() of your face, or None.
        Returns the side (-1 left, 1 right) when it starts looking with
        you, otherwise None."""
        side = 0 if turn is None else (1 if turn > SHARE_TURN else -1 if turn < -SHARE_TURN else 0)
        if side != self.turn[0]:
            self.turn = (side, now)
        if self.share:
            if (self.turn[0] != self.share[0] and now - self.turn[1] > SHARE_END_S) \
                    or now - self.share[1] > SHARE_MAX_S or not free:
                self.share, self.t_share = None, now
            return None
        if free and side and now - self.turn[1] >= SHARE_HOLD_S and now - self.t_share > SHARE_EVERY_S:
            self.share = (side, now)
            return side
        return None

    def nod(self, now, talking, t_start, t_voice):
        """Nod now? talking: you are speaking (VAD); t_start: when you
        started talking; t_voice: your last syllable."""
        if not talking or now - t_voice < NOD_PAUSE_S or now - self.t_nod < NOD_EVERY_S:
            return False
        if t_voice - max(t_start, self.t_nod) < NOD_MIN_TALK_S:
            return False   # not talked enough yet (since the start or the last nod)
        self.t_nod = now
        return True

    def show(self, x, y, now):
        """It is pointing at or just found something at (x, y) of the image."""
        self.thing, self.t_thing = (x, y), now

    def look(self, now, awake, face):
        """What the eye looks at: (x, y), "ahead" or None."""
        if not awake:
            return None
        if self.thing and now - self.t_thing < THING_S:
            return self.thing
        if self.share:
            return 0.5 + self.share[0] * SHARE_LOOK_X, SHARE_LOOK_Y
        return face or "ahead"

    def tilt(self, now, tilt, face, free):
        """New nose tilt to request, or None. tilt: the current one; face:
        the face center or None; free: no move in progress."""
        if face:
            self.t_face = now
        if not free:
            self.up_hits = 0
            return None
        if tilt < PERSON_TILT - 0.05:
            self.up_hits = self.up_hits + 1 if face and face[1] < UP_Y else 0
            if self.up_hits >= UP_HITS:
                self.up_hits = 0
                return PERSON_TILT
            return None
        if (face and face[1] > DOWN_Y) or now - self.t_face > NO_FACE_S:
            return 0.0
        return None

    def yaw(self, now, yaw, face, free):
        """New body yaw (-1..1) to request, or None: toward the face (seen
        live; a pointed-at thing's position comes from an older frame, the
        body would chase it to the limit); body straightens when no one
        has been there for YAW_RETURN_S."""
        target = face
        if target or self.share:
            self.t_target = now
        perked = now - self.t_perk < PERK_S
        if not free or (now - self.t_yaw < YAW_EVERY_S and not perked):
            return None
        if self.share and now - self.share[1] >= SHARE_BODY_S:
            new = self.share[0] * YAW_MAX   # it looks with you: the body follows its eyes
        elif self.share:
            return None
        elif target:
            off = (target[0] - 0.5) * HFOV_DEG
            if abs(off) < YAW_DEADZONE_DEG:
                return None
            gain = 1.0 if perked else YAW_GAIN   # called: the full offset at once, one time
            if perked:
                self.t_perk = -PERK_S
            new = round(max(-YAW_MAX, min(YAW_MAX, yaw + gain * off / YAW_RANGE_DEG)), 2)
        elif abs(yaw) > 0.02 and now - self.t_target > YAW_RETURN_S:
            new = 0.0
        else:
            return None
        if abs(new - yaw) < 0.03:
            return None
        self.t_yaw = now
        return new

    def think(self, now, thinking):
        """Where its eyes go while it searches for an answer: (x, y), or
        None (not thinking, or for less than THINK_DELAY_S)."""
        if not thinking:
            self.t_think = None
            return None
        if self.t_think is None:
            self.t_think = now
            self.think_side = random.choice((-1, 1))
        if now - self.t_think < THINK_DELAY_S:
            return None
        return 0.5 + self.think_side * THINK_X, THINK_Y

    def space(self, now, back, face_w, free):
        """Backward torso lean (0..1) to request, or None. back: the
        current one; face_w: face width (fraction of the image) or None."""
        close = face_w is not None and face_w > CLOSE_W
        if face_w is None or face_w < RELAX_W:
            self.space_armed = True
        if back > 0.02:
            if close:
                self.t_close = now
            if now - self.t_back > SPACE_HOLD_MAX_S or now - self.t_close > SPACE_RETURN_S:
                return 0.0
            return None
        if close and free and self.space_armed:
            self.space_armed = False   # once, until you move away
            self.t_back = self.t_close = now
            return 1.0
        return None

    def mirror(self, now, lean, roll, free):
        """Body tilt to request (degrees, + = toward its right, which is
        the right of the image), or None. roll: your head tilt in the
        image (eye_roll) or None; lean: its current tilt. The camera tilts
        with it: your true tilt is the measurement plus its own."""
        if roll is None:
            self.t_roll = None
            if self.roll is not None and now - self.t_straight > MIRROR_STRAIGHT_S:
                self.roll = None
        else:
            true = roll + lean
            self.roll = true if self.roll is None else self.roll + MIRROR_SMOOTH * (true - self.roll)
            if abs(self.roll) >= MIRROR_MIN_DEG:
                self.t_straight = now
                self.t_roll = self.t_roll if self.t_roll is not None else now
            else:
                self.t_roll = None
        if not free:
            return None
        if self.t_roll is not None and now - self.t_roll >= MIRROR_HOLD_S:
            want = max(-MIRROR_MAX_DEG, min(MIRROR_MAX_DEG, MIRROR_GAIN * self.roll))
        elif now - self.t_straight > MIRROR_STRAIGHT_S:
            want = 0.0
        else:
            return None
        return round(want, 1) if abs(want - lean) >= MIRROR_STEP_DEG else None

    def gone(self, now, face, free):
        """Your face left through an edge: "left"/"right" (the side to
        turn to), only once; otherwise None. What is seen during a move
        does not count (it is turning, not you leaving)."""
        if not free:
            self.edge = None
            return None
        if face:
            side = "left" if face[0] < EDGE_X else "right" if face[0] > 1 - EDGE_X else None
            self.edge = (side, now) if side else None
            return None
        if self.edge and now - self.edge[1] > GONE_S:
            side, self.edge = self.edge[0], None
            if now - self.t_follow > FOLLOW_EVERY_S:
                self.t_follow = now
                return side
        return None
