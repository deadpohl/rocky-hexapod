# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
serial_driver.py -- driver on the Pi side. The Pi computes the IK, the ESP32
handles real time via 2x PCA9685. ASCII protocol at 500000 baud:
  "S a0 a1 ... a17\n"  -> commit() -- 18 angles in degrees, order L1..R3 x (coxa,femur,tibia)
                          SENTINEL_DEG on a channel -> INDIVIDUAL relax of that channel
                          (the other channels in the same frame move normally)
                          ALPHA mode (exponential smoothing, firmware).
  "D dur_ms a0 ... a17\n" -> commit(duration_ms=...) -- variant: time-bounded LINEAR
                          interpolation instead of ALPHA smoothing (an anti-jitter
                          test). "S"/"D" auto-select on the firmware side, both
                          coexist without a reflash.
  "C\n"                -> center()
  "R\n"                -> relax() -- all channels (equivalent to SENTINEL_DEG everywhere)
"""

import glob
import math
import time

try:
    import serial
    HAS_SERIAL = True
except ImportError:
    print("[WARN] pyserial missing (pip install pyserial), serial driver in mock mode")
    HAS_SERIAL = False

RECONNECT_COOLDOWN_S = 2.0  # avoids spamming reconnect attempts at the control loop frequency
# Startup ping: often, on the first launch after the Pi boots, the ESP32
# does nothing (the Pi thinks the robot is standing, no servo moves;
# restarting is enough). "A 2" (ALPHA out of 0..1) changes nothing and the
# firmware always replies "DBG:ALPHA_ERR": no reply means the ESP32 is not
# running (stuck in its bootloader) -> reset via the RTS line (EN pin), DTR
# released (IO0 high = normal boot, like esptool). On startup, the firmware
# leaves all servos without torque (see setup()).
PING = b"A 2\n"
PING_REPLY = b"DBG:ALPHA"
PING_WAIT_S = 2.0           # opening the port may have reset the ESP32: ~1 s boot time
RESET_PULSE_S = 0.1

# Order of the 18 angles: MUST match esp32_hexapod.ino
ORDER = ["L1", "L2", "L3", "R1", "R2", "R3"]
JOINTS = ("coxa", "femur", "tibia")

SENTINEL_DEG = 999.0  # MUST match SENTINEL_DEG in esp32_hexapod.ino

# Direction of each servo (config.SERVO_DIR), applied only here, at the exit.
try:
    from config import SERVO_DIR as _SERVO_DIR
except ImportError:
    _SERVO_DIR = {}
DIR = [float(_SERVO_DIR.get(f"{leg}_{j}", 1)) for leg in ORDER for j in JOINTS]


def to_servo(angles):
    """Code convention -> servo: only the sign changes, never the sentinel."""
    return [a if a == SENTINEL_DEG else a * d for a, d in zip(angles, DIR)]


def _auto_port():
    for pat in ("/dev/ttyUSB*", "/dev/ttyACM*"):
        found = sorted(glob.glob(pat))
        if found:
            return found[0]
    return "/dev/ttyUSB0"


class SerialServoDriver:
    def __init__(self, port=None, baud=500000, mock=False):
        self.mock = mock or not HAS_SERIAL
        self.angles = [0.0] * 18
        self.idx = {}
        i = 0
        for leg in ORDER:
            for j in JOINTS:
                self.idx[f"{leg}_{j}"] = i
                i += 1
        self._port = port
        self._baud = baud
        self._last_reconnect_try = 0.0
        self.skipped_frames = 0      # frames refused (non-finite angle), see commit()
        self._last_skip_print = -1e9
        if not self.mock:
            port = port or _auto_port()
            self.ser = serial.Serial(port, baud, timeout=0)
            print(f"[OK] ESP32 serial link on {port} @ {baud}")
            self.wake_esp32()
        else:
            print("[MOCK] SerialServoDriver (nothing is sent)")

    def ping(self, wait_s=PING_WAIT_S):
        """True if the firmware replies (see PING)."""
        try:
            self.ser.reset_input_buffer()
            end, got, sent = time.monotonic() + wait_s, b"", 0.0
            while time.monotonic() < end:
                if time.monotonic() - sent > 0.25:   # resend: the ESP32 may still be booting
                    self.ser.write(PING)
                    sent = time.monotonic()
                got = (got + self.ser.read(256))[-512:]
                if PING_REPLY in got:
                    return True
                time.sleep(0.02)
        except (OSError, serial.SerialException):
            pass
        return False

    def reset_esp32(self):
        """Resets the ESP32 into normal mode (EN via RTS, IO0 high via DTR)."""
        self.ser.dtr = False
        self.ser.rts = True
        time.sleep(RESET_PULSE_S)
        self.ser.rts = False

    def wake_esp32(self):
        """Checks that the ESP32 replies; resets it otherwise (once)."""
        if self.ping():
            return True
        print("[SERIAL] ESP32 silent, resetting the ESP32")
        try:
            self.reset_esp32()
        except (OSError, serial.SerialException) as e:
            print(f"[SERIAL] Reset failed ({e})")
            return False
        if self.ping():
            print("[OK] ESP32 reset, it replies")
            return True
        print("[SERIAL] Warning: ESP32 still silent, servos will not move (unplug/replug its USB)")
        return False

    def _try_reconnect(self):
        """Reopens the port after a brownout/USB disconnect (undervoltage
        on the Pi side makes /dev/ttyUSB0 disappear, which used to make
        every commit() fail forever with no reconnection attempt before
        this fix). Cooldown to avoid spamming at the control loop frequency
        (up to ~100Hz) if the port stays unavailable for a while."""
        now = time.monotonic()
        if now - self._last_reconnect_try < RECONNECT_COOLDOWN_S:
            return False
        self._last_reconnect_try = now
        try:
            try:
                self.ser.close()
            except Exception:
                pass
            port = self._port or _auto_port()
            self.ser = serial.Serial(port, self._baud, timeout=0)
            print(f"[SERIAL] Reconnected on {port}")
            return True
        except Exception as e:
            print(f"[SERIAL] Reconnection failed: {e}")
            return False

    def _write(self, data):
        try:
            self.ser.write(data)
        except OSError as e:
            print(f"[SERIAL] Write error ({e}), attempting to reconnect...")
            self._try_reconnect()

    # --- compat ServoDriver ---
    def set_leg_angles(self, leg_label, coxa_deg, femur_deg, tibia_deg, smooth=True):
        self.angles[self.idx[f"{leg_label}_coxa"]]  = coxa_deg
        self.angles[self.idx[f"{leg_label}_femur"]] = femur_deg
        self.angles[self.idx[f"{leg_label}_tibia"]] = tibia_deg

    def relax_leg(self, leg_label):
        """Marks this leg (3 channels) for an INDIVIDUAL relax: stays
        without torque until a later commit() sends it a real angle again
        (the other legs are not affected)."""
        for j in JOINTS:
            self.angles[self.idx[f"{leg_label}_{j}"]] = SENTINEL_DEG

    def commit(self, duration_ms=None):
        """duration_ms=None (default): "S" command, the firmware's original
        ALPHA mode. duration_ms=<value>: "D" command, linear interpolation
        bounded to that duration (an anti-jitter test). Passing the REAL dt
        elapsed on the Pi side (not a fixed nominal value) makes the
        interpolation window adapt to the actual timing, rather than an
        assumed steady rate."""
        if self.mock:
            return
        if (duration_ms is not None and not math.isfinite(duration_ms)) or \
                not all(math.isfinite(a) for a in self.angles):
            # never send "nan"/"inf" to the firmware: drop the frame
            self.skipped_frames += 1
            now = time.monotonic()
            if now - self._last_skip_print >= 1.0:
                self._last_skip_print = now
                print(f"[SERIAL] Frame skipped: non-finite angle ({self.skipped_frames} in total)")
            return
        angles_str = " ".join(f"{a:.1f}" for a in to_servo(self.angles))
        if duration_ms is None:
            line = f"S {angles_str}\n"
        else:
            line = f"D {duration_ms:.1f} {angles_str}\n"
        self._write(line.encode())

    def center(self):
        if not self.mock:
            self._write(b"C\n")

    def relax(self):
        self.angles = [SENTINEL_DEG] * 18   # a later commit() must not wake the servos up
        if not self.mock:
            self._write(b"R\n")

    def raw(self, line):
        """Sends a raw line to the firmware (e.g. the 'K' live PWM
        calibration command, see calibration/calibrate_pwm_range.py), no \\n needed."""
        if not self.mock:
            self._write((line + "\n").encode())
