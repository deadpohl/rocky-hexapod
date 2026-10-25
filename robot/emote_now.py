# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
emote_now.py -- the emote currently playing, so the screen can react to it
(the "rocky" skin frowns during aggressive emotes).
Written by main.py (play_emote, gamepad like Rocky), read by display/skins.py
every frame. Same idea as rocky_face.py: a JSON file in RAM (/dev/shm),
written atomically.
"""
import json
import os
import time

PATH = ("/dev/shm/hexapod_emote_now.json" if os.path.isdir("/dev/shm")
        else os.path.join(os.path.dirname(os.path.abspath(__file__)), ".emote_now.json"))


def write_emote(name, seconds):
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"name": name, "until": time.time() + float(seconds)}, f)
    os.replace(tmp, PATH)


def read_emote():
    """Name of the emote currently playing, or None."""
    try:
        with open(PATH) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    return d.get("name") if time.time() < d.get("until", 0) else None
