# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
objects.py -- The things the user has shown Rocky, with their photo (for
example "this is my water bottle").

When you show it an object by naming it, Rocky keeps a cropped photo of the
object. To find or point at it later, this photo helps the vision module
recognize THAT object and not another one of the same color (a grey water
bottle mistaken for a grey basket; see rocky_moves LOCATE_REF_PROMPT and
SAME_PROMPT, and rocky_voice.locate).

Folder: memory/objects/ (personal, never versioned, like the memory file).
"""
import base64
import json
import os
import re
import time

import cv2
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
OBJECTS_DIR = os.path.join(SCRIPT_DIR, "memory", "objects")
CROP_MARGIN = 0.15
# Words that don't say WHICH object: "the water bottle" = "my grey water bottle"
_FILLER = {"the", "a", "an", "my", "your", "his", "her", "friend's", "fabien's", "of", "with", "small", "big",
           "little", "large"}


def _words(name):
    return {w for w in re.findall(r"[a-z']+", name.lower()) if w not in _FILLER}


def _same(a, b):
    """Same object: every word of one is contained in the other."""
    wa, wb = _words(a), _words(b)
    return bool(wa and wb) and (wa <= wb or wb <= wa)


def decode(jpeg_b64):
    """base64 JPEG -> OpenCV image."""
    return cv2.imdecode(np.frombuffer(base64.b64decode(jpeg_b64), np.uint8), cv2.IMREAD_COLOR)


def crop(frame, box, margin=CROP_MARGIN):
    """Crop of the image around the box (x0, y0, x1, y1 between 0 and 1), with
    a margin; JPEG as base64."""
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = box
    mx, my = (x1 - x0) * margin, (y1 - y0) * margin
    part = frame[int(max(0, y0 - my) * h):int(min(1, y1 + my) * h), int(max(0, x0 - mx) * w):int(min(1, x1 + mx) * w)]
    return base64.b64encode(cv2.imencode(".jpg", part, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()).decode()


class ObjectBook:
    def __init__(self, folder=OBJECTS_DIR, clock=time.time):
        self.folder = folder
        self.clock = clock
        self.items = []
        try:
            with open(os.path.join(folder, "objects.json"), encoding="utf-8") as f:
                self.items = json.load(f)["objects"]
        except (OSError, ValueError, KeyError):
            pass

    def names(self):
        return [o["name"] for o in self.items]

    def add(self, name, jpeg_b64):
        """Keep the photo of `name` (replaces one for an object with the same name)."""
        os.makedirs(self.folder, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.clock()))
        file = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] + f"_{stamp}.jpg"
        with open(os.path.join(self.folder, file), "wb") as f:
            f.write(base64.b64decode(jpeg_b64))
        self.items = [o for o in self.items if not _same(o["name"], name)]   # shown again: new photo
        self.items.append({"name": name, "file": file, "date": time.strftime("%Y-%m-%d", time.localtime(self.clock()))})
        tmp = os.path.join(self.folder, "objects.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"objects": self.items}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(self.folder, "objects.json"))

    def forget(self):
        """Start from scratch (see rocky_voice.fresh_start): the list is kept
        aside, dated; the photos stay in the folder."""
        path = os.path.join(self.folder, "objects.json")
        if os.path.exists(path):
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.clock()))
            os.replace(path, os.path.join(self.folder, f"objects.{stamp}.bak.json"))
        self.items = []

    def find(self, thing):
        """The shown object matching `thing` ("the grey water bottle" for a
        shown "the water bottle"), or None: every word of one is in the
        other; the most recent one wins."""
        for o in reversed(self.items):
            if _same(o["name"], thing):
                return o
        return None

    def reference(self, thing):
        """Photo (base64 JPEG) of the matching shown object, or None."""
        o = self.find(thing)
        if not o:
            return None
        try:
            with open(os.path.join(self.folder, o["file"]), "rb") as f:
                return base64.b64encode(f.read()).decode()
        except OSError:
            return None
