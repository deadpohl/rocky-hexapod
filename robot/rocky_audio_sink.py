# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
rocky_audio_sink.py -- Rocky's voice played by the Pi.

Rocky (PC, see brain/voice_core.RobotPlayer) sends its voice to the Pi over
WiFi, continuously and in real time (including silences, as exact zeros):
raw 16-bit mono PCM at 24 kHz, over a TCP connection (port PORT). The Pi
plays it on its default audio output, the JBL Go 3 over Bluetooth

What the JBL Go 3 requires:
- STEREO: a mono aplay makes BlueALSA (4.3.1) switch to mono SBC, which the
  JBL will not play (it drops after 20s). So the voice is duplicated on
  both channels;
- a CONTINUOUS stream: it never responds to an A2DP pause (AVDTP Suspend)
  and drops ~20s later. So aplay stays open as long as Rocky is connected,
  and for LINGER_S after (a Rocky WiFi dropout lasts a few seconds), with
  silence.

The JBL is managed by a separate thread (class Jbl): looking for it
(Connect over D-Bus, up to 10s) never blocks reception. Before this, voice
data piled up during that time and played back late, and Rocky, unable to
send any more, would close and reopen the connection in a loop (a fresh JBL
page call each time, saturating the Bluetooth radio used by the gamepad).
- JBL off or out of range: the sound is dropped. It reconnects to the Pi by
  itself when turned on; we only call it ourselves every PAGE_EVERY_S (a
  page call occupies the radio for several seconds, at the gamepad's
  expense).
- Lag behind Rocky (WiFi gap, Bluetooth stall): caught up by skipping
  silence beyond MAX_AHEAD_S, otherwise it would stay behind forever.

Only one Rocky connection at a time; if it disconnects, wait for the next.

Service: hexapod-rocky-audio.service (starts with the Pi, independent of
main_serial). Log: journalctl -u hexapod-rocky-audio.
"""
import array
import socket
import subprocess
import threading
import time

import robot_settings

PORT = 8091
RATE = 24000
JBL_MAC = robot_settings.get("SPEAKER_MAC", "")   # see jbl_reconnect.sh
CHECK_S = 2.0          # is the JBL connected? (D-Bus property, no radio use)
PAGE_EVERY_S = 20.0    # call it ourselves (Connect) at most this often
LINGER_S = 30.0        # stream kept open (silence) after Rocky leaves
RECV_TIMEOUT_S = 5.0   # Rocky sends even its silences: nothing for 5s = dead connection
MAX_AHEAD_S = 0.4      # tolerated lead over real time (0.2s aplay buffer + margin)
SILENCE_S = 0.1
# 0.2s buffer: absorbs small WiFi gaps without delaying the voice too much.
APLAY = ["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "2", "--buffer-time=200000"]


def to_stereo(mono):
    """16-bit mono PCM -> same sound on both channels."""
    a = array.array("h", mono)
    st = array.array("h", bytes(4 * len(a)))
    st[0::2] = a
    st[1::2] = a
    return st.tobytes()


SILENCE = to_stereo(bytes(2 * int(RATE * SILENCE_S)))


def log(msg):
    print(f"[rocky-audio] {msg}", flush=True)


def _busctl(*args, timeout=3):
    try:
        return subprocess.run(["busctl", *args], capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def jbl_path():
    """D-Bus object for the JBL (/org/bluez/hciN/dev_...), on the
    controller it is paired with, or None. The JBL is on the USB dongle and
    the gamepad on the Pi's onboard chip (each chip used to crash with
    both), and bluetoothctl info/connect only talks to the default
    controller (the onboard chip)."""
    if not JBL_MAC:
        return None
    dev = "/dev_" + JBL_MAC.replace(":", "_")
    for path in (p.strip() for p in _busctl("tree", "--list", "org.bluez").splitlines()):
        if path.endswith(dev) and "true" in _busctl("get-property", "org.bluez", path, "org.bluez.Device1", "Paired"):
            return path
    return None


def jbl_connected():
    path = jbl_path()
    return bool(path) and "true" in _busctl("get-property", "org.bluez", path, "org.bluez.Device1", "Connected")


def page_jbl():
    path = jbl_path()
    if path:
        _busctl("--timeout=10", "call", "org.bluez", path, "org.bluez.Device1", "Connect", timeout=12)


def start_player():
    """aplay towards the JBL (already connected), or None if it refuses."""
    p = subprocess.Popen(APLAY, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(0.3)
    if p.poll() is not None:
        log(f"aplay refused: {p.stderr.read().decode(errors='replace').strip()[:200]}")
        return None
    return p


def stop_player(p):
    if p is None:
        return
    try:
        p.stdin.close()
    except OSError:
        pass
    p.terminate()
    try:
        p.wait(timeout=2)
    except subprocess.TimeoutExpired:
        p.kill()


class Jbl:
    """aplay towards the JBL, opened and monitored by a separate thread.
    System functions are injectable for tests (no sound)."""

    def __init__(self, connected=jbl_connected, page=page_jbl, start=start_player, stop=stop_player,
                 clock=time.time, sleep=time.sleep):
        self.connected, self.page, self.start, self.stop = connected, page, start, stop
        self.clock, self.sleep = clock, sleep
        self.lock = threading.Lock()   # writes to aplay, and player swaps
        self.player = None
        self.t_open = self.played = 0.0
        self.rocky = False
        self.t_rocky_gone = -LINGER_S
        self.last_page = -PAGE_EVERY_S
        self.last_check = -CHECK_S
        self.warned = False

    def run(self):
        while True:
            self.sleep(self.tick())

    def tick(self):
        """One monitoring pass; returns the wait before the next one."""
        now = self.clock()
        p = self.player
        if p is not None and p.poll() is not None:
            log("JBL dropped, discarding sound until it comes back")
            self._close()
            p = None
        wanted = self.rocky or now - self.t_rocky_gone < LINGER_S
        if p is not None and not wanted:
            log("Rocky gone, JBL released")
            self._close()
            return CHECK_S
        if p is not None:
            if not self.rocky:
                self.write(SILENCE, True, SILENCE_S)   # continuous stream, otherwise the JBL drops
                return SILENCE_S
            return CHECK_S
        if not wanted or now - self.last_check < CHECK_S:
            return min(CHECK_S, 0.5)
        self.last_check = now
        if not self.connected():
            if now - self.last_page < PAGE_EVERY_S:
                return CHECK_S
            self.last_page = now
            self.page()
            if not self.connected():
                if not self.warned:
                    log("JBL unreachable (off, out of range, or connected to the PC?), sound dropped; it "
                        f"comes back by itself when turned on, otherwise a new call every {PAGE_EVERY_S:.0f} s")
                    self.warned = True
                return CHECK_S
            self.sleep(1.0)   # BlueALSA opens the A2DP profile
        p = self.start()
        if p is None:
            return CHECK_S
        with self.lock:
            self.player, self.t_open, self.played = p, self.clock(), 0.0
        self.warned = False
        log("Rocky's voice -> JBL")
        return CHECK_S

    def _close(self):
        with self.lock:
            p, self.player = self.player, None
        self.stop(p)

    def write(self, data, silent, secs):
        """Gives `secs` seconds of sound (stereo) to aplay; dropped without
        a JBL."""
        with self.lock:
            p = self.player
            if p is None:
                return
            if silent and self.played - (self.clock() - self.t_open) > MAX_AHEAD_S:
                return   # behind Rocky: catch up on the silence
            try:
                p.stdin.write(data)
                p.stdin.flush()
                self.played += secs
            except (BrokenPipeError, OSError):
                pass   # aplay dead: tick() will notice


def handle(conn, jbl):
    carry = b""
    jbl.rocky = True
    try:
        while True:
            data = conn.recv(4096)
            if not data:
                return
            data = carry + data
            cut = len(data) - len(data) % 2   # never cut a sample in half
            data, carry = data[:cut], data[cut:]
            jbl.write(to_stereo(data), not data.strip(b"\x00"), len(data) / (2 * RATE))
    finally:
        jbl.rocky = False
        jbl.t_rocky_gone = time.time()


def main():
    jbl = Jbl()
    threading.Thread(target=jbl.run, daemon=True).start()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", PORT))
    srv.listen(1)
    log(f"waiting for Rocky on port {PORT}")
    while True:
        conn, addr = srv.accept()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn.settimeout(RECV_TIMEOUT_S)   # WiFi cut without a connection close: do not wait forever
        log(f"Rocky connected ({addr[0]})")
        try:
            handle(conn, jbl)
        except OSError as e:
            log(f"connection dropped ({e})")
        finally:
            conn.close()
        log("Rocky disconnected")


if __name__ == "__main__":
    main()
