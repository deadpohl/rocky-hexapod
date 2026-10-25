# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
rocky_calib.py -- Checks Rocky's movements one by one from the keyboard,
WITHOUT the LLM: walking direction, turning direction, angle of one turn step,
nose raised, aimed curious gesture. Do this before the first try of
rocky_voice.py with --robot (and without rocky_voice.py running at the same
time).

The robot must be standing and in autonomous mode: start this script, then
hold L1 + B on the gamepad (the robot refuses without this script's
heartbeat). A = STOP, any other button takes control back, as with Rocky.

Without --robot: dry run, the commands are only printed.

Keys:
    z  walk forward (--walk-seconds)   t / y  turn left / right (--turn-seconds)
    T  4 left turns in a row (to measure the angle of one step: total / 4)
    m  AUTO MEASUREMENT of the angle of one step with the camera (it turns a full circle in place)
    n  nose raised / flat              g / d  point left / right (3s)
    q  quit
(z, g, d: keys of a French AZERTY layout; g = gauche = left, d = droite = right.)

Auto measurement (m): it turns left step by step until it sees the starting
image again; number of steps for a full turn -> angle of one step, without
needing the camera's field of view. Also gives the real turning direction
and an estimate of the horizontal field of view. Images and result:
logs/calib/. Robot on the floor, free space around it, room lit and not too
uniform (a bare wall all around prevents recognizing the start).

To check, and where to fix it:
- "z" must go FORWARD: otherwise FORWARD_SIGN = -1.0 in hexapod_link.py
- "t" must turn LEFT (seen from behind the robot): otherwise TURN_SIGN = -1.0
- angle of one step: a step must be smaller than the camera's field of view
  (otherwise it may "skip" you while looking for you): adjust --turn-seconds
- "g" must point LEFT: otherwise fix it in curious_aim.py
"""
import argparse
import json
import os
import time

import cv2
import numpy as np

from hexapod_link import HexapodLink
import brain_settings

ROBOT_WS = brain_settings.ROBOT_WS
ROBOT_CAMERA = f"{brain_settings.ROBOT_CAMERA}?fps=10"
CALIB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "calib")
SETTLE_S = 1.5        # after a step: robot still and fresh image
MIN_LOOP_STEPS = 4    # a full turn takes at least this many steps
LOOP_RESPONSE = 0.25  # phase correlation confidence for "sees the start again"
AWAY_RESPONSE = 0.12  # ... and below this: "no longer sees the start"


def _gray(frame, width=320):
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    h = int(g.shape[0] * width / g.shape[1])
    return np.float32(cv2.resize(g, (width, h), interpolation=cv2.INTER_AREA))


def shift(a, b):
    """Horizontal shift (pixels, 320-wide image) of b relative to a, and
    confidence (0..1): phase correlation, suited to a pure rotation in place
    (the scene slides sideways)."""
    win = cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F)
    (dx, _), response = cv2.phaseCorrelate(a, b, win)
    return dx, response


def feature_shift(a, b):
    """Horizontal shift of b relative to a from feature points (ORB): works
    with little overlap between the two images, where phase correlation gets
    it wrong (turn step > ~half the field of view). None if too few matching
    points."""
    orb = cv2.ORB_create(800)
    ka, da = orb.detectAndCompute(np.uint8(a), None)
    kb, db = orb.detectAndCompute(np.uint8(b), None)
    if da is None or db is None:
        return None
    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(da, db)
    d = np.array([[kb[m.trainIdx].pt[0] - ka[m.queryIdx].pt[0], kb[m.trainIdx].pt[1] - ka[m.queryIdx].pt[1]]
                  for m in matches])
    if len(d) < 8:
        return None
    med = np.median(d, axis=0)
    inliers = d[np.all(np.abs(d - med) < [6.0, 4.0], axis=1)]   # pure rotation: all shifted the same
    return float(np.median(inliers[:, 0])) if len(inliers) >= 8 else None


def analyse_turn(frames, width=320):
    """Images taken after each step (frames[0] = start) -> measurement.
    The full turn closes at step k where the image looks most like the start
    (phase correlation); the remaining shift from the start, as a fraction of
    one step's shift (ORB points), refines the number of steps per turn."""
    g = [_gray(f, width) for f in frames]
    steps = [s for s in (feature_shift(g[i], g[i + 1]) for i in range(len(g) - 1)) if s is not None]
    px_per_step = float(np.median(steps)) if steps else 0.0
    back = [(k, *shift(g[0], g[k])) for k in range(1, len(g))]
    # Coming back to the start only counts after moving away from it (small
    # steps: the first images still overlap the start).
    away = next((i for i, (k, _, r) in enumerate(back) if r < AWAY_RESPONSE and k >= MIN_LOOP_STEPS // 2), None)
    best = max(back[away + 1:], key=lambda x: x[2], default=None) if away is not None else None
    # Image content shifted to the right = turning left
    result = {"pas": len(frames) - 1, "decalage_px_par_pas": round(px_per_step, 1),
              "sens": "gauche" if px_per_step > 0 else "droite" if px_per_step < 0 else "?"}
    if best and best[2] >= LOOP_RESPONSE:
        k, dx0, resp = best
        # At step k, if it already went past the start, the content is
        # shifted in the turning direction (dx0 same sign as a step): turn < k.
        loop = k - dx0 / px_per_step if px_per_step else float(k)
        deg = 360.0 / loop
        result.update(tour_en_pas=round(loop, 2), degres_par_pas=round(deg, 1), confiance=round(resp, 2))
        if px_per_step:
            result["champ_horizontal_deg"] = round(abs(deg * width / px_per_step), 1)
    return result


def measure_turn(link, camera, args, log=print):
    """Turns left step by step until it sees the start again (or --max-steps)."""
    out = os.path.join(CALIB_DIR, time.strftime("%Y%m%d-%H%M%S") + "_rotation")
    os.makedirs(out, exist_ok=True)
    time.sleep(SETTLE_S)
    frames = [camera.latest()]
    if frames[0] is None:
        log("[mesure] no fresh image from the robot camera -- measurement cancelled")
        return None
    g0 = _gray(frames[0])
    away = False
    prev = 0.0
    for k in range(1, args.max_steps + 1):
        if not link.turn("left", args.turn_seconds, args.turn_rate):
            log("[mesure] interrupted (STOP or control taken back)")
            break
        link.wait_still()
        time.sleep(SETTLE_S)
        frame = camera.latest()
        if frame is None:
            log("[mesure] image lost (WiFi?) -- measurement interrupted")
            break
        frames.append(frame)
        cv2.imwrite(os.path.join(out, f"{k:03d}.jpg"), frames[-1])
        dx, resp = shift(g0, _gray(frames[-1]))
        log(f"[mesure] step {k}: similarity to the start {resp:.2f}")
        away = away or resp < AWAY_RESPONSE
        if away and k >= MIN_LOOP_STEPS and resp >= LOOP_RESPONSE * 1.5:
            # Back at the start: one more step to bracket the best match
            if link.turn("left", args.turn_seconds, args.turn_rate):
                link.wait_still()
                time.sleep(SETTLE_S)
                last = camera.latest()
                if last is not None:
                    frames.append(last)
            break
        # Similarity peak already passed: the start is bracketed (with a wide
        # angle lens and the robot drifting while turning, the peak was only
        # 0.33 and it did 22 steps instead of 18).
        if away and k > MIN_LOOP_STEPS and prev >= LOOP_RESPONSE and resp < prev:
            break
        prev = resp
    cv2.imwrite(os.path.join(out, "000.jpg"), frames[0])
    result = analyse_turn(frames)
    result.update(turn_seconds=args.turn_seconds, turn_rate=args.turn_rate)
    if "degres_par_pas" in result:
        d = result["degres_par_pas"]
        result["conseil"] = (f"--turn-seconds {args.turn_seconds * 45 / d:.2f} for ~45 degrees per step "
                             "(approximate: the robot accelerates at the start of a step)")
    with open(os.path.join(out, "resultat.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    log(f"[mesure] {json.dumps(result, ensure_ascii=False)}")
    log(f"[mesure] images: {out}")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--robot", nargs="?", const=ROBOT_WS, default=None,
                    help=f"REALLY sends the movements (default {ROBOT_WS})")
    ap.add_argument("--walk-seconds", type=float, default=1.0)
    ap.add_argument("--walk-speed", type=float, default=0.4)
    ap.add_argument("--turn-seconds", type=float, default=0.6)
    ap.add_argument("--turn-rate", type=float, default=0.8)   # same as Rocky (rocky_body.py)
    ap.add_argument("--tilt", type=float, default=0.6)
    ap.add_argument("--point-amount", type=float, default=20.0)
    ap.add_argument("--camera", default=ROBOT_CAMERA, help="robot camera stream (auto measurement, m)")
    ap.add_argument("--max-steps", type=int, default=50, help="auto measurement: maximum steps before giving up")
    args = ap.parse_args()

    import msvcrt   # Windows, keyboard
    link = HexapodLink(args.robot)
    link.start_heartbeat()
    print(__doc__.split("Keys:")[1].split("To check")[0])
    if not link.dry_run:
        print("Waiting for autonomous mode (hold L1 + B on the gamepad)...")
        while not link.autonomous:
            time.sleep(0.2)
        print("Autonomous mode: your turn.")
    tilted = False
    try:
        while True:
            key = msvcrt.getwch()
            if not link.autonomous:
                print("(not in autonomous mode -- hold L1 + B)")
                continue
            if key == "q":
                break
            if key == "z":
                link.walk(args.walk_seconds, args.walk_speed)
            elif key in ("t", "y"):
                link.turn("left" if key == "t" else "right", args.turn_seconds, args.turn_rate)
            elif key == "T":
                for _ in range(4):
                    if not link.turn("left", args.turn_seconds, args.turn_rate):
                        break
                    time.sleep(1.0)
            elif key == "m":
                if link.dry_run:
                    print("(auto measurement: only with --robot)")
                    continue
                from camera import Camera
                cam = Camera(args.camera)
                try:
                    measure_turn(link, cam, args)
                finally:
                    cam.close()
            elif key == "n":
                tilted = not tilted
                print(f"[body] nose {'raised' if tilted else 'flat'}")
                link.look_tilt(args.tilt if tilted else 0.0)
            elif key in ("g", "d"):
                if tilted:
                    print("(the gesture is refused with the nose raised: 'n' first)")
                    continue
                direction = "left" if key == "g" else "right"
                print(f"[body] pointing {direction} for 3s")
                link.curious(True, direction, args.point_amount)
                time.sleep(3.0)
                link.curious(False)
    except KeyboardInterrupt:
        pass
    finally:
        if tilted:
            link.look_tilt(0.0)
        link.close()


if __name__ == "__main__":
    main()
