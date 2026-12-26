# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
robot.py -- the real robot program (robot/main_serial.py) on a virtual body.

Gait, IK, modes, emotes, autonomy safeguards, web server and gamepad mapping
are the ones of robot/, imported as they are. Only the hardware is replaced:
serial port (esp32.py), screen, camera, speaker, gamepad (the 3D page).
"""
import contextlib
import io
import json
import os
import threading
import time

from flask import jsonify, request, send_from_directory

import autonomy
import config
import server as robot_server
import tof
from gamepad_bridge import PadRouter
from main import control_loop
from main_serial import SerialHexapod
from pad_mapping import AXES, BUTTONS
from robot_state import write_state
from serial_driver import DIR, ORDER, SerialServoDriver, to_servo
from startup import sit_pose

from . import configurations, emotes, physics, settings, studio, tuning
from .camera import Camera
from .esp32 import FIRMWARE_DT, VirtualEsp32
from .screen import Eye
from .speaker import Speaker
from .world import OBSTACLES, ROOM_HALF_M, World

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(HERE, "web")
MESH_DIR = os.path.join(os.path.dirname(HERE), "physics", "meshes")
STATE_HZ = 30
PAD_IDLE_S = 1.0       # after the last stick move, the pad goes quiet (other remotes may drive)
PAD_SILENT_S = 0.6     # no news from the page with a stick pushed: released
MSG_EYE = b"\x01"      # binary messages of /sim/ws: server -> page = eye, page -> server = camera
AXIS_NAMES = tuple(AXES.values())


def virtual_driver(esp32):
    """SerialServoDriver, with the virtual ESP32 as its serial port."""
    with contextlib.redirect_stdout(io.StringIO()):      # "[MOCK] nothing is sent" would be wrong here
        driver = SerialServoDriver(mock=True)
    driver.mock, driver.ser = False, esp32
    if not driver.ping():
        raise RuntimeError("the virtual ESP32 does not answer")
    return driver


class MoveLock:
    """The robot's _driver_busy lock, which also tells a real move (standing up,
    emote...) from the control loop, which takes it for a moment at every step."""
    MOVE_S = 0.15

    def __init__(self):
        self.lock, self.since = threading.Lock(), None

    def acquire(self, blocking=True, timeout=-1):
        taken = self.lock.acquire(blocking, timeout)
        if taken:
            self.since = time.monotonic()
        return taken

    def release(self):
        self.since = None
        self.lock.release()

    def locked(self):
        return self.lock.locked()

    def moving(self):
        since = self.since
        return since is not None and time.monotonic() - since > self.MOVE_S


class VirtualPad:
    """The gamepad of the 3D page, through the real PadRouter."""

    def __init__(self, robot):
        self.robot = robot
        self.router = PadRouter(robot)
        self.lock = threading.Lock()
        self.owner = None
        self.t_page = self.t_move = -1e9
        self.pressed = set()
        threading.Thread(target=self._heartbeat, daemon=True).start()

    def sticks(self, page, values):
        values = {k: max(-1.0, min(1.0, float(values.get(k, 0.0)))) for k in AXIS_NAMES}
        now = time.monotonic()
        with self.lock:
            moving = any(values.values())
            if not moving and self.owner is not page:
                return
            self.owner = page if moving or now - self.t_move < PAD_IDLE_S else None
            self.t_page = now
            if moving:
                self.t_move = now
            self.router.state.update(values)
            self._push(now)

    def _push(self, now):
        # A real gamepad sends its zeros all the time. This one stays quiet at
        # rest, otherwise it would override the phone's sticks.
        if now - self.t_move < PAD_IDLE_S:
            from gamepad_bridge import _push_sticks
            _push_sticks(self.robot, self.router.state)

    def _heartbeat(self):
        while True:
            time.sleep(0.15)
            now = time.monotonic()
            with self.lock:
                if now - self.t_page > PAD_SILENT_S:
                    self.router.state.update(dict.fromkeys(AXIS_NAMES, 0.0))
                self._push(now)

    def button(self, name, down):
        if name not in BUTTONS or down == (name in self.pressed):
            return
        with self.lock:
            (self.pressed.add if down else self.pressed.discard)(name)
            self.router._button(name, down)

    def leave(self, page):
        """Page closed: nothing may stay held."""
        with self.lock:
            if self.owner is page:
                self.owner = None
                self.router.state.update(dict.fromkeys(AXIS_NAMES, 0.0))
            self.router.release_all()
            self.pressed.clear()


class VirtualServer(robot_server.HexapodServer):
    """The real web server, plus the 3D page (/sim)."""

    def __init__(self, robot, sim):
        self.sim = sim
        super().__init__(robot)

    def handle_command(self, data):
        if data.get("cmd") == "shutdown_pi":
            # On the robot: sudo shutdown. Here it would turn THIS computer off.
            print("[SIM] Pi shutdown requested: ignored, there is no Pi.")
            self.sim.notice("shutdown")
            return
        super().handle_command(data)

    def setup_routes(self):
        super().setup_routes()
        app, sim = self.app, self.sim

        @app.route("/sim")
        def sim_page():
            return send_from_directory(WEB_DIR, "index.html", max_age=0)

        @app.route("/sim/web/<path:name>")
        def sim_file(name):
            return send_from_directory(WEB_DIR, name, max_age=0)

        @app.route("/sim/mesh/<name>")
        def sim_mesh(name):
            return send_from_directory(MESH_DIR, name)

        @app.route("/sim/name", methods=["GET", "POST"])
        def sim_name():
            """GET: Rocky's name. POST: another one, in brain/settings.conf."""
            if request.method == "POST":
                data = request.get_json(silent=True)
                try:
                    settings.set_name(data.get("name") if isinstance(data, dict) else None)
                except ValueError as e:
                    return jsonify({"error": str(e)}), 400
                except OSError as e:
                    return jsonify({"error": str(e)}), 500
            return jsonify({"name": settings.name()})

        def answer(compute):
            """compute(the JSON of the request), or why not."""
            data = request.get_json(silent=True)
            try:
                return jsonify(compute(data if isinstance(data, dict) else {}))
            except configurations.Refused as e:
                return jsonify({"refused": str(e)}), 400
            except ValueError as e:
                return jsonify({"error": str(e)}), 400
            except OSError as e:
                return jsonify({"error": str(e)}), 500

        @app.route("/sim/emotes", methods=["GET", "POST"])
        def sim_emotes():
            return jsonify(emotes.listing()) if request.method == "GET" else answer(emotes.change)

        @app.route("/sim/emotes/<name>")
        def sim_emote(name):
            return answer(lambda _: emotes.read(name))

        @app.route("/sim/emote-studio")
        def emote_studio():
            return send_from_directory(WEB_DIR, "emotes.html", max_age=0)

        @app.route("/sim/emote-studio/meta")
        def emote_meta():
            return jsonify(emotes.meta())

        @app.route("/sim/emote-studio/<any(pose, film, play):what>", methods=["POST"])
        def emote_compute(what):
            return answer({"pose": emotes.pose, "film": emotes.film, "play": sim.try_emote}[what])

        @app.route("/sim/scene")
        def sim_scene():
            return jsonify({
                "legs": [{"label": m[4], "x": m[0], "y": m[1], "deg": m[2]} for m in config.LEG_MOUNTS],
                "coxa": config.COXA_LENGTH, "femur": config.FEMUR_LENGTH,
                "obstacles": OBSTACLES, "room": ROOM_HALF_M})

        @app.route("/sim/studio")
        def sim_studio():
            return send_from_directory(WEB_DIR, "studio.html", max_age=0)

        @app.route("/sim/studio/meta")
        def studio_meta():
            return jsonify(studio.meta())

        @app.route("/sim/studio/<any(pose, poses, gait):what>", methods=["POST"])
        def studio_compute(what):
            return answer(getattr(studio, what))

        @app.route("/sim/physics", methods=["POST"])
        def sim_physics():
            return answer(physics.film)

        @app.route("/sim/configurations", methods=["GET", "POST"])
        def sim_configurations():
            return jsonify(configurations.listing()) if request.method == "GET" else answer(sim.change_configuration)

        @self.sock.route("/sim/watch")
        def sim_watch(ws):
            """The state only: this page neither drives nor films."""
            with contextlib.suppress(OSError):   # Windows, when the page is closed
                while True:
                    ws.send(json.dumps(sim.state(ws)))
                    time.sleep(1.0 / STATE_HZ)

        @self.sock.route("/sim/ws")
        def sim_ws(ws):
            sim.page(ws)


class Simulator:
    def __init__(self, robot_dir, tof_fitted=False, sound=True):
        self.robot_dir = robot_dir
        write_state(False)                     # a previous run may have stopped standing
        start = sit_pose()
        self.esp32 = VirtualEsp32(to_servo([a for leg in ORDER for a in start[leg]]))
        self.world = World(self.esp32, DIR)
        self.world_lock = threading.Lock()
        if tof_fitted:
            tof._singleton = tof.TofGuard(sensor=self)
        else:
            tof._singleton = tof.TofGuard()    # as on the robot: supported, not fitted
        self.tof_fitted = tof_fitted
        self.robot = SerialHexapod(driver=virtual_driver(self.esp32))
        self.robot._driver_busy = MoveLock()
        self.robot.set_step_length(150)        # like main_serial.py
        self.autonomy = autonomy.of(self.robot)
        self.pad = VirtualPad(self.robot)
        self.camera = Camera()
        self.speaker = Speaker(play=sound)
        self.eye = None
        self.server = VirtualServer(self.robot, self)
        self.pages = []                        # the first one films for the camera
        self.notices = {}
        self.emote = None                      # name of the emote started from the page, while it plays
        self.late_ms = 0.0
        chosen = configurations.load()
        self.configuration = chosen["active"]  # name, None = default
        tuning.apply(self.robot, chosen["list"].get(self.configuration))

    # ------------------------------------------------------------ running

    def start_body(self):
        threading.Thread(target=control_loop, args=(self.robot,), daemon=True).start()
        threading.Thread(target=self._body_loop, daemon=True).start()

    def start_eye(self):
        self.eye = Eye(self.robot_dir)

    def advance(self, steps=1):
        """steps of 10 ms: two firmware passes, then the body."""
        for _ in range(steps):
            self.esp32.tick()
            self.esp32.tick()
            with self.world_lock:
                self.world.step(2 * FIRMWARE_DT)

    def _body_loop(self):
        dt = 2 * FIRMWARE_DT
        due, n = time.monotonic(), 0
        while True:
            now = time.monotonic()
            self.late_ms = max(self.late_ms * 0.99, (now - due) * 1000.0)
            if now - due > 0.25:               # computer asleep or overloaded: do not catch up
                due = now
            while due <= now:
                self.advance()
                due += dt
                n += 1
                if self.tof_fitted and n % 4 == 0:
                    self.robot.autonomy.tof.feed(self.world.tof_mm())
            time.sleep(max(0.0, due - time.monotonic()))

    def notice(self, name):
        self.notices[name] = self.notices.get(name, 0) + 1

    # ------------------------------------------------------------ emotes

    def play_emote(self, name, emote=None):
        """Played once by the robot's own player, with its own guards (standing, still,
        neutral). emote: not saved yet, from the studio; he stands up first if needed."""
        if self.emote or (emote is None and name not in emotes.names()):
            return
        self.emote = name

        def run():
            try:
                if emote is not None and not self.robot.standing:
                    self.robot.stand_up()
                    time.sleep(0.3)
                for _ in range(10):
                    start = time.monotonic()
                    self.robot.play_emote(name, emote_data=emote)
                    # Back at once: the control loop had the driver lock just then (or a guard refused)
                    if time.monotonic() - start > 0.2:
                        return
                    time.sleep(0.007)
                self.notice("emote_refused")
            except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
                print(f"[SIM] Emote '{name}' cannot be played: {e!r}")
                self.notice("emote_broken")
            finally:
                self.emote = None
        threading.Thread(target=run, daemon=True).start()

    def try_emote(self, d):
        emote, name = emotes.from_standing(emotes.check(d.get("emote"))), str(d.get("name") or "")[:60] or "emote"
        if self.autonomy.active:
            raise configurations.Refused("emote_rocky")
        if self.emote or self.robot._driver_busy.moving() or self.robot.walking:
            raise configurations.Refused("emote_refused")
        self.play_emote(name, emote)
        return {"playing": name}

    # ------------------------------------------------------------ leg and gait configurations

    def change_configuration(self, d):
        """See configurations.change()."""
        answer = configurations.change(d, lambda c: not self.emote and tuning.apply(self.robot, c))
        self.configuration = answer["active"]
        return answer

    # ------------------------------------------------------------ 3D page

    def state(self, page):
        with self.world_lock:
            s = self.world.state()
        r, a = self.robot, self.autonomy
        s.update({
            "type": "state", "standing": r.standing, "walking": r.walking, "gait": r.gait, "mode": r.modes.mode,
            "armed": r.modes.armed, "busy": r._driver_busy.moving(), "brain": a.rocky_alive(), "autonomous": a.active,
            "high_step": r.high_step_test, "configuration": self.configuration, "emote": self.emote,
            "halt": a.halt_seq, "tof": self.world.tof_mm() if self.tof_fitted else None, "tof_fitted": self.tof_fitted,
            "obstacle": a.tof.status()["obstacle"], "speaker": self.speaker.connected,
            "voice": round(self.speaker.level, 2), "viewers": self.camera.clients, "frames": self.esp32.frames,
            "films": bool(self.pages) and self.pages[0] is page, "notices": self.notices, "late_ms": round(self.late_ms, 1)})
        return s

    def page(self, ws):
        """One /sim/ws connection: state to the page, pad and camera images from it."""
        self.pages.append(ws)
        alive = True

        def feed():
            seq, due = -1, time.monotonic()
            while alive:
                try:
                    ws.send(json.dumps(self.state(ws)))
                    if self.eye and self.eye.jpeg and self.eye.seq != seq:
                        seq = self.eye.seq
                        ws.send(MSG_EYE + self.eye.jpeg)
                except Exception:  # noqa: BLE001 -- page closed: receive() below ends too
                    return
                due = max(due + 1.0 / STATE_HZ, time.monotonic() - 0.1)
                time.sleep(max(0.0, due - time.monotonic()))
        threading.Thread(target=feed, daemon=True).start()
        try:
            while True:
                msg = ws.receive()
                if msg is None:
                    return
                if isinstance(msg, (bytes, bytearray)):
                    if self.pages and self.pages[0] is ws:
                        self.camera.push(bytes(msg))
                    continue
                try:
                    self._from_page(ws, json.loads(msg))
                except (ValueError, TypeError, AttributeError, KeyError) as e:
                    print(f"[SIM] Message ignored: {e}")
        finally:
            alive = False
            self.pages.remove(ws)
            self.pad.leave(ws)

    def _from_page(self, ws, d):
        kind = d.get("type")
        if kind == "sticks":
            self.pad.sticks(ws, d)
        elif kind == "button":
            self.pad.button(d.get("name"), bool(d.get("down")))
        elif kind == "emote":
            self.play_emote(d.get("name"))
        elif kind == "reset":
            with self.world_lock:
                self.world.reset()
        elif kind == "person":
            lim = ROOM_HALF_M - 0.2
            with self.world_lock:
                self.world.person = {"x": max(-lim, min(lim, float(d["x"]))), "y": max(-lim, min(lim, float(d["y"]))),
                                     "on": bool(d["on"])}

    def close(self):
        if self.eye:
            self.eye.close()
