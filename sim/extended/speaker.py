# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
speaker.py -- the robot's speaker, simulated: same port and format as
robot/rocky_audio_sink.py (TCP 8091, 16-bit mono PCM at 24 kHz).

Played on this computer when sounddevice is installed, only measured otherwise.
"""
import array
import socket
import threading

RATE = 24000


class Speaker:
    def __init__(self, play=True):
        self.level, self.connected, self.received_s = 0.0, False, 0.0
        self.sd = None
        if play:
            try:
                import sounddevice
                self.sd = sounddevice
            except (ImportError, OSError) as e:
                print(f"[SPEAKER] No sound ({e}): pip install sounddevice to hear Rocky's voice.")

    def serve(self, host, port):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((host, port))
        srv.listen(1)
        threading.Thread(target=self._loop, args=(srv,), daemon=True).start()
        return srv

    def _loop(self, srv):
        while True:
            conn, _ = srv.accept()
            conn.settimeout(5.0)
            self.connected = True
            print("[SPEAKER] The brain is connected.")
            try:
                self._play(conn)
            except OSError as e:
                print(f"[SPEAKER] Connection dropped ({e})")
            finally:
                conn.close()
                self.connected, self.level = False, 0.0

    def _play(self, conn):
        out = None
        if self.sd:
            try:
                out = self.sd.RawOutputStream(samplerate=RATE, channels=1, dtype="int16")
                out.start()
            except Exception as e:  # noqa: BLE001 -- no output device: keep receiving, silently
                print(f"[SPEAKER] No sound output: {e}")
                out = None
        carry = b""
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    return
                data = carry + data
                cut = len(data) - len(data) % 2
                data, carry = data[:cut], data[cut:]
                pcm = array.array("h", data)
                if pcm:
                    self.level = max(max(pcm), -min(pcm)) / 32768.0
                    self.received_s += len(pcm) / RATE
                if out:
                    out.write(data)
        finally:
            if out:
                out.close()
