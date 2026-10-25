# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
camera_stream.py - MJPEG stream from the Pi camera, viewable in a browser.
Usage: python3 camera_stream.py
Access: http://<pi_ip>:8080

Warning: system dependency, NOT the venv: picamera2 relies on libcamera
built for the system python3 (like spidev/lgpio for the display, see
display/gc9a01.py). Install via `sudo apt install python3-picamera2`, never
`pip install` in the venv (the pip package exists but usually cannot find
the system libcamera bindings). Run with `/usr/bin/python3`, not
`venv/bin/python` (see hexapod-camera.service).

Camera: Waveshare IMX219-120 (wide angle, lent by the rover project).
Auto-detection does not see it ("No cameras available", even though its LED
lights up): in /boot/firmware/config.txt, camera_auto_detect=0 and
dtoverlay=imx219 (backup: config.txt.bak_20261009_cam). To go back to an
official camera, set camera_auto_detect=1 again and remove that line.
"""

import io
import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from picamera2 import Picamera2
from picamera2.encoders import MJPEGEncoder
from picamera2.outputs import FileOutput
from libcamera import Transform

PORT = 8080
# 1280x720@30 caused heavy lag over WiFi, reduced to 640x480@20. 800x600 was
# tried for better REC quality but still lagged (stutter + 2s delay) on a
# phone over WiFi. Back to 640x480: the live feed (driving) comes before
# recording quality, as long as both share the same stream. The REC bitrate
# (drive.html, videoBitsPerSecond) keeps its own gain, independent of the
# stream resolution.
WIDTH = 640
HEIGHT = 480
FPS = 20
# Lag of 10-15s on Rocky's side (PC) over weak WiFi, with the driving page
# open at the same time (two full streams). Three settings:
# - explicit BITRATE (bits/s): without it (None) picamera2 picks one based
#   on resolution and frame rate. 1.2 Mbit/s gave 5.4 KB/image, blocky and
#   unusable for Rocky's vision.
# - bounded TCP send buffer (SEND_BUFFER): otherwise Linux grows it up to
#   several MB when WiFi struggles, piling up that many seconds of stale
#   images. Bounded, writes block quickly and the /stream loop skips
#   intermediate frames: smoothness is lost, not freshness.
# - /stream?fps=N: per-client frame rate (Rocky only needs ~10 images/s,
#   the driving page keeps 20).
BITRATE = None
# At 640x480, picamera2 uses the IMX219's 640x480 sensor mode, which only
# reads a central crop (~40% of the width): the 120 deg wide angle was lost.
# Mode 1640x1232 = full field of view (pixels binned by 2), downscaled to
# 640x480 by the Pi's ISP: same stream, full field of view.
SENSOR_SIZE = (1640, 1232)
SEND_BUFFER = 32 * 1024


class StreamOutput(io.BufferedIOBase):
    def __init__(self):
        self.frame = None
        self.condition = threading.Condition()

    def write(self, buf):
        with self.condition:
            self.frame = buf
            self.condition.notify_all()


output = StreamOutput()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # silence HTTP logs

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == '/':
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.end_headers()
            self.wfile.write(b"""
<html><body style="margin:0;background:#000">
<img src="/stream" style="width:100%;height:100vh;object-fit:contain">
</body></html>""")
        elif url.path == '/stream':
            try:
                fps = float(parse_qs(url.query).get('fps', ['0'])[0])
            except ValueError:
                fps = 0.0
            # 10ms margin: at 20 images/s and fps=10, exactly every other
            # image (without margin, jitter made it skip one in three).
            min_period = 1.0 / fps - 0.01 if fps > 0 else 0.0
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, SEND_BUFFER)
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.send_response(200)
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
            self.send_header('Cache-Control', 'no-cache, private')
            # Without this header, the hidden <canvas> in drive.html that
            # redraws this stream (for REC recording) becomes "tainted":
            # the stream runs on port 8080, the page on port 8000, so the
            # browser sees it as cross-origin. MediaRecorder then produces
            # an empty/invalid recording, with no visible error.
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            last = 0.0
            try:
                while True:
                    with output.condition:
                        output.condition.wait()
                        frame = output.frame
                    now = time.monotonic()
                    if now - last < min_period:
                        continue
                    last = now
                    self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')
            except Exception:
                pass
        else:
            self.send_error(404)


def main():
    # If the camera is intentionally unplugged, Picamera2() used to raise a
    # deep IndexError in the lib (empty global_camera_info()), and the
    # systemd service (Restart=on-failure) would crash-loop (every ~3s,
    # observed 168+ times). Check the precondition explicitly and exit
    # cleanly (code 0 = no restart) rather than letting it crash.
    if not Picamera2.global_camera_info():
        print("[ERROR] No camera detected (cable unplugged or module missing), "
              "clean shutdown, no restart loop. Plug it back in and restart "
              "the service (sudo systemctl restart hexapod-camera.service).")
        return
    cam = Picamera2()

    def make_config(full_fov):
        return cam.create_video_configuration(
            main={"size": (WIDTH, HEIGHT), "format": "RGB888"},
            **({"raw": {"size": SENSOR_SIZE}} if full_fov else {}),
            controls={"FrameRate": FPS},
            # Module mounted upside down: 180 deg rotation on the sensor
            # side (not in CSS) so the live stream AND recordings (canvas
            # capture in drive.html) are both correct without duplicating
            # the flip.
            transform=Transform(hflip=True, vflip=True),
        )

    try:
        cam.configure(make_config(True))
        print(f"[OK] Sensor at {SENSOR_SIZE[0]}x{SENSOR_SIZE[1]} (full field of view)")
    except Exception as e:  # different sensor, memory... : fall back to the old setting
        print(f"[CAM] mode {SENSOR_SIZE} refused ({e}), using default mode")
        cam.configure(make_config(False))
    cam.start_recording(MJPEGEncoder(bitrate=BITRATE) if BITRATE else MJPEGEncoder(), FileOutput(output))
    print(f"[OK] Stream available at http://{socket.gethostname()}.local:{PORT}")
    # ThreadingHTTPServer, NOT HTTPServer: /stream never returns (infinite
    # loop), with a single-threaded server the first client on /stream
    # would block EVERY other request (even /) for good.
    server = ThreadingHTTPServer(('', PORT), Handler)
    server.daemon_threads = True
    try:
        server.serve_forever()
    finally:
        cam.stop_recording()


if __name__ == "__main__":
    main()
