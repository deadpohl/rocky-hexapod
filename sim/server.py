# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
server.py -- backend of the 3D hexapod simulator.

Run from the repo root:  python sim/server.py
Then open http://localhost:8127  (or http://<pc_ip>:8127 from the phone).

All the computation (IK, FK, gait, limits) happens here, reusing
config.py / ik.py / gait.py / fk.py directly: the browser only draws.
"""

import json
import os
import re
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot"))

import config
from ik import solve_leg, solve_body_pose
from gait import compute_all_foot_positions_velocity
from fk import fk_all, neutral_wire_angles
import emote_core

PORT = 8127
HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
EMOTE_HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "emote.html")
EMOTES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot", "emotes")
_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,60}$")

JOINTS = ("coxa", "femur", "tibia")
SERVO_KEYS = [f"{m[4]}_{j}" for m in config.LEG_MOUNTS for j in JOINTS]


def build_meta():
    limits_wire = {}
    rest_wire = []
    for m in config.LEG_MOUNTS:
        label = m[4]
        for j in JOINTS:
            key = f"{label}_{j}"
            lo, hi = config.joint_limits(label, j)   # already absolute (final wire degrees)
            rest = {"coxa": config.REST_COXA_DEG,
                    "femur": config.REST_FEMUR_DEG,
                    "tibia": config.REST_TIBIA_DEG}[j]
            trim = config.SERVO_TRIM_DEG[key]
            limits_wire[key] = [lo, hi]
            rest_wire.append(rest + trim)
    return {
        "lengths": {"coxa": config.COXA_LENGTH, "femur": config.FEMUR_LENGTH,
                    "tibia": config.TIBIA_LENGTH},
        "legs": [{"label": m[4], "x": m[0], "z": m[1], "base_ang": m[2]}
                 for m in config.LEG_MOUNTS],
        "servo_keys": SERVO_KEYS,
        "limits_wire": limits_wire,
        "rest_wire": rest_wire,
        "body_height_default": config.BODY_HEIGHT_DEFAULT,
        "tibia_length": config.TIBIA_LENGTH,
        # Body height at which the neutral pose (femur flat, ankle -> foot ball
        # line vertical) puts the feet on the ground
        "neutral_body_height": config.TIBIA_LENGTH + config.FOOT_RADIUS_MM,
        "foot_radius": config.FOOT_RADIUS_MM,
        "rest_deg": {"coxa": config.REST_COXA_DEG,
                     "femur": config.REST_FEMUR_DEG,
                     "tibia": config.REST_TIBIA_DEG},
        "gaits": {name: {"freq": config.GAIT_FREQUENCIES[name],
                         "cycle_s": 2.0 / config.GAIT_FREQUENCIES[name]}
                  for name in config.GAIT_FREQUENCIES},
        "step_length_default": config.STEP_LENGTH_DEFAULT,
        "step_height_default": config.STEP_HEIGHT_DEFAULT,
    }


def fk_frames(frames, body_height):
    out = []
    for angles in frames:
        legs = fk_all(angles, body_height)
        out.append({"angles": [round(a, 2) for a in angles],
                    "legs": [{k: leg[k] for k in
                              ("shoulder", "coxa_end", "knee", "hook", "ball", "foot",
                               "coxa_abs_deg", "femur_abs_deg", "tibia_abs_deg")}
                             for leg in legs]})
    return out


def gait_frames(name, step_length, step_height, dir_deg, rotation, n, body_height):
    """Generate n frames of a full cycle via the real gait.py -> ik.py path.

    Routed through compute_all_foot_positions_velocity instead of the older
    compute_all_foot_positions: the old function used a straight-line stance
    trajectory (an approximation, inconsistent during rotation by up to
    29.5mm, see gait.py) and a per-leg rotation amplitude that was uniform
    instead of scaled by radius. Both bugs were already fixed on the real
    robot but never ported here, so the preview no longer matched what the
    robot actually does once rotation is involved.
    step_length/dir_deg/rotation (this tool's own parameters, normalized
    -1..1) are converted to an equivalent real body velocity (vx, vz, omega):
    v = step_length*freq/(1-swing_ratio) (the velocity that produced this
    same step amplitude under the old model), vx/vz = v projected onto
    dir_deg, omega = v*rotation/REST_REACH (the angular velocity whose leg
    at rest reach would sweep the same amplitude that `rotation` gave
    before; legs at another radius now correctly sweep more or less).
    step_max/rot_max_deg=None: raw preview, no cap (like the old function,
    which did not cap anything either): what the user sets here is
    visualized directly, not the real driving mix law."""
    from math import radians, cos, sin
    rad = radians(dir_deg)
    mx, mz = cos(rad), sin(rad)
    freq = config.GAIT_FREQUENCIES.get(name, 1.5)
    sr = config.GAIT_SWING_RATIOS.get(name, 0.5)
    v = step_length * freq / (1.0 - sr) if sr < 1.0 else 0.0
    vx, vz = v * mx, -v * mz
    omega = v * rotation / config.REST_REACH if config.REST_REACH else 0.0
    frames = []
    n_clamped = 0
    for k in range(n):
        t = k / n
        feet = compute_all_foot_positions_velocity(name, t, vx, vz, omega,
                                                    step_height, body_height=body_height,
                                                    freq=freq, step_max=None, rot_max_deg=None)
        angles, legs, frame_clamped = [], [], False
        for i in range(6):
            r = solve_leg(i, feet[i], body_height)
            angles += [round(r["coxa_deg"], 2), round(r["femur_deg"], 2),
                       round(r["tibia_deg"], 2)]
            legs.append({"joints": r["joints"], "clamped": r["clamped"],
                         "valid": r["valid"]})
            if r["clamped"] or not r["valid"]:
                frame_clamped = True
        if frame_clamped:
            n_clamped += 1
        frames.append({"angles": angles, "legs": legs})
    return {"frames": frames, "n_clamped": n_clamped,
            "cycle_s": 2.0 / config.GAIT_FREQUENCIES.get(name, 2.0)}


def _emote_path(name):
    """Safe path to emotes/<name>.json: rejects any name outside
    [A-Za-z0-9_-] (prevents directory traversal, e.g. name='../../etc/passwd')."""
    if not _NAME_RE.match(name):
        raise ValueError("invalid emote name (letters/digits/_/- only)")
    return os.path.join(EMOTES_DIR, name + ".json")


def list_emotes():
    if not os.path.isdir(EMOTES_DIR):
        return []
    return sorted(f[:-5] for f in os.listdir(EMOTES_DIR) if f.endswith(".json"))


def load_emote(name):
    with open(_emote_path(name), "r", encoding="utf-8") as f:
        return json.load(f)


def save_emote(name, emote):
    os.makedirs(EMOTES_DIR, exist_ok=True)
    kfs = emote.get("keyframes", [])
    if not kfs:
        raise ValueError("the emote needs at least one keyframe")
    for i, k in enumerate(kfs):
        angles = k.get("angles")
        if not isinstance(angles, list) or len(angles) != 18:
            raise ValueError(f"keyframe {i}: needs 18 angles")
    with open(_emote_path(name), "w", encoding="utf-8") as f:
        json.dump(emote, f, indent=2, ensure_ascii=False)


# L/R pairs by leg index (LEG_MOUNTS: L1,L2,L3,R1,R2,R3 -> 0..5).
# The pair index (0,1,2 = front/mid/rear) always equals the L index (0,1,2).
MIRROR_PAIRS = [(0, 3), (1, 4), (2, 5)]


def mirror_angles(angles18, body_height, mode, pairs=None):
    """Left/right mirror of a pose, computed in CARTESIAN SPACE (not in
    angles: base_ang/inversions would make a joint-space mirror wrong). Take
    the source foot's WORLD position (FK), reflect it across the sagittal
    plane (Z -> -Z, Z = the left/right axis), then IK on the destination leg.

    mode: 'l2r' (left onto right) | 'r2l' (right onto left) |
          'swap' (reflect: each leg takes its twin's mirrored foot).
    pairs: list of pair indices (0=front,1=mid,2=rear) to process; None =
           all 3 pairs (global behavior, "Left/right symmetry" buttons). A
           list [i] = a single pair (the editor's local arrows between the
           L/R columns, e.g. just L2<->R2)."""
    from fk import fk_leg
    feet = [fk_leg(i, angles18[i*3], angles18[i*3+1], angles18[i*3+2], body_height)["foot"]
            for i in range(6)]
    out = list(angles18)
    n_clamped = 0
    target_pairs = pairs if pairs is not None else [0, 1, 2]

    def set_leg(dst, foot):
        nonlocal n_clamped
        r = solve_leg(dst, foot, body_height)
        out[dst*3:dst*3+3] = [round(r["coxa_deg"], 2), round(r["femur_deg"], 2),
                              round(r["tibia_deg"], 2)]
        if r["clamped"] or not r["valid"]:
            n_clamped += 1

    for p in target_pairs:
        l_idx, r_idx = MIRROR_PAIRS[p]
        if mode == "swap":
            fl, fr = feet[l_idx], feet[r_idx]
            set_leg(l_idx, (fr[0], fr[1], -fr[2]))
            set_leg(r_idx, (fl[0], fl[1], -fl[2]))
        elif mode == "l2r":
            f = feet[l_idx]
            set_leg(r_idx, (f[0], f[1], -f[2]))
        else:  # r2l
            f = feet[r_idx]
            set_leg(l_idx, (f[0], f[1], -f[2]))
    return out, n_clamped


def emote_frames(emote, fps=30):
    """Sample the emote at fps frames/s over ONE cycle (same model as the
    playback in emote_core.sample: loops if emote['loop']), compute the FK of
    each frame (reuses fk_frames, same format as /gait and /fk, so no
    frontend change is needed for display/playback), and flag frames where
    an angle is out of the joint limits (like gait_frames)."""
    total_ms = emote_core.total_duration_ms(emote)
    default_bh = float(emote.get("body_height", config.BODY_HEIGHT_DEFAULT))
    if total_ms <= 0:
        n = 1
        times = [0.0]
        cycle_s = 0.5
    else:
        n = max(1, round(total_ms / 1000.0 * fps))
        dt = total_ms / n
        times = [k * dt for k in range(n)]
        cycle_s = total_ms / 1000.0

    # FK PER FRAME with THIS frame's interpolated body height (each keyframe
    # may have been captured at a different height): fk_all needs the right
    # body_height, otherwise the 3D geometry is rebuilt with a single height
    # and poses with a varying height render wrong.
    raw_frames = []
    frames = []
    n_clamped = 0
    for t in times:
        angles = emote_core.sample_auto(emote, t) or [0.0] * 18
        bh = emote_core.sample_body_height(emote, t) or default_bh
        raw_frames.append(angles)
        _, clamped_idx = emote_core.clamp_to_limits(angles)
        if clamped_idx:
            n_clamped += 1
        frames.append(fk_frames([angles], bh)[0])

    return {"frames": frames, "n_clamped": n_clamped, "cycle_s": cycle_s}


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYBULLET_SCRIPT = os.path.join(ROOT_DIR, "sim", "physics", "run_pybullet.py")
_pybullet_proc = None


def launch_pybullet(angles18, body_height):
    """Launch/relaunch the PyBullet window frozen on this pose (real physics)."""
    global _pybullet_proc
    if _pybullet_proc is not None and _pybullet_proc.poll() is None:
        _pybullet_proc.terminate()
    pose_str = " ".join(f"{a:.2f}" for a in angles18)
    _pybullet_proc = subprocess.Popen(
        [sys.executable, PYBULLET_SCRIPT, "--pose", pose_str, "--bh", str(body_height)],
        cwd=ROOT_DIR,
    )


def launch_pybullet_emote(emote, repeat=1):
    """Launch/relaunch PyBullet, replaying the emote's FULL ANIMATION in real
    physics. The emote (possibly unsaved) is written to a temp file passed to
    run_pybullet.py --emote."""
    global _pybullet_proc
    import tempfile
    if _pybullet_proc is not None and _pybullet_proc.poll() is None:
        _pybullet_proc.terminate()
    tf = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(emote, tf, ensure_ascii=False)
    tf.close()
    _pybullet_proc = subprocess.Popen(
        [sys.executable, PYBULLET_SCRIPT, "--emote", tf.name, "--repeat", str(repeat)],
        cwd=ROOT_DIR,
    )


# -- Direct playback on the real robot (SSH) --------------------------------
# The SSH password is NEVER hardcoded here (this file is versioned and pushed
# to GitHub): it is read from the HEXAPOD_SSH_PASS environment variable at
# call time. The hostkey is just a public fingerprint, not a secret, safe to
# commit (same value already used elsewhere in the project for plink/pscp).
PLINK = r"C:\Program Files\PuTTY\plink.exe"
PSCP = r"C:\Program Files\PuTTY\pscp.exe"
PI_HOST = os.environ.get("HEXAPOD_HOST", "raspberrypi.local")
PI_USER = "pi"
PI_DIR = "/home/pi/hexapod"
PI_HOSTKEY = os.environ.get("HEXAPOD_HOSTKEY", "")   # the Pi's SHA256:... fingerprint (plink -batch asks for it)
PI_STAGING_REL = "emotes/_web_preview.json"   # path relative to PI_DIR


def play_on_robot(emote):
    """Send the emote to the Pi (pscp) then play it for REAL on the servos
    (plink exec emote_player.py). Warning: drives the real servos:
      - the robot must be STANDING and clear: emote_player.py refuses to play
        if robot_state.json does not mark it standing (safeguard added for
        this remote trigger, see emote_player.py::main());
      - do NOT use this at the same time as hexapod-controller.service (the
        gamepad): both would fight over the same serial port. Stop the
        service first (`sudo systemctl stop hexapod-controller`) if it is
        running.
    Blocking (subprocess.run, not Popen): the button waits for the real
    result (stdout/stderr/return code) rather than a blind fire-and-forget,
    since the user has no other way to know whether it actually played,
    not having eyes on the robot (intended use: remote)."""
    pw = os.environ.get("HEXAPOD_SSH_PASS")
    if not pw:
        return {"ok": False, "error": "HEXAPOD_SSH_PASS environment variable not set "
                "(Pi SSH password): set it before launching sim/server.py "
                "(never hardcoded in versioned code)."}
    import tempfile
    tf = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(emote, tf, ensure_ascii=False)
    tf.close()
    try:
        up = subprocess.run(
            [PSCP, "-hostkey", PI_HOSTKEY, "-pw", pw, tf.name,
             f"{PI_USER}@{PI_HOST}:{PI_DIR}/{PI_STAGING_REL}"],
            capture_output=True, text=True, timeout=20)
        if up.returncode != 0:
            return {"ok": False, "error": "Transfer failed (pscp)", "stderr": up.stderr[-800:]}
        run = subprocess.run(
            [PLINK, "-hostkey", PI_HOSTKEY, "-batch", "-pw", pw, f"{PI_USER}@{PI_HOST}",
             f"cd {PI_DIR} && venv/bin/python emote_player.py {PI_STAGING_REL}"],
            capture_output=True, text=True, timeout=60)
        return {"ok": run.returncode == 0, "returncode": run.returncode,
                "stdout": run.stdout[-1500:], "stderr": run.stderr[-800:]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "SSH timeout (Pi unreachable, or playback took too long)"}
    finally:
        try:
            os.unlink(tf.name)
        except OSError:
            pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)

        def qf(key, default):
            return float(q[key][0]) if key in q else default

        if url.path == "/":
            with open(HTML_PATH, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif url.path == "/emote":
            with open(EMOTE_HTML_PATH, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif url.path == "/meta":
            self._json(build_meta())
        elif url.path == "/neutral":
            bh = qf("body_height", config.TIBIA_LENGTH + config.FOOT_RADIUS_MM)
            self._json({"angles": [round(a, 2) for a in neutral_wire_angles(bh)],
                        "body_height": bh})
        elif url.path == "/gait":
            self._json(gait_frames(
                q.get("name", ["tripod"])[0],
                qf("step_length", config.STEP_LENGTH_DEFAULT),
                qf("step_height", config.STEP_HEIGHT_DEFAULT),
                qf("dir_deg", 0.0),
                qf("rotation", 0.0),
                int(qf("frames", 60)),
                qf("body_height", config.BODY_HEIGHT_DEFAULT)))
        elif url.path == "/bodypose":
            bh = qf("body_height", config.BODY_HEIGHT_DEFAULT)
            try:
                results = solve_body_pose(
                    dx=qf("dx", 0.0), dy=qf("dy", 0.0), dz=qf("dz", 0.0),
                    roll_deg=qf("roll", 0.0), pitch_deg=qf("pitch", 0.0),
                    yaw_deg=qf("yaw", 0.0), body_height=bh)
                angles = []
                for r in results:
                    angles += [r["coxa_deg"], r["femur_deg"], r["tibia_deg"]]
                n_bad = sum(1 for r in results if r["clamped"] or not r["valid"])
                self._json({"angles": [round(a, 2) for a in angles], "n_clamped": n_bad})
            except Exception as e:
                self._json({"error": str(e)}, 500)
        elif url.path == "/emote/list":
            self._json({"names": list_emotes()})
        elif url.path == "/emote/load":
            name = q.get("name", [""])[0]
            try:
                self._json(load_emote(name))
            except FileNotFoundError:
                self._json({"error": f"emote '{name}' not found"}, 404)
            except ValueError as e:
                self._json({"error": str(e)}, 400)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        n = int(self.headers.get("Content-Length", 0))
        req = json.loads(self.rfile.read(n)) if n else {}

        if path == "/fk":
            frames = req["frames"]
            bh = float(req.get("body_height", config.BODY_HEIGHT_DEFAULT))
            bad = [i for i, f in enumerate(frames) if len(f) != 18]
            if bad:
                self._json({"error": f"frame(s) {bad}: need 18 angles"}, 400)
                return
            self._json({"frames": fk_frames(frames, bh)})
        elif path == "/pybullet":
            angles = req.get("angles")
            if not angles or len(angles) != 18:
                self._json({"error": "need 18 angles"}, 400)
                return
            bh = float(req.get("body_height", config.BODY_HEIGHT_DEFAULT))
            try:
                launch_pybullet(angles, bh)
                self._json({"ok": True})
            except Exception as e:
                self._json({"error": str(e)}, 500)
        elif path == "/mirror":
            try:
                angles = req["angles"]
                if len(angles) != 18:
                    self._json({"error": "need 18 angles"}, 400); return
                bh = float(req.get("body_height", config.BODY_HEIGHT_DEFAULT))
                mode = req.get("mode", "l2r")
                pair = req.get("pair")   # None (default) = all 3 pairs; 0/1/2 = a single one
                pairs = [int(pair)] if pair is not None else None
                out, n_clamped = mirror_angles(angles, bh, mode, pairs)
                self._json({"angles": out, "n_clamped": n_clamped})
            except Exception as e:
                self._json({"error": str(e)}, 400)
        elif path == "/emote/frames":
            try:
                emote = req["emote"]
                fps = int(req.get("fps", 30))
                self._json(emote_frames(emote, fps))
            except Exception as e:
                self._json({"error": str(e)}, 400)
        elif path == "/pybullet/emote":
            emote = req.get("emote")
            if not emote or not emote.get("keyframes"):
                self._json({"error": "emote has no keyframes"}, 400)
                return
            try:
                launch_pybullet_emote(emote, int(req.get("repeat", 1)))
                self._json({"ok": True})
            except Exception as e:
                self._json({"error": str(e)}, 500)
        elif path == "/robot/play":
            emote = req.get("emote")
            if not emote or not emote.get("keyframes"):
                self._json({"ok": False, "error": "emote has no keyframes"}, 400)
            else:
                self._json(play_on_robot(emote))
        elif path == "/emote/save":
            try:
                name = req["name"]
                save_emote(name, req["emote"])
                self._json({"ok": True})
            except (ValueError, KeyError) as e:
                self._json({"error": str(e)}, 400)
        else:
            self._json({"error": "not found"}, 404)


if __name__ == "__main__":
    import socket
    try:
        local_ip = socket.gethostbyname(socket.gethostname())
    except OSError:
        local_ip = "?"
    print(f"Hexapod simulator:  http://localhost:{PORT}")
    print(f"From the phone:     http://{local_ip}:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
