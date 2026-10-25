# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
custom_skin_state.py -- Persistent state of the "custom" skin (solid color or
fixed image), same JSON file approach as skin_state.py/display_state.py.
Written by server.py (dedicated web page, see templates/skin_custom.html),
read by display/skins.py::CustomSkin on every frame to switch live without
restarting the display process.

Goal: avoid writing a new Python skin for every costume idea (solid color,
B1 droid head...) -- a generic skin controllable from the web covers most
cases; a real dedicated (animated) skin is reserved for ideas that actually
need it (see HalSkin/ScannerSkin).
"""
import json
import os
import time

STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".custom_skin_state.json")
IMAGE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".custom_skin_image.png")
DEFAULT_COLOR = (0, 120, 255)


def _write(mode, color):
    r, g, b = (max(0, min(255, int(v))) for v in color)
    with open(STATE_PATH, "w") as f:
        json.dump({"mode": mode, "color": [r, g, b], "ts": time.time()}, f)


def write_color(rgb):
    """Set the solid color AND switch to color mode (an uploaded image is
    not erased, just not displayed until use_image() switches back to it)."""
    _write("color", rgb)


def use_image():
    """Switch to image mode -- the image itself was already written to
    IMAGE_PATH by server.py at upload time, before this call."""
    _write("image", read_state()["color"])


def clear_image():
    """Switch back to color mode -- the image stays on disk (not erased),
    just ignored, in case the user wants to go back to it without
    re-uploading."""
    _write("color", read_state()["color"])


def has_image():
    return os.path.exists(IMAGE_PATH)


def read_state():
    # Same precaution as skin_state.py/display_state.py: a concurrent reader
    # (60fps) can hit an empty file while it is being written -- fall back
    # to the default color instead of crashing.
    if not os.path.exists(STATE_PATH):
        return {"mode": "color", "color": list(DEFAULT_COLOR)}
    try:
        with open(STATE_PATH) as f:
            d = json.load(f)
            mode = d.get("mode", "color")
            color = d.get("color", list(DEFAULT_COLOR))
            if mode == "image" and not has_image():
                mode = "color"   # no image was ever uploaded/it was deleted -- clean fallback
            return {"mode": mode, "color": color}
    except (json.JSONDecodeError, OSError):
        return {"mode": "color", "color": list(DEFAULT_COLOR)}
