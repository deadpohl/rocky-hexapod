# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
server.py -- Flask web server + WebSocket for controlling the hexapod.
"""

import json
import logging
import subprocess
import threading
import time
from flask import Flask, Response, render_template, jsonify, request
from flask_sock import Sock

from config import WEBSOCKET_HOST, WEBSOCKET_PORT
import custom_skin_state
import autonomy

CPU_TEMP_PATH = "/sys/class/thermal/thermal_zone0/temp"


def _cpu_temp():
    """Pi CPU temperature in degrees, or None (not a Pi)."""
    try:
        with open(CPU_TEMP_PATH) as f:
            return round(int(f.read()) / 1000.0, 1)
    except (OSError, ValueError):
        return None


class QuietHeartbeat(logging.Filter):
    def filter(self, record):
        return "/rocky/heartbeat" not in record.getMessage()


class HexapodServer:
    def __init__(self, robot):
        self.robot = robot
        self.app = Flask(__name__,
                         template_folder='templates',
                         static_folder='static')
        # debug=False (see run()) turns off template reloading by default:
        # Flask keeps the compiled .html in memory for the life of the
        # process, so an edit on disk has no effect until a restart. Enabled
        # explicitly, negligible cost (one mtime check per HTML request, not
        # per control tick).
        self.app.config['TEMPLATES_AUTO_RELOAD'] = True
        self.sock = Sock(self.app)
        self.clients = []
        # One send at a time per WebSocket: the telemetry (its own thread) and
        # the replies to Rocky's heartbeat (the client's thread). One lock per
        # client, so a slow browser does not delay Rocky.
        self._send_locks = {}
        self.setup_routes()

    def setup_routes(self):
        @self.app.route('/')
        def index():
            # Landscape driving UI (2 joysticks + modes)
            return render_template('drive.html')

        @self.app.route('/classic')
        def classic():
            # Older tabbed UI (sliders/telemetry), kept
            return render_template('index.html')

        @self.app.route('/mapping')
        def mapping():
            # Gamepad cheat sheet, generated from pad_mapping.py: always up to date.
            import pad_mapping
            return render_template('mapping.html', sections=pad_mapping.rows())

        @self.app.route('/climb')
        def climb():
            # Pose builder (see pose_builder.py): live joint-by-joint + posture
            # control, to build a sequence (climbing mode) by hand on the real
            # robot.
            return render_template('pose_builder.html')

        @self.app.route('/skin')
        def skin_custom():
            # "custom" skin (see custom_skin_state.py): a solid color or a
            # still image on the eye, without writing a new Python skin for
            # each costume idea.
            return render_template('skin_custom.html')

        @self.app.route('/skin/state')
        def skin_state_route():
            return jsonify(custom_skin_state.read_state())

        @self.app.route('/skin/upload_image', methods=['POST'])
        def skin_upload_image():
            f = request.files.get('image')
            if not f or not f.filename:
                return jsonify({"ok": False, "error": "no file received"}), 400
            try:
                from PIL import Image
                im = Image.open(f.stream).convert("RGB").resize((240, 240), Image.LANCZOS)
                im.save(custom_skin_state.IMAGE_PATH, format="PNG")
            except Exception as e:
                return jsonify({"ok": False, "error": f"invalid image ({e})"}), 400
            custom_skin_state.use_image()
            from skin_state import write_skin_name
            write_skin_name("custom")
            return jsonify({"ok": True})

        @self.app.route('/status')
        def status():
            return jsonify(self.robot.get_status())


        @self.app.route('/rocky/heartbeat')
        def rocky_heartbeat():
            # Rocky's heartbeat (PC, ~2x/s, see autonomy.py): without it the
            # L1+B gamepad combo refuses autonomous mode. The reply tells Rocky
            # whether he has control, and halt_seq whether he got a STOP.
            autonomy.of(self.robot).heartbeat()
            return jsonify(self.heartbeat_status())

        @self.sock.route('/ws')
        def ws_handler(ws):
            self._send_locks[ws] = send_lock = threading.Lock()
            self.clients.append(ws)
            print(f"[WS] Client connected ({len(self.clients)} total)")
            try:
                while True:
                    msg = ws.receive()
                    if msg is None:
                        break
                    try:
                        data = json.loads(msg)
                        self.handle_command(data)
                        if data.get("cmd") == "rocky_heartbeat":
                            # Same reply as GET /rocky/heartbeat, on the
                            # already open connection: no HTTP connection to
                            # open 2x/s over the WiFi.
                            reply = json.dumps({"type": "heartbeat", "id": data.get("id"),
                                                **self.heartbeat_status()})
                            with send_lock:
                                ws.send(reply)
                    except json.JSONDecodeError:
                        print(f"[WS] Invalid message: {msg}")
            except Exception as e:
                print(f"[WS] Error: {e}")
            finally:
                if ws in self.clients:
                    self.clients.remove(ws)
                self._send_locks.pop(ws, None)
                # Pose builder safety net: if the client disconnects during an
                # active session, _driver_busy would stay held forever and no
                # control_step would ever run again.
                pb = getattr(self.robot, "pose_builder", None)
                if pb is not None and pb.active:
                    pb.exit()
                    print("[WS] Pose builder disabled (client disconnected)")
                print(f"[WS] Client disconnected ({len(self.clients)} total)")

    def heartbeat_status(self):
        """What Rocky learns at each heartbeat: whether he has control, halt_seq
        if he got a STOP (see autonomy.py), and the Pi temperature (it reaches
        70 degrees inside the shell, Rocky says it out loud)."""
        aut = autonomy.of(self.robot)
        # pad_lost_seq: changes when the gamepad is lost, Rocky says it.
        # mode, armed: Rocky no longer needs GET /status before each move
        # (1.5 to 4.5 s lost when the WiFi is weak).
        # bt_ok: Bluetooth chip working (see bt_watchdog.py); when it is down
        # the JBL is silent, so Rocky announces it through the PC.
        from bt_watchdog import read_state as bt_state
        return {"autonomous": aut.active, "standing": self.robot.standing, "mode": self.robot.modes.mode,
                "armed": self.robot.modes.armed, "halt_seq": aut.halt_seq, "pad_lost_seq": aut.pad_lost_seq,
                "fresh_seq": aut.fresh_seq,   # L1 + Y: Rocky starts from scratch (see autonomy.enter)
                "describe_seq": aut.describe_seq,   # X in autonomous mode: describe what he sees
                "bt_ok": bool(bt_state().get("ok", True)), "cpu_temp": _cpu_temp(), **aut.tof.status()}


    def handle_command(self, data):
        """Handles a command received from the client."""
        cmd = data.get("cmd")
        if isinstance(cmd, str) and cmd.startswith("rocky_"):
            # Any command from Rocky proves he is running (see autonomy.py):
            # the open WebSocket connection rides out WiFi gaps better than
            # the heartbeat HTTP requests.
            autonomy.of(self.robot).heartbeat()

        if cmd == "start":
            self.robot.start_walking()
        elif cmd == "stop":
            self.robot.stop_walking()
        elif cmd == "emergency_stop":
            self.robot.emergency_stop()
        elif cmd == "set_gait":
            self.robot.set_gait(data.get("gait", "tripod"))
        elif cmd == "set_speed":
            self.robot.set_speed(float(data.get("speed", 0.5)))
        elif cmd == "set_height":
            self.robot.set_height(float(data.get("height", 35)))
        elif cmd == "set_step_length":
            self.robot.set_step_length(float(data.get("value", 30)))
        elif cmd == "set_step_height":
            self.robot.set_step_height(float(data.get("value", 20)))
        elif cmd == "set_alpha":
            self.robot.set_alpha(float(data.get("value", 0.35)))
        elif cmd == "set_interp_mode":
            self.robot.set_interp_mode(bool(data.get("value", False)))
        elif cmd == "toggle_idle_anim":
            self.robot.modes.toggle_idle_anim()
        elif cmd == "next_skin":
            from skin_state import read_skin_name, write_skin_name, next_skin_name
            write_skin_name(next_skin_name(read_skin_name()))
        elif cmd == "move":
            self.robot.set_move(
                float(data.get("x", 0)),
                float(data.get("z", 0)),
                float(data.get("rotation", 0)),
            )
        # ---- Mode-based control (drive UI / gamepad bridge) ----
        elif cmd == "sticks":
            # Continuous lx/ly/rx/ry stream (-1..+1, x+=right, y+=up); the
            # server watchdog (STICKS_TIMEOUT_S) stops if the stream stops.
            self.robot.modes.set_sticks(
                data.get("lx", 0), data.get("ly", 0),
                data.get("rx", 0), data.get("ry", 0),
            )
        elif cmd == "mode_next":
            print(f"[CMD] Mode -> {self.robot.modes.next_mode()}")
        elif cmd == "set_mode":
            self.robot.modes.set_mode(data.get("mode", "marche"))
        elif cmd == "pose_reset":
            self.robot.modes.pose_reset()
        elif cmd == "arm":
            self.robot.modes.arm()
            print("[CMD] Re-armed (resuming after estop)")
        elif cmd == "toggle_stand":
            # stand_up()/sit_down() are staged (~2 s, see startup.py): run in a
            # thread so this client's WS reads are not blocked meanwhile (same
            # as gamepad_bridge.py::_toggle_stand).
            fn = self.robot.sit_down if self.robot.standing else self.robot.stand_up
            threading.Thread(target=fn, daemon=True).start()
        elif cmd == "stand_up_theatrical":
            # "Theatrical wake-up" for videos: does nothing if already standing
            # (it only makes sense from relaxed/lying; stand_up_theatrical()
            # also silently skips it via _driver_busy if a move is running).
            if not self.robot.standing:
                threading.Thread(target=self.robot.stand_up_theatrical, daemon=True).start()
        elif cmd == "sit_down_theatrical":
            # "Theatrical shutdown": does nothing if already lying down.
            if self.robot.standing:
                threading.Thread(target=self.robot.sit_down_theatrical, daemon=True).start()
        elif cmd == "shutdown_pi":
            # Shutdown without a physical power button; the client (drive.html)
            # asks for confirmation before sending. Needs the scoped sudoers
            # rule /etc/sudoers.d/hexapod-shutdown (NOPASSWD on EXACTLY
            # `/sbin/shutdown -h now`, nothing else: the server runs as user pi
            # with no TTY for a password). Threaded: the command kills the
            # process midway, no reply to wait for.
            print("[CMD] Pi shutdown requested.")
            threading.Thread(
                target=lambda: subprocess.run(["sudo", "/sbin/shutdown", "-h", "now"]),
                daemon=True).start()
        # ---- Pose builder (see pose_builder.py) ---------------------------
        elif cmd == "pb_enter":
            ok = self.robot.pose_builder.enter()
            print(f"[CMD] Pose builder enter -> {ok}")
        elif cmd == "pb_exit":
            self.robot.pose_builder.exit()
            print("[CMD] Pose builder exit")
        elif cmd == "pb_nudge_pose":
            self.robot.pose_builder.nudge_pose(data.get("axis"), float(data.get("delta", 0)))
        elif cmd == "pb_nudge_joint":
            self.robot.pose_builder.nudge_joint(
                data.get("leg"), data.get("joint"), float(data.get("delta", 0)))
        elif cmd == "pb_nudge_foot":
            self.robot.pose_builder.nudge_foot(
                data.get("leg"), data.get("axis"), float(data.get("delta", 0)))
        elif cmd == "pb_capture":
            self.robot.pose_builder.capture_keyframe(
                duration_ms=float(data.get("duration_ms", 600)),
                hold_ms=float(data.get("hold_ms", 200)),
                easing=data.get("easing", "ease_in_out"),
                lift=bool(data.get("lift", False)),
                note=data.get("note", ""))
        elif cmd == "pb_delete_keyframe":
            self.robot.pose_builder.delete_keyframe(int(data.get("index", -1)))
        elif cmd == "pb_clear_keyframes":
            self.robot.pose_builder.clear_keyframes()
        elif cmd == "pb_export":
            try:
                path = self.robot.pose_builder.export_emote(
                    data.get("name", "climb_sequence"), loop=bool(data.get("loop", False)))
                print(f"[CMD] Pose builder export -> {path}")
            except ValueError as e:
                print(f"[CMD] Pose builder export refused: {e}")
        # ---- Custom skin (see custom_skin_state.py) ------------------------
        elif cmd == "skin_set_color":
            from skin_state import write_skin_name
            custom_skin_state.write_color((
                int(data.get("r", 0)), int(data.get("g", 0)), int(data.get("b", 0))))
            write_skin_name("custom")
        elif cmd == "skin_clear_image":
            custom_skin_state.clear_image()
        # ---- Rocky, the brain running on the PC ---------------------------
        elif cmd == "curious_hold":
            # Held curious gesture (= Y button), aimable to point at something:
            # direction "left"/"right" (missing = the gamepad gesture), amount
            # in coxa degrees (capped in curious_aim.py). The client must send
            # pressed=false afterwards; safety net below otherwise. Raising the
            # leg is only accepted in autonomous mode (see autonomy.py).
            # leg: "R1" (default) or "L1" (mirrored), see curious_aim.POINT_LEGS.
            pressed = bool(data.get("pressed", False))
            if pressed and not autonomy.of(self.robot).rocky_may_move():
                return
            from curious_aim import POINT_LEGS
            leg = data.get("leg") if data.get("leg") in POINT_LEGS else "R1"
            # elevation: extra femur degrees to point higher
            self.robot.set_curious_hold(pressed, direction=data.get("direction"),
                                        amount_deg=float(data.get("amount", 0.0)), leg=leg,
                                        elevation_deg=float(data.get("elevation", 0.0)))
            self._arm_curious_failsafe(pressed)
        elif cmd == "rocky_sticks":
            # Like "sticks", but for Rocky: ignored outside autonomous mode (see
            # autonomy.py). Same STICKS_TIMEOUT_S watchdog, plus Rocky's
            # safeguards (capped speed, walking in bursts, STOP). Also ignored
            # while you move him with the sticks (see autonomy.user_sticks).
            aut = autonomy.of(self.robot)
            if aut.rocky_may_move():
                self.robot.modes.set_sticks(*aut.filter_sticks(
                    data.get("lx", 0), data.get("ly", 0),
                    data.get("rx", 0), data.get("ry", 0),
                ))
        elif cmd == "rocky_emote":
            # Emote chosen by Rocky: whitelist, autonomous mode only; play_emote
            # keeps its own guards (standing, still, neutral).
            name = data.get("name")
            if name in autonomy.ROCKY_EMOTES and autonomy.of(self.robot).rocky_may_move():
                threading.Thread(target=self.robot.play_emote, args=(name,), daemon=True).start()
        elif cmd == "rocky_dance":
            # Dancing to music (see control_modes.set_dance): style "hula",
            # "sway" (period in s, matched to the tempo) or missing = stop.
            # Autonomous mode only; stopping is always accepted.
            style = data.get("style")
            if style is None or autonomy.of(self.robot).rocky_may_move():
                # amp: fraction of the amplitude (small nod while you talk)
                self.robot.modes.set_dance(style if style in ("hula", "sway", "nod") else None,
                                           float(data.get("period", 2.0)), float(data.get("amp", 1.0)))
        elif cmd == "rocky_tap":
            # Rhythmic leg taps (dance): an emote built on the fly at the
            # requested tempo (see autonomy.make_tap_emote), played like the
            # others (same guards: standing, still, dance stopped).
            # intervals: free rhythm, seconds between taps (he repeats the
            # rhythm you tapped, see autonomy.make_rhythm_emote).
            if autonomy.of(self.robot).rocky_may_move():
                if isinstance(data.get("intervals"), list):
                    emote = autonomy.make_rhythm_emote(self.robot._current_wires(), data["intervals"])
                else:
                    emote = autonomy.make_tap_emote(self.robot._current_wires(), float(data.get("period", 0.5)),
                                                    min(int(data.get("count", 8)), 16))
                threading.Thread(target=self.robot.play_emote, args=("tape_rythme",),
                                 kwargs={"emote_data": emote}, daemon=True).start()
        elif cmd == "rocky_face":
            # Rocky's state for the eye (listening/thinking/speaking + his
            # voice level), see rocky_face.py. Purely cosmetic: accepted even
            # outside autonomous mode.
            # look: what he looks at in his image (a face, a pointed thing).
            from rocky_face import write_face
            write_face(data.get("state"), data.get("level", 0.0), data.get("look"), data.get("expr"), data.get("beat"),
                       data.get("blink"))
        elif cmd == "rocky_look":
            # Rocky raises his nose to see people (fraction 0..1 of the manual
            # look tilt, see control_modes.set_look). Leveled again when
            # autonomous mode ends.
            # yaw: body turned toward what he looks at, feet fixed (fraction
            # -1..1 of the max yaw, like the right stick with L2).
            # roll, back: he tilts like your head, pulls his body back when
            # you get too close to the camera (see control_modes.set_lean).
            tilt = float(data.get("tilt", 0.0))
            yaw = max(-1.0, min(1.0, float(data.get("yaw", 0.0))))
            if autonomy.of(self.robot).active:
                self.robot.modes.set_look(tilt > 0.0 or yaw != 0.0, rx=yaw, tilt=tilt)
                # height, nose: emotion posture (slumped, nose down...)
                self.robot.modes.set_lean(float(data.get("roll", 0.0)), float(data.get("back", 0.0)),
                                          float(data.get("height", 0.0)), float(data.get("nose", 0.0)))
        elif cmd == "rocky_inhale":
            # About to speak: one breath in, short and quick (rise, amp) when
            # someone calls him (see control_modes.inhale, which caps it all)
            if autonomy.of(self.robot).rocky_may_move():
                from control_modes import INHALE_FALL_S, INHALE_RISE_S
                self.robot.modes.inhale(float(data.get("rise", INHALE_RISE_S)), float(data.get("fall", INHALE_FALL_S)),
                                        float(data.get("amp", 1.0)))
        elif cmd == "rocky_laugh":
            # He laughs with you: small bounces (see control_modes.laugh)
            if autonomy.of(self.robot).rocky_may_move():
                self.robot.modes.laugh()
        elif cmd == "rocky_breathe":
            # Breathing at rest allowed or not (PC setting, see brain/features.txt)
            self.robot.modes.breathe_allowed = bool(data.get("on", True))

    CURIOUS_WS_MAX_HOLD_S = 10.0

    def _arm_curious_failsafe(self, pressed):
        """Releases the curious gesture if a WS client raised it and never
        released it (client crashed, WiFi cut): otherwise the leg would stay
        raised forever. Each new command cancels the previous net."""
        self._curious_ws_seq = getattr(self, "_curious_ws_seq", 0) + 1
        if not pressed:
            return
        seq = self._curious_ws_seq

        def release():
            if self._curious_ws_seq == seq:
                print("[WS] Curious gesture released by the safety net (no release received).")
                self.robot.set_curious_hold(False)

        t = threading.Timer(self.CURIOUS_WS_MAX_HOLD_S, release)
        t.daemon = True
        t.start()

    def broadcast_telemetry(self):
        """Sends the telemetry to every connected client."""
        if not self.clients:
            return
        telemetry = self.robot.get_telemetry()
        msg = json.dumps(telemetry)
        for client in list(self.clients):
            try:
                with self._send_locks.get(client) or threading.Lock():
                    client.send(msg)
            except Exception:
                if client in self.clients:
                    self.clients.remove(client)

    def start_telemetry_thread(self):
        """Starts a thread that sends the telemetry 10 times per second."""
        def loop():
            while True:
                try:
                    self.broadcast_telemetry()
                except Exception as e:
                    print(f"[TELEMETRY] Error: {e}")
                time.sleep(0.1)
        t = threading.Thread(target=loop, daemon=True)
        t.start()

    def run(self):
        # Rocky's heartbeat (2 requests/s) flooded the console: its log lines
        # are hidden, all others stay.
        logging.getLogger("werkzeug").addFilter(QuietHeartbeat())
        self.start_telemetry_thread()
        print(f"[OK] Web server started on http://{WEBSOCKET_HOST}:{WEBSOCKET_PORT}")
        self.app.run(host=WEBSOCKET_HOST, port=WEBSOCKET_PORT, debug=False, use_reloader=False)
