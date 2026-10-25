# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
expressions_demo.py -- Runs through Rocky's expressions for filming: the
eyes (skin "rocky", see rocky_face.py) and the matching posture
(rocky_voice.py's MOOD_POSES, read without loading the models). The order
alternates very different expressions (happy / sad, startled / squinting...),
with a neutral pause between two.

The body only moves in autonomous mode: launch the script, then give it
control with the gamepad (hold L1 + B); the demo starts after a countdown.
STOP (A) or the gamepad taken back: the body stops, the eyes finish. Rocky
(rocky_voice) must not run at the same time (it would send its own
expressions).

Usage:
    .venv-tts\\Scripts\\python expressions_demo.py               # eyes + body
    .venv-tts\\Scripts\\python expressions_demo.py --eyes-only  # the body does not move
    .venv-tts\\Scripts\\python expressions_demo.py --slow 1.5 --loop
"""
import argparse
import ast
import os
import threading
import time

from features import Features
from hexapod_link import HexapodLink
import brain_settings

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# (expression, seconds, small extra movement); alternates up/down,
# big/small, one side/the other. About 17s in total (Instagram length). No
# "focused" or "searching": they did not read well in this sequence.
SEQUENCE = (
    ("happy", 1.8, "laugh"),
    ("sad", 1.6, None),
    ("surprised", 1.2, "perk"),
    ("impatient", 1.5, None),
    ("amazed", 1.6, None),
    ("curious", 1.6, None),
    ("wary", 1.3, None),
    ("tender", 1.6, None),
    ("puzzled", 1.5, None),
    ("wink", 0.15, None),   # longer than a real wink: any shorter and it no longer reads as one
)
PAUSE_BEFORE_S = {"wink": 0.5}   # neutral pause before (otherwise --pause): makes the wink stand out
NAMES_FR = {"happy": "happy", "sad": "sad", "surprised": "surprised", "focused": "focused",
            "amazed": "amazed", "impatient": "impatient", "curious": "curious", "wary": "wary",
            "tender": "tender", "puzzled": "puzzled", "searching": "searching", "wink": "wink"}
FACE_EVERY_S = 0.3      # the eye forgets Rocky after rocky_face.STALE_S (1.5s) without an update
COUNTDOWN_S = 3


def voice_constants(*names):
    """Constants from rocky_voice.py, read from its source (importing it
    would load torch and XTTS)."""
    tree = ast.parse(open(os.path.join(SCRIPT_DIR, "rocky_voice.py"), encoding="utf-8").read())
    return {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in names}


def main():
    consts = voice_constants("MOOD_POSES")
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=brain_settings.ROBOT_WS)
    ap.add_argument("--eyes-only", action="store_true", help="the body does not move (no gamepad needed)")
    ap.add_argument("--slow", type=float, default=1.0, help="multiplies the durations (1.5 = slower)")
    ap.add_argument("--pause", type=float, default=0.3, help="neutral pause between two expressions (s)")
    ap.add_argument("--nose", type=float, default=0.0, help="nose raised 0..1 (camera higher than the robot)")
    ap.add_argument("--loop", action="store_true", help="repeats until Ctrl+C")
    args = ap.parse_args()
    moods = consts["MOOD_POSES"]
    body = not args.eyes_only

    link = HexapodLink(args.url, log=print)
    link.start_heartbeat()
    face = {"expr": None, "stop": False}
    changed = threading.Event()

    def face_loop():
        while not face["stop"]:
            link.send("rocky_face", quiet=True, state="standby", look="ahead", expr=face["expr"])
            changed.wait(FACE_EVERY_S)   # a change goes out at once (0.15s wink)
            changed.clear()

    def set_expr(name):
        face["expr"] = name
        changed.set()

    threading.Thread(target=face_loop, daemon=True).start()

    def pose(name=None):
        if body and link.autonomous:
            link.look_tilt(args.nose, **(moods.get(name) or {}))

    try:
        if body:
            print("Give control to Rocky with the gamepad: hold L1 + B (Ctrl+C to quit)")
            while not link.autonomous:
                time.sleep(0.2)
            # Resting breathing: as in Rocky, from features.txt (otherwise the
            # robot breathes and the body shakes the whole time)
            link.send("rocky_breathe", on=Features().on("breathing"))
            pose()
        total = sum(s + PAUSE_BEFORE_S.get(n, args.pause) for n, s, _ in SEQUENCE[1:]) + SEQUENCE[0][1]
        print(f"Demo of {total * args.slow:.0f}s")
        for n in range(COUNTDOWN_S, 0, -1):
            print(f"  {n}...")
            time.sleep(1.0)
        while True:
            for i, (name, seconds, extra) in enumerate(SEQUENCE):
                if i:
                    time.sleep(PAUSE_BEFORE_S.get(name, args.pause) * args.slow)
                if body and not link.autonomous:
                    print("[demo] control lost (STOP or gamepad): the body no longer moves")
                    body = False
                print(f"[demo] {NAMES_FR[name]}")
                set_expr(name)
                pose(name)
                if body and link.autonomous and extra == "laugh":
                    link.send("rocky_laugh")
                elif body and link.autonomous and extra == "perk":
                    link.send("rocky_inhale", rise=0.15, fall=0.7, amp=1.3)   # cf. rocky_body.perk
                time.sleep(seconds * args.slow)
                set_expr(None)
                pose()
            if not args.loop:
                break
            time.sleep(args.pause * args.slow)
    except KeyboardInterrupt:
        pass
    finally:
        set_expr(None)
        pose()
        time.sleep(1.0)   # the robot smooths the posture: let it settle before cutting
        face["stop"] = True
        link.close()
        print("[demo] done")


if __name__ == "__main__":
    main()
