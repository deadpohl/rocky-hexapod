# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
motion.py -- What moves in the image, so Rocky's eyes follow it when there
is no face (a rolling ball, the cat, your hand). No AI: difference between
two successive downscaled frames.

Only while Rocky stands still (otherwise everything moves):
rocky_voice.motion_loop calls reset() as soon as he moves.
"""
import cv2
import numpy as np

SIZE = (80, 60)         # downscaled image (width, height)
DIFF = 25               # gray difference (0..255) that counts as motion
MIN_FRAC = 0.004        # less than this share of the image: noise
MAX_FRAC = 0.25         # more: the light or the camera changed, not an object


class MotionWatch:
    def __init__(self):
        self.prev = None

    def reset(self):
        self.prev = None

    def update(self, frame):
        """BGR image -> center (x, y), between 0 and 1, of what moved since
        the previous image, or None."""
        small = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(frame, SIZE, interpolation=cv2.INTER_AREA),
                                              cv2.COLOR_BGR2GRAY), (5, 5), 0)
        prev, self.prev = self.prev, small
        if prev is None:
            return None
        moved = cv2.absdiff(small, prev) > DIFF
        frac = moved.mean()
        if not MIN_FRAC <= frac <= MAX_FRAC:
            return None
        ys, xs = np.nonzero(moved)
        return float(xs.mean() + 0.5) / SIZE[0], float(ys.mean() + 0.5) / SIZE[1]
