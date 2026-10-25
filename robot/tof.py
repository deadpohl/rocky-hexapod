# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
tof.py -- front obstacle detector: VL53L1X under the front of the body, on
the Pi's I2C (sensor not mounted yet at the time of writing, never tested
on real hardware).

Main safety guard of Rocky's autonomy mode (see autonomy.py): when
blocked() is true, the FORWARD walk requested by Rocky is canceled on the
robot side, tick by tick; turning and backing up remain allowed to get
clear.

- A thread reads the sensor continuously (~30 Hz, see TOF_TIMING_BUDGET_MS).
- Blocks after TOF_BLOCK_READINGS readings below the threshold, clears
  after TOF_CLEAR_READINGS readings above threshold + margin (no flicker).
- Floor: the beam is narrow (4x4 ROI) and the housing tilts upward;
  calibrate_floor() (on entering autonomy mode, robot standing, clear path)
  measures where the beam hits the floor and keeps the threshold below it.
- Sensor absent or library missing: available=False, blocked() false
  (unless TOF_REQUIRED), a single message at startup. Stale readings while
  the sensor was responding: treated as blocked (caution).

Library: pip install adafruit-circuitpython-vl53l1x (Blinka is already
there, see servo_driver.py). All VL53L1X boards (Pololu, Adafruit, clones)
speak the same protocol at address 0x29.
Tuning and tests: python diagnostics/tof_diag.py
"""
import statistics
import threading
import time

import config as C

_singleton = None
_singleton_lock = threading.Lock()


class TofGuard:
    def __init__(self, sensor=None, threshold_mm=C.TOF_OBSTACLE_MM, clock=time.time):
        self.clock = clock
        self.sensor = sensor
        self.available = sensor is not None
        self.base_threshold = threshold_mm
        self.threshold = threshold_mm
        self.distance_mm = None      # last reading (None = nothing in range)
        self.last_reading = 0.0
        self.obstacle = False
        self._below = 0
        self._above = 0
        self._lock = threading.Lock()
        self.floor_mm = None

    # ------------------------------------------------------------- readings

    def feed(self, mm):
        """One reading (mm, or None = nothing in range). Separate from the
        read thread to be testable without a sensor."""
        with self._lock:
            self.distance_mm = mm
            self.last_reading = self.clock()
            if mm is not None and mm < self.threshold:
                self._below += 1
                self._above = 0
                if self._below >= C.TOF_BLOCK_READINGS and not self.obstacle:
                    self.obstacle = True
                    print(f"[TOF] Obstacle at {mm:.0f} mm, Rocky's forward walk blocked.")
            elif mm is None or mm > self.threshold + C.TOF_CLEAR_MARGIN_MM:
                self._above += 1
                self._below = 0
                if self._above >= C.TOF_CLEAR_READINGS and self.obstacle:
                    self.obstacle = False
                    print("[TOF] Path clear.")

    def blocked(self):
        if not self.available:
            return C.TOF_REQUIRED
        with self._lock:
            if self.clock() - self.last_reading > C.TOF_STALE_S:
                return True
            return self.obstacle

    def status(self):
        return {"tof_ok": self.available, "tof_mm": self.distance_mm, "obstacle": self.blocked()}

    def calibrate_floor(self, seconds=0.6):
        """Call with the robot standing, clear path: median of the readings
        is where the beam hits the floor (None = it does not see it, the
        ideal case)."""
        if not self.available:
            return
        samples = []
        end = self.clock() + seconds
        while self.clock() < end:
            samples.append(self.distance_mm)
            time.sleep(0.03)
        seen = [s for s in samples if s is not None]
        if len(seen) < len(samples) / 2:
            self.floor_mm = None
            self.threshold = self.base_threshold
            print(f"[TOF] Calibration: floor out of range, threshold {self.threshold} mm.")
            return
        floor = statistics.median(seen)
        if floor < C.TOF_MIN_FLOOR_MM:
            # Obstacle in front during calibration, or sensor tilted too far
            # down: do not lower the threshold on a doubtful reading.
            self.threshold = self.base_threshold
            print(f"[TOF] WARNING calibration: something at {floor:.0f} mm (obstacle in front, or sensor "
                  f"tilted too far towards the floor). Threshold unchanged {self.threshold} mm.")
            return
        self.floor_mm = floor
        self.threshold = min(self.base_threshold, floor - C.TOF_FLOOR_MARGIN_MM)
        print(f"[TOF] Calibration: floor seen at {floor:.0f} mm -> threshold {self.threshold:.0f} mm.")

    # ------------------------------------------------------------- hardware

    def _read_loop(self):
        while True:
            try:
                if self.sensor.data_ready:
                    cm = self.sensor.distance
                    self.sensor.clear_interrupt()
                    self.feed(None if cm is None else cm * 10.0)
                else:
                    time.sleep(0.005)
            except OSError as e:   # I2C bus glitch: retry, readings will go stale if it persists
                print(f"[TOF] Read error: {e}")
                time.sleep(0.2)


def _open_sensor():
    import board
    import busio
    import adafruit_vl53l1x
    sensor = adafruit_vl53l1x.VL53L1X(busio.I2C(board.SCL, board.SDA))
    sensor.distance_mode = 1          # short range (1.3 m), the most robust to ambient light
    sensor.timing_budget = C.TOF_TIMING_BUDGET_MS
    if hasattr(sensor, "roi_xy"):
        sensor.roi_xy = C.TOF_ROI
        if C.TOF_ROI_CENTER is not None:
            sensor.roi_center = C.TOF_ROI_CENTER
    else:
        print("[TOF] Library has no ROI setting (update adafruit-circuitpython-vl53l1x): "
              "wide beam, the floor will be seen more often.")
    sensor.start_ranging()
    return sensor


def get():
    """Single instance, started on first call."""
    global _singleton
    with _singleton_lock:
        if _singleton is None:
            sensor = None
            if C.TOF_ENABLE:
                try:
                    sensor = _open_sensor()
                    print("[TOF] VL53L1X ready.")
                except Exception as e:  # noqa: BLE001 -- absent, not wired, library missing...
                    print(f"[TOF] No sensor ({type(e).__name__}: {e})"
                          + (" -- Rocky will not move forward (TOF_REQUIRED)." if C.TOF_REQUIRED else "."))
            _singleton = TofGuard(sensor)
            if sensor is not None:
                threading.Thread(target=_singleton._read_loop, daemon=True).start()
        return _singleton
