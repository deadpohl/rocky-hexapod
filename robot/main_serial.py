# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
main_serial.py -- Pi entry point for the ESP32 real-time setup.

The Pi computes gait + IK (reuses gait.py / ik.py / Hexapod) and sends 18
angles per tick to the ESP32 over serial. The ESP32 handles the real-time
part (see esp32_hexapod.ino). Pi jitter has no effect: the ESP32 smooths and
times the motion.

Usage: python3 main_serial.py [--mock] [--port /dev/ttyUSB0]
"""

import sys
import time
_T_START = time.time()   # to measure import duration (see main)
import signal
import threading
import argparse

from main import Hexapod, MoveStopped, control_loop
from server import HexapodServer
from serial_driver import SerialServoDriver
from config import CONTROL_LOOP_HZ
import gamepad_bridge


class SerialHexapod(Hexapod):
    """Hexapod where every tick sends a serial frame after the IK."""

    def go_to_rest(self):
        super().go_to_rest()
        self.driver.commit()

    def control_step(self, dt):
        super().control_step(dt)
        # _did_output covers both walking AND holding a pose while stopped
        # (armed); after an estop (disarmed) nothing is sent, relax stays in
        # effect.
        if not self._did_output:
            return
        try:
            if self.duration_mode:
                # Mode "D" (bounded-duration interpolation, an anti-jitter
                # test): REAL dt elapsed this tick, not a fixed nominal
                # value (adapts to the Pi's actual timing).
                self._tick_driver.commit(duration_ms=max(1.0, dt * 1000.0))
            else:
                self._tick_driver.commit()
        except MoveStopped:
            pass     # emergency stop during this tick: the servos stay relaxed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--port", default=None)
    args = ap.parse_args()

    print("=" * 50)
    print("  HEXAPOD -- ESP32 real-time setup (Pi=IK, ESP32=real time)")
    print("=" * 50)
    # Startup duration of each step, printed to spot which one is slow.
    t0 = [_T_START, _T_START]

    def tick(label):
        now = time.time()
        print(f"[STARTUP] {label}: {now - t0[1]:.1f} s (total {now - t0[0]:.1f} s)")
        t0[1] = now

    tick("imports (main, server, gamepad...)")
    driver = SerialServoDriver(port=args.port, mock=args.mock)
    tick("ESP32 serial link")
    robot = SerialHexapod(driver=driver)
    robot.set_step_length(150)   # correct amplitude by default
    tick("robot")

    ctrl = threading.Thread(target=control_loop, args=(robot,), daemon=True)
    ctrl.start()
    print(f"[OK] Control loop ({CONTROL_LOOP_HZ}Hz), one serial frame per tick")

    # Autonomy mode + ToF initialized right away, in the background: this
    # used to happen on the FIRST gamepad event, inside its read loop.
    def init_autonomy():
        t = time.time()
        import autonomy
        autonomy.of(robot)
        print(f"[STARTUP] autonomy mode + ToF ready: {time.time() - t:.1f} s (in the background)")
    threading.Thread(target=init_autonomy, daemon=True).start()

    # Gamepad bridge: optional, if no gamepad is found the web control stays
    # available on its own (no blocking).
    gamepad_bridge.start(robot)
    tick("gamepad bridge started")

    def shutdown(sig, frame):
        print("\n[STOP] clean shutdown...")
        robot.emergency_stop()
        time.sleep(0.3)
        driver.relax()
        sys.exit(0)
    signal.signal(signal.SIGINT, shutdown)

    server = HexapodServer(robot)
    tick("web server ready to start")
    server.run()


if __name__ == "__main__":
    main()
