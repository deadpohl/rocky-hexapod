# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""screen.py -- starts eye_process.py and keeps its latest image, as a JPEG."""
import io
import os
import subprocess
import sys
import threading

from PIL import Image

SIZE = 240
HERE = os.path.dirname(os.path.abspath(__file__))


class Eye:
    def __init__(self, robot_dir):
        self.jpeg = None
        self.seq = 0
        self.proc = subprocess.Popen([sys.executable, os.path.join(HERE, "eye_process.py"), robot_dir],
                                     stdout=subprocess.PIPE)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        size, last = SIZE * SIZE * 3, None
        while True:
            raw = self.proc.stdout.read(size)
            if len(raw) < size:
                print("[EYE] The screen process stopped: the eye stays frozen.")
                return
            if raw == last:
                continue
            last, buf = raw, io.BytesIO()
            Image.frombytes("RGB", (SIZE, SIZE), raw).save(buf, "JPEG", quality=85)
            self.jpeg, self.seq = buf.getvalue(), self.seq + 1

    def close(self):
        self.proc.terminate()
