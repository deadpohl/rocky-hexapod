# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
hexapod_link.py -- Client for the hexapod's WebSocket server
(F:\\Projets\\Hexapod\\Code\\server.py), so Rocky can drive its own body.

Without a URL: "dry run" mode, commands are shown and nothing is sent. No
servo moves unless the robot's URL is explicitly passed.

Autonomous mode (see autonomy.py on the robot side): the robot only obeys
Rocky once it has been given control with the gamepad (hold L1 + B). Rocky
sends a heartbeat twice a second (GET /rocky/heartbeat): without it the robot
refuses the combo, and the response says whether Rocky has control
(self.autonomous). This heartbeat now goes over the already-open WebSocket
({"cmd": "rocky_heartbeat"}, reply {"type": "heartbeat"}); GET
/rocky/heartbeat is kept for an older robot.

Commands used (server.py):
- "rocky_sticks"  : like "sticks" (lx/ly/rx/ry stream, 0.8s watchdog on the
                    robot side), but ignored outside autonomous mode.
- "curious_hold"  : held curious gesture, steerable, only accepted in
                    autonomous mode, released automatically on the robot
                    side after 10s.
- "rocky_look"    : raises the nose (tilt 0..1) to see people, turns and
                    tilts the body, leans the torso back (yaw, roll, back).
- "rocky_inhale"  : breath taken just before speaking (short and sharp when
                    called); "rocky_laugh": it laughs; "rocky_breathe":
                    resting breathing allowed.
Reads: telemetry broadcast 10x/s (walking, standing) and GET /status (mode).

STOP button (A) on the gamepad: the robot stops and ignores Rocky for a few
seconds; the heartbeat returns halt_seq, which changes on every STOP: any
ongoing movement is interrupted (self.halted_since).
"""
import base64
import json
import threading
import time

import requests

# rx > 0 = turns right, like the gamepad's right stick (set_move: rotation ->
# rx). Flip this if the first real test turns the wrong way.
TURN_SIGN = 1.0
# Body yaw (rocky_look yaw): + = right, like the right stick with L2
# (control_modes.set_look). Flip this if the body turns the opposite way.
YAW_SIGN = 1.0
# Lateral tilt (rocky_look roll): + here = leans toward its right; on the
# robot side roll + = leans left (control_modes, right stick -> negative
# roll). Flip this if it leans opposite to your head.
ROLL_SIGN = -1.0
# Forward = ly < 0, like the left stick pushed up (control_modes: vx = -ly,
# confirmed on the real gamepad). Flip this if Rocky goes backward.
FORWARD_SIGN = 1.0
STICKS_PERIOD_S = 0.1  # well under the robot's 0.8s watchdog
HEARTBEAT_PERIOD_S = 0.5  # the robot considers Rocky gone after autonomy.ROCKY_TIMEOUT_S without one
# With no response from the robot for longer than this, Rocky no longer has
# control. Matches autonomy.ROCKY_TIMEOUT_S on the robot side (5s was not
# enough: a 7s WiFi gap was measured with the Pi at 68 degrees C).
LINK_GRACE_S = 8.0
STATUS_FRESH_S = 1.5   # robot state taken from the heartbeat if it is fresher than this (see status)


class WifiMonitor:
    """Weak-WiFi episodes from the heartbeat response time (link.rtt,
    link.t_last_ok). sample(now), called roughly every 0.5s, returns
    ("weak", rtt), ("back", duration, worst) or None. Weak: above weak_s for
    weak_samples measurements in a row (no response for 1.5s counts as a
    response of that duration); back: good_samples in a row."""

    def __init__(self, link, weak_s=1.0, weak_samples=3, good_samples=6):
        self.link = link
        self.weak_s, self.weak_samples, self.good_samples = weak_s, weak_samples, good_samples
        self.weak_run = self.good_run = 0
        self.episode = None   # [start, worst]
        self.samples = []

    def sample(self, now):
        silent_for = now - self.link.t_last_ok
        rtt = silent_for if silent_for > 1.5 else self.link.rtt
        if rtt is None:
            return None
        self.samples.append(rtt)
        if rtt > self.weak_s:
            self.weak_run, self.good_run = self.weak_run + 1, 0
        else:
            self.good_run, self.weak_run = self.good_run + 1, 0
        if self.episode is None and self.weak_run >= self.weak_samples:
            self.episode = [now, rtt]
            return ("weak", rtt)
        if self.episode is not None:
            self.episode[1] = max(self.episode[1], rtt)
            if self.good_run >= self.good_samples:
                start, worst = self.episode
                self.episode = None
                return ("back", now - start, worst)
        return None


class HexapodLink:
    def __init__(self, url=None, log=print):
        self.url = url
        self.dry_run = url is None
        self.log = log
        self.telemetry = {}
        self.lock = threading.Lock()
        self.ws = None
        # In dry run, Rocky always has control (nothing is sent anyway).
        self.autonomous = self.dry_run
        self.halt_seq = 0
        self._abort_seq = 0     # abort(): cuts the current movement (PC side)
        self.obstacle = False   # robot's ToF sensor (see tof.py), via the heartbeat
        self.tof_mm = None
        self.cpu_temp = None
        self.pad_lost = 0        # gamepad losses on the robot side since the start (see _heartbeat_loop)
        self.bt_ok = True        # robot's Bluetooth chip working (JBL, gamepad)
        self.fresh_starts = 0    # L1 + Y: control given "fresh", Rocky starts over (see autonomy.enter)
        self.describes = 0       # X in autonomous mode: describe what he sees (see autonomy.describe)
        self._describe_seq = None
        self._fresh_seq = None
        self._pad_seq = None
        self._beat_status = None  # (time, {standing, mode, armed}) of the last heartbeat (see status)
        self.rtt = None          # response time of the last heartbeat (s)
        self.t_last_ok = time.time()
        # Heartbeat over the WebSocket: None = not known yet, True = the
        # robot responds there, False = older robot (HTTP). See _ws_beat.
        self.ws_heartbeat = None
        self._hb_id = 0
        self._hb_reply = None
        self._hb_event = threading.Event()
        self._closed = False
        if not self.dry_run:
            self.base = url.replace("ws://", "http://").rsplit("/ws", 1)[0]
            self._connect()   # raises an exception if the robot is unreachable

    def _connect(self):
        import websocket   # only for the real robot (dry-run mode does without it)
        ws = websocket.create_connection(self.url, timeout=5)
        self.ws = ws
        threading.Thread(target=self._read_loop, args=(ws,), daemon=True).start()

    def start_heartbeat(self):
        """Call once Rocky is fully ready (models loaded): as long as there
        is no heartbeat, the robot refuses the combo."""
        if not self.dry_run:
            threading.Thread(target=self._heartbeat_loop, daemon=True).start()

    def _ws_beat(self, timeout=2.0):
        """Heartbeat over the already open WebSocket: no HTTP connection to
        open twice a second over WiFi (a lost connection packet cost seconds),
        and rtt measures the WiFi alone. The reply {"type": "heartbeat", "id"}
        is read by _read_loop; None without a reply."""
        self._hb_id += 1
        hid = self._hb_id
        t = time.time()
        self.send("rocky_heartbeat", quiet=True, id=hid)
        while time.time() - t < timeout:
            if not self._hb_event.wait(timeout - (time.time() - t)):
                break
            self._hb_event.clear()
            reply = self._hb_reply
            if reply and reply.get("id") == hid:
                return reply, time.time() - t
        return None

    def _heartbeat_loop(self):
        while not self._closed:
            if self.ws is None:
                # Robot restarted during the session: reconnect as soon as
                # it is back, without restarting Rocky.
                try:
                    self._connect()
                    self.log("[body] reconnected to the robot")
                except Exception:  # noqa: BLE001 -- still unreachable
                    self.autonomous = False
                    time.sleep(2.0)
                    continue
            try:
                # 2s: the Pi's WiFi has gaps of 1s and more when the camera loads it
                beat = self._ws_beat() if self.ws_heartbeat is not False else None
                if beat is None and not self.ws_heartbeat:
                    # Robot not answering (yet) on the WebSocket: HTTP.
                    # Once it answers there -> WebSocket only for the whole session.
                    t = time.time()
                    beat = (requests.get(f"{self.base}/rocky/heartbeat", timeout=2).json(), time.time() - t)
                    if self.ws_heartbeat is None:
                        self.ws_heartbeat = False   # older robot: HTTP only from now on
                if beat is None:
                    raise ValueError("no reply to the heartbeat")
                data, self.rtt = beat   # robot response time (WiFi), see rocky_voice.wifi_watch
                self.t_last_ok = time.time()
                # Gamepad lost on the robot side: counted before "autonomous",
                # so that Rocky can say why it loses control. A restarted robot
                # starts again from 0: only an increase counts.
                if "mode" in data:   # recent robot: enough to answer status() without HTTP
                    self._beat_status = (time.time(), {k: data.get(k) for k in ("standing", "mode", "armed")})
                lost = data.get("pad_lost_seq")
                if isinstance(lost, int):
                    if self._pad_seq is not None and lost > self._pad_seq:
                        self.pad_lost += 1
                        self.log("[body] gamepad lost on the robot side -- it lies down")
                    self._pad_seq = lost
                self.bt_ok = bool(data.get("bt_ok", True))   # the robot's Bluetooth chip (see bt_watchdog.py)
                fresh = data.get("fresh_seq")
                if isinstance(fresh, int):   # before "autonomous": known from wake-up
                    if self._fresh_seq is not None and fresh > self._fresh_seq:
                        self.fresh_starts += 1
                    self._fresh_seq = fresh
                describe = data.get("describe_seq")
                if isinstance(describe, int):   # like pad_lost_seq: only an increase counts
                    if self._describe_seq is not None and describe > self._describe_seq:
                        self.describes += 1
                    self._describe_seq = describe
                self.autonomous = bool(data.get("autonomous"))
                self.obstacle = bool(data.get("obstacle", False))
                self.tof_mm = data.get("tof_mm")
                self.cpu_temp = data.get("cpu_temp")   # Pi temperature in degrees (older robot: None)
                seq = int(data.get("halt_seq", 0))
                if seq != self.halt_seq:
                    self.halt_seq = seq
                    self.log("[body] gamepad STOP")
            except (requests.RequestException, ValueError):
                # A lost heartbeat is not a loss of control (WiFi gaps of 2.5-4s
                # made Rocky give up what it was doing). The robot itself stops
                # walking 0.8s after the last command.
                if time.time() - self.t_last_ok > LINK_GRACE_S:
                    self.autonomous = False
            time.sleep(HEARTBEAT_PERIOD_S)

    def _read_loop(self, ws):
        while self.ws is ws:
            try:
                msg = ws.recv()
            except Exception:  # noqa: BLE001 -- connection closed (robot restarted, WiFi...)
                if self.ws is ws:
                    self.ws = None
                    self.autonomous = False
                    if not self._closed:
                        self.log("[body] connection to the robot lost -- reconnecting automatically")
                break
            try:
                data = json.loads(msg)
            except ValueError:
                continue
            if data.get("type") == "telemetry":
                self.telemetry = data
            elif data.get("type") == "heartbeat":
                self.ws_heartbeat = True
                self._hb_reply = data
                self._hb_event.set()

    def send(self, cmd, quiet=False, **fields):
        payload = {"cmd": cmd, **fields}
        if self.dry_run:
            if not quiet:
                self.log(f"[body] (dry run) {payload}")
            return
        with self.lock:
            ws = self.ws
            if ws is None:
                return   # robot unreachable: reconnection in progress
            try:
                ws.send(json.dumps(payload))
            except Exception:  # noqa: BLE001
                if self.ws is ws:
                    self.ws = None
                    self.autonomous = False

    def status(self):
        """Real state of the robot (standing, mode, armed...) or None if
        unreachable. From the last heartbeat if it is younger than
        STATUS_FRESH_S (one HTTP connection per move lost 1.5 to 4.5s when the
        WiFi was weak, "back up" was slow to start); otherwise GET /status."""
        if self.dry_run:
            return {"standing": True, "mode": "marche", "armed": True}
        beat = self._beat_status
        if beat and time.time() - beat[0] < STATUS_FRESH_S:
            return dict(beat[1])
        try:
            return requests.get(f"{self.base}/status", timeout=1.5).json()
        except (requests.RequestException, ValueError):
            return None

    def wait_still(self, timeout=3.0):
        """Waits until the robot has finished walking (the robot refuses the
        curious gesture while it walks)."""
        if self.dry_run:
            return True
        t0 = time.time()
        while time.time() - t0 < timeout:
            if not self.telemetry.get("walking", False):
                return True
            time.sleep(0.05)
        return False

    def halted_since(self, seq):
        """True if a gamepad STOP arrived since halt_seq was seq."""
        return self.halt_seq != seq

    def abort(self):
        """Stops the current movement at once (end of a behavior, "stop")."""
        self._abort_seq += 1

    def _drive(self, seconds, lx=0.0, ly=0.0, rx=0.0):
        """Stream of stick values for `seconds` (interrupted by a gamepad STOP,
        abort() or loss of control), then sticks at zero. Returns False if
        interrupted."""
        seq, aborted = self.halt_seq, self._abort_seq

        def going():
            return self.autonomous and not self.halted_since(seq) and self._abort_seq == aborted

        end = time.time() + seconds
        while time.time() < end and going():
            self.send("rocky_sticks", quiet=True, lx=lx, ly=ly, rx=rx, ry=0.0)
            time.sleep(STICKS_PERIOD_S)
        for _ in range(3):
            self.send("rocky_sticks", quiet=True, lx=0.0, ly=0.0, rx=0.0, ry=0.0)
            time.sleep(0.05)
        return going()

    def turn(self, direction, seconds, rate):
        """Turns in place for `seconds`, then sticks at zero."""
        rx = (rate if direction == "right" else -rate) * TURN_SIGN
        self.log(f"[body] turn {direction} {seconds:.1f}s (rx={rx:+.2f})"
                 + (" (dry run)" if self.dry_run else ""))
        return self._drive(seconds, rx=rx)

    def walk(self, seconds, speed, backward=False):
        """Walks straight forward (or backward) for `seconds` (the robot
        limits the speed and duration, see autonomy.py)."""
        ly = (abs(speed) if backward else -abs(speed)) * FORWARD_SIGN
        self.log(f"[body] {'backward' if backward else 'forward'} {seconds:.1f}s (ly={ly:+.2f})"
                 + (" (dry run)" if self.dry_run else ""))
        return self._drive(seconds, ly=ly)

    def look_tilt(self, tilt, yaw=0.0, roll=0.0, back=0.0, height=0.0, nose=0.0):
        """Raises the nose (0 = flat, 1 = max tilt of the manual look), and
        turns the body with feet fixed (yaw: -1..1 of the max yaw, + = right).
        roll: -1..1, + = leans to its right; back: -1..1, torso back (+) or
        forward; height, nose: -1..1, mood postures (see
        control_modes.set_lean)."""
        self.send("rocky_look", tilt=float(tilt), yaw=float(yaw) * YAW_SIGN, roll=float(roll) * ROLL_SIGN,
                  back=float(back), height=float(height), nose=float(nose))


    def curious(self, pressed, direction=None, amount=0.0, leg=None, elevation=0.0):
        fields = {"pressed": bool(pressed)}
        if pressed and direction in ("left", "right"):
            fields.update(direction=direction, amount=float(amount))
        if pressed and leg:
            fields["leg"] = leg   # "R1" or "L1" (ignored by an older robot: R1)
        if pressed and elevation:
            fields["elevation"] = float(elevation)   # extra femur degrees (to point higher)
        self.send("curious_hold", **fields)

    def close(self):
        self._closed = True
        ws, self.ws = self.ws, None
        if ws is not None:
            try:
                ws.close()
            except Exception:  # noqa: BLE001
                pass
