# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
esp32.py -- the ESP32 and its 18 servos, simulated.

VirtualEsp32 looks like the serial port that SerialServoDriver writes to, and
does what firmware/esp32_hexapod/esp32_hexapod.ino does with each line: same
commands (S, D, C, R, K, A), same smoothing at 200 Hz, same start from the
electrical center when a channel leaves relax. The driver, the angle signs and
the text protocol are therefore the real ones.

Behind the firmware, each servo turns at a limited speed (a DS3218MG at 6 V).
"""
import threading

N = 18
SENTINEL_DEG = 999.0           # same value as the firmware: channel without torque
FIRMWARE_DT = 1.0 / 200.0
SERVO_SPEED_DEG_S = 375.0      # 0.16 s for 60 degrees (DS3218MG data sheet, 6 V, no load)


class VirtualEsp32:
    def __init__(self, start_deg=None):
        self._lock = threading.Lock()
        self._rx = b""
        self._tx = b"DBG:SETUP_OK\r\n"
        self.alpha = 0.35
        self.target = [SENTINEL_DEG] * N
        self.current = [SENTINEL_DEG] * N          # what the firmware asks of the servos
        self.shaft = list(start_deg or [0.0] * N)  # where the servos really are (servo degrees)
        self._duration = False
        self._from, self._t, self._t_end = [0.0] * N, 0.0, FIRMWARE_DT
        self.frames = 0
        self.dtr = self.rts = False

    # ------------------------------------------- what serial_driver.py uses

    def write(self, data):
        with self._lock:
            self._rx += data
            *lines, self._rx = self._rx.split(b"\n")
            for line in lines:
                self._parse(line.decode("ascii", "replace").strip())
        return len(data)

    def read(self, n=1):
        with self._lock:
            out, self._tx = self._tx[:n], self._tx[n:]
        return out

    def reset_input_buffer(self):
        with self._lock:
            self._tx = b""

    def close(self):
        pass

    # ------------------------------------------- firmware

    def _reply(self, text):
        self._tx = (self._tx + text.encode() + b"\r\n")[-4096:]

    def _parse(self, line):
        if not line:
            return
        cmd = line[0]
        try:
            args = [float(v) for v in line[1:].split()]
        except ValueError:
            return
        if cmd == "S":
            self._duration = False
            self.target[:len(args[:N])] = args[:N]
            self.frames += 1
        elif cmd == "D" and args:
            self._duration = True
            self._from = [0.0 if c >= SENTINEL_DEG else c for c in self.current]
            values = args[1:N + 1]
            self.target[:len(values)] = values
            self._t, self._t_end = 0.0, max(args[0], 1.0) / 1000.0
            self.frames += 1
        elif cmd == "C":
            self.target = [0.0] * N
        elif cmd == "R":
            self.target = [SENTINEL_DEG] * N
        elif cmd == "A" and args:
            if 0.0 <= args[0] <= 1.0:
                self.alpha = args[0]
                self._reply(f"DBG:ALPHA_OK {self.alpha:.3f}")
            else:
                self._reply("DBG:ALPHA_ERR")
        elif cmd == "K":
            # PWM calibration: nothing to calibrate here, a virtual servo is exact
            ok = len(args) == 4 and 0 <= args[0] < N and min(args[1:]) >= 0
            self._reply("DBG:K_OK" if ok else "DBG:K_ERR")

    def tick(self):
        """One pass of the firmware's 200 Hz loop, then the servos turn."""
        with self._lock:
            self._t += FIRMWARE_DT
            ratio = min(1.0, self._t / self._t_end)
            step = SERVO_SPEED_DEG_S * FIRMWARE_DT
            for i in range(N):
                if self.target[i] >= SENTINEL_DEG:
                    self.current[i] = SENTINEL_DEG
                    continue
                if self.current[i] >= SENTINEL_DEG:
                    self.current[i] = 0.0
                if self._duration:
                    self.current[i] = self._from[i] + (self.target[i] - self._from[i]) * ratio
                else:
                    self.current[i] += (self.target[i] - self.current[i]) * self.alpha
                gap = max(-90.0, min(90.0, self.current[i])) - self.shaft[i]
                self.shaft[i] += max(-step, min(step, gap))

    def powered(self, i):
        return self.target[i] < SENTINEL_DEG
