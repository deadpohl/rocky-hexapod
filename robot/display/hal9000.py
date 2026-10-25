# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
hal9000.py -- Animated HAL 9000 eye on the round GC9A01 screen.

- Glowing red lens on black background, warm white pupil at the center.
- "Breathing": slow pulsation of intensity (cycle ~4 s).
- Steerable gaze: set_gaze(x, y) with x, y in [-1, 1]; the pupil slides
  smoothly toward the aimed direction -> used to "follow" when the robot
  turns.
- set_mood(intensity): modulates overall intensity (calm <-> alert).
- Run standalone -> idle demo: breathes + glances around.

100% numpy rendering (smooth gradient), pushed as RGB565.
Runs with the SYSTEM python3 (spidev/lgpio/numpy installed via apt), not
the venv.
"""
import math
import time
import numpy as np

from gc9a01 import GC9A01, WIDTH, HEIGHT

CX, CY = WIDTH / 2.0, HEIGHT / 2.0
LENS_R = 112.0          # red lens radius (px); leaves a thin black border
MAX_GAZE = 55.0         # max pupil offset (px) -- 34 felt too timid in practice
GAZE_SLEW = 0.18        # 0..1: gaze slide speed (higher = livelier)

# Coordinate grids precomputed once (float32)
_Y, _X = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)

# Gaussian constants (in squared distance, avoids any sqrt). float32.
_K_CORE = np.float32(-1.0 / (13.0 ** 2))   # warm white pupil
_K_GLOW = np.float32(-1.0 / (46.0 ** 2))   # red halo

# Pupil/halo gaussians PRECOMPUTED on an enlarged canvas: every frame crops
# a 240x240 window shifted by the gaze -> no exp() per frame.
_PAD = int(math.ceil(MAX_GAZE)) + 1
_BY, _BX = np.mgrid[0:HEIGHT + 2 * _PAD, 0:WIDTH + 2 * _PAD].astype(np.float32)
_BD2 = (_BX - (CX + _PAD)) ** 2 + (_BY - (CY + _PAD)) ** 2
_BIG_CORE = np.exp(_BD2 * _K_CORE).astype(np.float32)
_BIG_GLOW = np.exp(_BD2 * _K_GLOW).astype(np.float32)
del _BY, _BX, _BD2

# Curved eyelid with fixed corners: follows the eye's circle arc, scaled.
# _ARCTOP[x] = height of the eye's edge above the center, for each column.
_ROW = np.arange(HEIGHT, dtype=np.float32).reshape(HEIGHT, 1)
_XX = np.arange(WIDTH, dtype=np.float32) - CX
_ARCTOP = np.sqrt(np.clip(LENS_R * LENS_R - _XX * _XX, 0.0, None)).reshape(1, WIDTH).astype(np.float32)
del _XX


class Hal9000:
    def __init__(self, dev=None, **kw):
        self.dev = dev if dev is not None else GC9A01(**kw)
        edge = np.clip((LENS_R - np.hypot(_X - CX, _Y - CY)) / 6.0, 0.0, 1.0)
        self._edge = edge.astype(np.float32)          # antialiased border (fixed)
        self._base_r = np.float32(62.0) * self._edge  # precomputed lens background
        self._base_g = np.float32(8.0) * self._edge
        self._base_b = np.float32(2.0) * self._edge
        self._img = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)  # reused buffer
        self._swap = bool(getattr(self.dev, "swap_rb", False))
        self._okey = None             # last gaze offset (cache)
        self._ur = self._ug = self._ub = None  # cached unmodulated colors
        self._gx = self._gy = 0.0     # gaze target -1..1
        self._cx = self._cy = 0.0     # current (smoothed) gaze
        self.intensity = 1.0          # global multiplier (mood)
        self.lid = 1.0                # eyelid: 1=open, 0=closed (blink/sleep)
        self.gaze_slew = 0.35         # gaze movement speed (0..1, higher = livelier)
        # breathing (tunable): intensity oscillates between breath_lo and breath_lo+breath_amp
        self.breath_lo = 0.78
        self.breath_amp = 0.22
        self.breath_period = 3.0      # seconds per cycle

    def set_gaze(self, x, y):
        self._gx = max(-1.0, min(1.0, x))
        self._gy = max(-1.0, min(1.0, y))

    def set_mood(self, intensity):
        self.intensity = max(0.0, min(1.5, intensity))

    def _frame565(self, breath):
        # gaze movement (tunable speed -> sharp saccades or slow glide)
        self._cx += (self._gx - self._cx) * self.gaze_slew
        self._cy += (self._gy - self._cy) * self.gaze_slew
        # crop the precomputed gaussians at the gaze offset (views, no copy)
        ox = int(round(self._cx * MAX_GAZE))
        oy = int(round(self._cy * MAX_GAZE))
        key = (ox, oy)
        if key != self._okey:
            # gaze moved -> recompute unmodulated colors (the bulk of the work)
            self._okey = key
            r0, c0 = _PAD - oy, _PAD - ox
            core = _BIG_CORE[r0:r0 + HEIGHT, c0:c0 + WIDTH]
            glow = _BIG_GLOW[r0:r0 + HEIGHT, c0:c0 + WIDTH]
            ge = glow * self._edge
            ur = self._base_r + np.float32(200.0) * ge + np.float32(255.0) * core
            ug = self._base_g + np.float32(38.0) * ge + np.float32(225.0) * core
            ub = self._base_b + np.float32(6.0) * ge + np.float32(150.0) * core
            if self._swap:
                ur, ub = ub, ur
            self._ur, self._ug, self._ub = ur, ug, ub

        # per frame: pulsation (amp) + eyelid (lid) -> scaling + 565 pack
        amp = np.float32(self.intensity * breath)
        lid = self.lid
        if lid >= 0.999:
            scale = amp                       # eye open: plain scalar
        else:
            # eyelid edge = eye's arc scaled (corners fixed at mid-height)
            #   lid=1 -> edge follows the TOP of the eye (nothing masked)
            #   lid=0 -> edge follows the BOTTOM of the eye (all masked)
            edge = CY - _ARCTOP * np.float32(2.0 * lid - 1.0)     # (1,WIDTH)
            lidmask = np.clip((_ROW - edge) * np.float32(0.28), 0.0, 1.0)
            scale = lidmask * amp             # (HEIGHT,WIDTH): curved mask
        ri = np.clip(self._ur * scale, 0, 255).astype(np.uint16)
        gi = np.clip(self._ug * scale, 0, 255).astype(np.uint16)
        bi = np.clip(self._ub * scale, 0, 255).astype(np.uint16)
        return ((ri & 0xF8) << 8) | ((gi & 0xFC) << 3) | (bi >> 3)

    def render(self, t):
        breath = self.breath_lo + self.breath_amp * (
            0.5 + 0.5 * math.sin(t * 2.0 * math.pi / self.breath_period))
        self.dev.blit565(self._frame565(breath))

    def close(self):
        self.dev.close()


def _demo(fps=60):
    hal = Hal9000()
    print(f">>> HAL online ({fps} fps target). Ctrl+C to turn off.")
    dt = 1.0 / fps
    t0 = time.monotonic()
    nd = t0 + dt
    next_glance = 2.0
    try:
        while True:
            t = time.monotonic() - t0
            if t >= next_glance:
                # deterministic pseudo-random glances (no random module)
                ang = (t * 97.0) % (2 * math.pi)
                mag = 0.35 + 0.55 * ((t * 0.37) % 1.0)
                hal.set_gaze(mag * math.cos(ang), mag * math.sin(ang))
                next_glance = t + 1.6 + 1.8 * ((t * 0.13) % 1.0)
            hal.render(t)
            now = time.monotonic()
            if nd - now > 0:
                time.sleep(nd - now)   # pacing; if rendering overruns, run flat out
            nd += dt
    except KeyboardInterrupt:
        pass
    finally:
        hal.close()
        print("\nHAL offline.")


if __name__ == "__main__":
    _demo()
