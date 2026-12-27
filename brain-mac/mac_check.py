# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# macOS port by fbizot, https://github.com/fbizot/macrocky
"""
mac_check.py -- The part of brain/preflight.py that only concerns a Mac.
"""
import importlib.util
import platform
import re

import accel

# Programs to close before Rocky (see brain/preflight.py): names of the running ones that contain...
MAC_HEAVY_APPS = {"google chrome": "Chrome", "safari": "Safari", "com.apple.webkit": "Safari", "firefox": "Firefox",
                  "brave browser": "Brave", "photoshop": "Photoshop", "premiere": "Premiere",
                  "after effects": "After Effects", "lightroom": "Lightroom", "resolve": "DaVinci Resolve",
                  "final cut": "Final Cut Pro", "blender": "Blender", "obs": "OBS", "prl_vm_app": "Parallels",
                  "docker": "Docker", "bambustudio": "Bambu Studio", "orcaslicer": "OrcaSlicer",
                  "prusaslicer": "PrusaSlicer", "comfyui": "ComfyUI", "ollama": "Ollama", "discord": "Discord",
                  "slack": "Slack", "unity": "Unity", "android studio": "Android Studio"}
MAC_HEAVY_MB = 300      # below this, not worth closing


def mac_apps():
    """MAC_HEAVY_APPS running, the biggest first: ["Chrome (2.1 GB)", ...]."""
    import psutil
    used = {}
    for p in psutil.process_iter(["name", "memory_info"]):
        name, mem = (p.info["name"] or "").lower(), p.info["memory_info"]
        app = next((label for key, label in MAC_HEAVY_APPS.items()
                    if re.search(rf"(^|\s){re.escape(key)}\b", name)), None)
        if app and mem:
            used[app] = used.get(app, 0) + mem.rss // 2 ** 20
    return [f"{a} ({mb / 1024:.1f} GB)" for a, mb in sorted(used.items(), key=lambda x: -x[1]) if mb >= MAC_HEAVY_MB]


def check(r, model):
    """GPU, memory and macOS version of a Mac."""
    version = tuple(int(x) for x in (platform.mac_ver()[0] or "0").split(".")[:2])
    if platform.machine() != "arm64":
        r.bad("Intel Mac, or Python running under Rosetta: an Apple Silicon Python is needed")
    elif version < (15, 0):
        r.warn(f"macOS {platform.mac_ver()[0]}: 15 or later is needed")
    elif accel.has_mlx():
        r.ok(f"voice on the Mac GPU (MLX), macOS {platform.mac_ver()[0]}")
    else:
        r.warn("mlx missing: the voice will be too slow (run brain-mac/install.sh)")
    if importlib.util.find_spec("mlx_whisper"):
        r.ok("Whisper on the GPU (MLX)")
    else:
        r.warn("mlx-whisper missing: Whisper on the CPU, slower (run brain-mac/install.sh)")
    free, total = accel.ram_mb() or (0, 0)
    need = accel.MAC_NEEDED_MB.get(model, 8500)
    msg = f"free memory {free / 1024:.1f} GB of {total / 1024:.0f}"
    if free >= need:
        r.ok(msg)
    else:
        r.warn(msg + f" -- ~{need / 1024:.0f} GB needed, close: {', '.join(mac_apps()) or 'the open programs'}")
