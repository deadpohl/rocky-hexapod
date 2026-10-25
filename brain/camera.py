# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
camera.py -- Rocky's camera (webcam or the robot's video stream), read
continuously, and scene-change measurement.
"""
import base64
import threading
import time

import cv2
import numpy as np


# Robustness against a weak robot WiFi link: an image older than STALE_S is
# no longer served (Rocky should not judge, or walk, on a frozen image);
# with no image for RECONNECT_S, the stream is reopened, in a loop, until it
# comes back (Pi reboot, WiFi drop...).
STALE_S = 2.0
RECONNECT_S = 3.0
TIMEOUT_MS = 5000   # opening / reading the stream: otherwise OpenCV can block for ~30s


class Camera:
    """Continuous capture in a thread: the latest frame is always available
    instantly (no stale frame stuck in the driver's buffer, a problem seen in
    rocky_chat.py)."""

    def __init__(self, source, max_side=640, log=print):
        """source: webcam index ("0") or a stream URL, e.g. the robot's
        camera stream (camera_stream.py, MJPEG) at http://<robot>:8080/stream.

        Read CONTINUOUSLY, at the stream's own rate: never throttle it.
        Capping the rate to save WiFi backfired: OpenCV buffers whatever
        arrives faster than it is read, so frames ended up 10-15s stale. To
        use less WiFi, lower the frame rate or quality on the Pi side instead
        (camera_stream.py)."""
        self.source = str(source)
        self.log = log
        self.cap = self._open()
        if not self.cap.isOpened():
            raise RuntimeError(f"camera {source} not found")
        self.max_side = max_side
        self.lock = threading.Lock()
        self.frame = None
        self.t_frame = 0.0
        self.running = True
        threading.Thread(target=self._loop, daemon=True).start()
        t = time.time()
        while self.frame is None and time.time() - t < 5:
            time.sleep(0.05)

    def _open(self):
        if self.source.isdigit():
            return cv2.VideoCapture(int(self.source), cv2.CAP_DSHOW)
        return cv2.VideoCapture(self.source, cv2.CAP_FFMPEG,
                                [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, TIMEOUT_MS, cv2.CAP_PROP_READ_TIMEOUT_MSEC, TIMEOUT_MS])

    def _loop(self):
        lost = False
        while self.running:
            try:
                ok, f = self.cap.read()
            except cv2.error:
                # "Unknown C++ exception" seen while reading the robot's
                # stream; without this safety net the thread would die and
                # Rocky would stay blind until restarted. Fall through to
                # reconnection instead.
                ok = False
                if not self.running:
                    return
            if ok:
                with self.lock:
                    self.frame, self.t_frame = f, time.time()
                if lost:
                    self.log("[cam] stream back")
                    lost = False
                continue
            time.sleep(0.05)
            if self.source.isdigit() or time.time() - self.t_frame < RECONNECT_S:
                continue
            if not lost:
                self.log("[cam] no more frames -- reconnecting to the stream in a loop (Rocky can no longer see)")
                lost = True
            self.cap.release()
            time.sleep(1.0)
            if self.running:
                self.cap = self._open()

    def age(self):
        """Seconds since the last frame received."""
        return time.time() - self.t_frame

    def latest(self):
        """Latest frame, or None if it is older than STALE_S (stream down or frozen)."""
        with self.lock:
            if self.frame is None or time.time() - self.t_frame > STALE_S:
                return None
            return self.frame.copy()

    def jpeg_b64(self, frame=None):
        """Base64 JPEG of frame (default: the latest fresh frame), or None."""
        f = self.latest() if frame is None else frame
        if f is None:
            return None
        h, w = f.shape[:2]
        s = self.max_side / max(h, w)
        if s < 1:
            f = cv2.resize(f, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return base64.b64encode(buf.tobytes()).decode("ascii") if ok else None

    def brightness(self):
        f = self.latest()
        return None if f is None else float(f.mean())

    def thumb(self):
        f = self.latest()
        if f is None:
            return None
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        return cv2.resize(g, (32, 24), interpolation=cv2.INTER_AREA).astype(np.float32)

    def close(self):
        self.running = False
        time.sleep(0.1)
        self.cap.release()


class SceneWatch:
    """Rough measure of the scene change since Rocky last looked, on a 32x24
    grayscale thumbnail.

    Thumbnails are normalized (brightness and contrast) before comparison:
    the webcam's auto-exposure keeps drifting (measured: brightness 183 ->
    152 in 10s on a still scene), which pushed a raw difference past any
    reasonable threshold. Normalized, a still scene stays around ~1.3."""

    def __init__(self, camera):
        self.camera = camera
        self.seen = None

    @staticmethod
    def _norm(thumb):
        return (thumb - thumb.mean()) / (thumb.std() + 1e-6) * 40.0

    def mark_seen(self):
        if self.camera:
            t = self.camera.thumb()
            self.seen = None if t is None else self._norm(t)

    def change(self):
        if not self.camera or self.seen is None:
            return 0.0
        now = self.camera.thumb()
        return 0.0 if now is None else float(np.mean(np.abs(self._norm(now) - self.seen)))
