# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
eye_process.py -- the round screen, simulated. A separate process, as on the Pi.

Runs the real robot/display/display_main.py with a fake gc9a01 module: the
images meant for the SPI screen are written to stdout as raw 240x240 RGB.
Started by screen.py, not by hand.
"""
import os
import sys
import types

import numpy as np

W = H = 240
_out = os.fdopen(os.dup(1), "wb", buffering=0)
sys.stdout = sys.stderr            # the prints of the skins must not mix with the images


class GC9A01:
    def __init__(self, *_a, **_k):
        self.on = True

    def _send(self, img):
        data = memoryview((img if self.on else np.zeros_like(img)).tobytes())
        try:
            while data:
                data = data[_out.write(data):]
        except BrokenPipeError:    # the simulator stopped
            os._exit(0)

    def backlight(self, on):
        self.on = bool(on)

    def blit(self, rgb):
        self._send(np.ascontiguousarray(rgb, dtype=np.uint8))

    def blit565(self, buf):
        v = buf.astype(np.uint16)
        self._send(np.stack([(v >> 11) << 3, ((v >> 5) & 63) << 2, (v & 31) << 3], axis=-1).astype(np.uint8))

    def fill(self, color=(0, 0, 0)):
        img = np.empty((H, W, 3), np.uint8)
        img[:] = color
        self._send(img)

    def close(self):
        self.fill()


def main():
    fake = types.ModuleType("gc9a01")
    fake.GC9A01, fake.WIDTH, fake.HEIGHT = GC9A01, W, H
    sys.modules["gc9a01"] = fake
    robot = sys.argv[1]
    sys.path[:0] = [os.path.join(robot, "display"), robot]
    sys.argv = ["display_main.py"]
    import display_main
    import skin_state
    # 20 images/s: enough for the 3D view, and light on the CPU
    sys.argv += [skin_state.read_skin_name(), "20"]
    display_main.main()


if __name__ == "__main__":
    main()
