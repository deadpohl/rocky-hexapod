# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
camera.py -- the robot's camera stream, simulated: same address and format as
robot/camera_stream.py (port 8080, /stream?fps=N, MJPEG 640x480).

The images come from the 3D page (what Rocky sees in the room, or the webcam).
Without a page open, a waiting image is sent so that clients stay connected.
"""
import io
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageDraw

WIDTH, HEIGHT = 640, 480
STALE_S = 1.5
SEND_BUFFER = 32 * 1024


def waiting_image():
    im = Image.new("RGB", (WIDTH, HEIGHT), (24, 26, 30))
    ImageDraw.Draw(im).text((WIDTH // 2, HEIGHT // 2), "Rocky's camera: open the 3D page (/sim)",
                            fill=(200, 200, 200), anchor="mm")
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    return buf.getvalue()


class Camera:
    def __init__(self):
        self.cond = threading.Condition()
        self.frame, self.t = None, 0.0
        self.waiting = waiting_image()
        self.clients = 0

    def push(self, jpeg):
        if jpeg[:2] != b"\xff\xd8":
            return
        with self.cond:
            self.frame, self.t = jpeg, time.monotonic()
            self.cond.notify_all()

    def next(self):
        with self.cond:
            fresh = self.cond.wait(0.5)
            if fresh or (self.frame and time.monotonic() - self.t < STALE_S):
                return self.frame
        return self.waiting

    def serve(self, host, port):
        camera = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def do_GET(self):
                url = urlparse(self.path)
                if url.path == "/":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(b'<body style="margin:0;background:#000"><img src="/stream" '
                                     b'style="width:100%;height:100vh;object-fit:contain">')
                elif url.path == "/stream":
                    camera.stream(self, url)
                else:
                    self.send_error(404)

        server = ThreadingHTTPServer((host, port), Handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server

    def stream(self, h, url):
        try:
            fps = float(parse_qs(url.query).get("fps", ["0"])[0])
        except ValueError:
            fps = 0.0
        min_period = 1.0 / fps - 0.01 if fps > 0 else 0.0
        h.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, SEND_BUFFER)
        h.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        h.send_response(200)
        h.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        h.send_header("Cache-Control", "no-cache, private")
        # The real robot lets any page read this stream. Here it can be your
        # webcam: only pages of the same host may (the driving page on :8000).
        origin = h.headers.get("Origin")
        host = (h.headers.get("Host") or "").rsplit(":", 1)[0]
        if origin and urlparse(origin).hostname == host:
            h.send_header("Access-Control-Allow-Origin", origin)
        h.end_headers()
        self.clients += 1
        last = 0.0
        try:
            while True:
                frame = self.next()
                now = time.monotonic()
                if now - last < min_period:
                    continue
                last = now
                h.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n")
        except OSError:
            pass
        finally:
            self.clients -= 1
