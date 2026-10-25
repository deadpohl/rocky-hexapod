# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
rocky_face.py -- State of Rocky (PC brain) for the eye: listening, thinking,
speaking (with its voice level). Written by server.py (WebSocket command
"rocky_face", sent by rocky/rocky_voice.py ~15x/s while speaking), read by
display/skins.py on every frame (see HalBehavior.set_rocky).

Same JSON file approach as eye_look.py, but in RAM (/dev/shm) when it
exists: 15 writes/s would wear out the SD card. Atomic write (temp file +
rename): the screen never reads a half-written file.
"""
import json
import os
import time

STATES = ("standby", "listening", "thinking", "speaking")
FACE_PATH = ("/dev/shm/hexapod_rocky_face.json" if os.path.isdir("/dev/shm")
             else os.path.join(os.path.dirname(os.path.abspath(__file__)), ".rocky_face.json"))
STALE_S = 1.5   # no news from the PC -> the eye resumes its normal behavior


def _look(look):
    """[x, y] in the camera image (0..1, 0,0 = top left), "ahead" (Rocky
    awake, nothing specific: calm look ahead, no random glances) or None
    (not awake: normal behavior)."""
    if look == "ahead":
        return look
    try:
        x, y = (max(0.0, min(1.0, float(v))) for v in look)
        return [x, y]
    except (TypeError, ValueError):
        return None


# See display/skins.py _TwinEyesRenderer.EXPRESSIONS (shapes); Rocky picks
# them based on its words and what is happening (rocky_voice, express).
EXPRESSIONS = ("happy", "surprised", "curious", "amazed", "focused", "searching", "puzzled", "sad", "impatient",
               "wink", "wary", "tender", "closed",
               "dj",                      # music: eyes as an equalizer
               )


def _beat(beat):
    """[beat duration (s), phase 0..1 at send time] or None."""
    try:
        period, phase = (float(v) for v in beat)
    except (TypeError, ValueError):
        return None
    return [period, phase % 1.0] if 0.25 <= period <= 2.0 else None


def write_face(state, level=0.0, look=None, expr=None, beat=None, blink=None):
    """look: what Rocky is looking at in its camera image (a face, the
    thing it points at or searches for), so the eye looks there too.
    expr: expression of the moment ("happy": thumbs up, found something;
    "surprised": sudden noise), for the "rocky" skin.
    beat: the tempo of the music it is dancing to (the eyes pulse on the
    beat).
    blink: counter, changes on every pause in its voice: the eye blinks
    (like a human at the end of a sentence)."""
    if state not in STATES:
        return
    tmp = FACE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"state": state, "level": max(0.0, min(1.0, float(level))), "look": _look(look),
                   "expr": expr if expr in EXPRESSIONS else None, "beat": _beat(beat),
                   "blink": blink if isinstance(blink, int) else None, "ts": time.time()}, f)
    os.replace(tmp, FACE_PATH)


def read_face():
    """(state, level, look, expr, beat, blink); state None if absent or
    stale, look None if Rocky is not looking at anything specific, expr
    None with no expression, beat (beat duration, phase at time ts, ts) or
    None, blink the blink counter (or None)."""
    try:
        with open(FACE_PATH) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None, 0.0, None, None, None, None
    if time.time() - d.get("ts", 0) > STALE_S:
        return None, 0.0, None, None, None, None
    look, beat = d.get("look"), d.get("beat")
    return (d.get("state"), d.get("level", 0.0), tuple(look) if isinstance(look, list) else look,
            d.get("expr"), (beat[0], beat[1], d["ts"]) if beat else None, d.get("blink"))
