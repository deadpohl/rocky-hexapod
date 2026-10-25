# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
room.py -- Rocky notices what changed in the room from one day to the next:
"Chair moved!", "New box!".

During its look-around turns, every view is kept (memory/room/, never
versioned). Later (at least MIN_AGE_S after), a new view is compared to the
older ones: the same view is matched by feature points (ORB + homography,
since the robot is never exactly in the same spot), the two are overlaid,
and the changed fraction of the image is measured. If it is significant, the
LLM gets both images and comments in its own way (or stays quiet if it is
only the lighting).

Pure module (OpenCV, no LLM or robot): tested on PC.
"""
import json
import os
import time

import cv2
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOM_DIR = os.path.join(SCRIPT_DIR, "memory", "room")
MIN_AGE_S = 2 * 3600       # a view from the same session does not count as "before"
MAX_VIEWS = 80             # views kept (the oldest ones drop off)
WIDTH = 320                # comparison on a downscaled image
MIN_INLIERS = 25           # matching points to call it "the same view"
CHANGED_MIN = 0.04         # changed fraction of the image worth mentioning...
CHANGED_MAX = 0.55         # ... beyond this, it is the lighting or a different view


def jpeg_b64(frame, max_side=640):
    """Like camera.Camera.jpeg_b64, for the "before" image sent to the LLM."""
    import base64
    h, w = frame.shape[:2]
    s = max_side / max(h, w)
    if s < 1:
        frame = cv2.resize(frame, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    return base64.b64encode(cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()).decode()


def _small(frame):
    h, w = frame.shape[:2]
    g = cv2.cvtColor(cv2.resize(frame, (WIDTH, int(h * WIDTH / w)), interpolation=cv2.INTER_AREA),
                     cv2.COLOR_BGR2GRAY)
    return g


class RoomMemory:
    def __init__(self, folder=ROOM_DIR, clock=time.time):
        self.folder = folder
        self.clock = clock
        self.index_path = os.path.join(folder, "index.json")
        self.views = []   # [{"file", "t"}]
        try:
            with open(self.index_path, encoding="utf-8") as f:
                self.views = json.load(f)
        except (OSError, ValueError):
            pass
        self.orb = cv2.ORB_create(1000)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        self._cache = {}   # file -> (small image, keypoints, descriptors)

    def _features(self, gray):
        kp, des = self.orb.detectAndCompute(gray, None)
        return kp, des

    def _load(self, view):
        if view["file"] not in self._cache:
            img = cv2.imread(os.path.join(self.folder, view["file"]))
            if img is None:
                return None
            g = _small(img)
            self._cache[view["file"]] = (img, g, *self._features(g))
        return self._cache[view["file"]]

    def add(self, frame):
        """Keep this view for the following days."""
        os.makedirs(self.folder, exist_ok=True)
        t = self.clock()
        stem = time.strftime("%Y%m%d-%H%M%S", time.localtime(t))
        k = 0
        while os.path.exists(os.path.join(self.folder, f"{stem}_{k:02d}.jpg")):
            k += 1
        name = f"{stem}_{k:02d}.jpg"
        cv2.imwrite(os.path.join(self.folder, name), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        self.views.append({"file": name, "t": t})
        for old in self.views[:-MAX_VIEWS]:
            try:
                os.remove(os.path.join(self.folder, old["file"]))
            except OSError:
                pass
            self._cache.pop(old["file"], None)
        self.views = self.views[-MAX_VIEWS:]
        with open(self.index_path, "w", encoding="utf-8") as f:
            json.dump(self.views, f)

    def find_change(self, frame):
        """Compare the view to earlier ones (at least MIN_AGE_S old). Returns
        None, or {"before": the earlier image, "t": its time, "changed":
        changed fraction, "inliers": matching points}."""
        g = _small(frame)
        kp, des = self._features(g)
        if des is None or len(kp) < MIN_INLIERS:
            return None   # bare wall: nothing recognizable
        best = None
        for view in self.views:
            if self.clock() - view["t"] < MIN_AGE_S:
                continue
            loaded = self._load(view)
            if loaded is None or loaded[3] is None:
                continue
            img0, g0, kp0, des0 = loaded
            pairs = [m for m, n in (p for p in self.matcher.knnMatch(des0, des, k=2) if len(p) == 2)
                     if m.distance < 0.75 * n.distance]
            if len(pairs) < MIN_INLIERS:
                continue
            src = np.float32([kp0[m.queryIdx].pt for m in pairs])
            dst = np.float32([kp[m.trainIdx].pt for m in pairs])
            H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
            inliers = int(mask.sum()) if mask is not None else 0
            if H is not None and inliers >= MIN_INLIERS and (best is None or inliers > best[0]):
                best = (inliers, view, img0, g0, H)
        if best is None:
            return None
        inliers, view, img0, g0, H = best
        h, w = g.shape
        warped = cv2.warpPerspective(g0, H, (w, h))
        valid = cv2.warpPerspective(np.full_like(g0, 255), H, (w, h)) > 0
        valid = cv2.erode(valid.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        if valid.mean() < 0.4:
            return None   # too little overlap to judge

        def norm(x):   # automatic exposure: compare normalized images
            x = cv2.GaussianBlur(x.astype(np.float32), (0, 0), 2)
            m, s = x[valid].mean(), x[valid].std() + 1e-6
            return (x - m) / s

        diff = (np.abs(norm(g) - norm(warped)) > 0.9) & valid
        diff = cv2.morphologyEx(diff.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)) > 0
        changed = float(diff.sum()) / float(valid.sum())
        if not CHANGED_MIN <= changed <= CHANGED_MAX:
            return None
        ys, xs = np.nonzero(diff)
        return {"before": img0, "t": view["t"], "changed": round(changed, 3), "inliers": inliers,
                "where": where(xs.mean() / w, ys.mean() / h)}


def where(x, y):
    """Position (0..1) -> "bottom left part", "center"..."""
    col = "left" if x < 0.36 else "right" if x > 0.64 else ""
    row = "top" if y < 0.36 else "bottom" if y > 0.64 else ""
    return f"{row} {col}".strip() + " part" if row or col else "center"
