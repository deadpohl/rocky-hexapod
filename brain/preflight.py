# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
preflight.py -- Check before filming (rocky_voice.py --check): everything
that can ruin a take, in ~10s, WITHOUT sound or movement (the microphone is
only listened to for one second to check that it picks up sound).

OK = good, !! = keep an eye on it, KO = fix before filming.
"""
import os
import re
import subprocess
import time

import numpy as np
import requests
import sounddevice as sd

import accel
import llm
import voice_core as vc

# 12b LLM (8.6 GB with an 8192 context, measured; going from 4096 to 8192
# costs +240 MB) + XTTS + whisper int8. XTTS's GPT in half precision saves
# 588 MB (see voice_core.load_xtts), a 6144 context another 360 MB and 5120
# about 180 more (see rocky_voice --num-ctx).
GPU_NEEDED_MB = 10120
# Programs that take graphics card memory (seen in nvidia-smi): close them
# before starting Rocky (reminded at every launch).
HEAVY_APPS = {"chrome.exe": "Chrome", "msedge.exe": "Edge", "firefox.exe": "Firefox", "brave.exe": "Brave",
              "opera.exe": "Opera", "photoshop.exe": "Photoshop", "adobe premiere pro.exe": "Premiere",
              "afterfx.exe": "After Effects", "lightroom.exe": "Lightroom", "acrobat.exe": "Acrobat",
              "acrocef.exe": "Acrobat", "resolve.exe": "DaVinci Resolve", "blender.exe": "Blender",
              "obs64.exe": "OBS", "snapmaker-orca.exe": "the slicer (Snapmaker Orca)", "orca-slicer.exe": "OrcaSlicer",
              "prusa-slicer.exe": "PrusaSlicer", "bambu-studio.exe": "Bambu Studio", "ultimaker-cura.exe": "Cura",
              "discord.exe": "Discord", "steam.exe": "Steam", "vlc.exe": "VLC", "capcut.exe": "CapCut"}
# The same on a Mac: names of the running programs that contain...
MAC_HEAVY_APPS = {"google chrome": "Chrome", "safari": "Safari", "com.apple.webkit": "Safari", "firefox": "Firefox",
                  "brave browser": "Brave", "photoshop": "Photoshop", "premiere": "Premiere",
                  "after effects": "After Effects", "lightroom": "Lightroom", "resolve": "DaVinci Resolve",
                  "final cut": "Final Cut Pro", "blender": "Blender", "obs": "OBS", "prl_vm_app": "Parallels",
                  "docker": "Docker", "bambustudio": "Bambu Studio", "orcaslicer": "OrcaSlicer",
                  "prusaslicer": "PrusaSlicer", "comfyui": "ComfyUI", "ollama": "Ollama", "discord": "Discord",
                  "slack": "Slack", "unity": "Unity", "android studio": "Android Studio"}
MAC_HEAVY_MB = 300      # below this, not worth closing
LAUNCH_WAIT_S = 120     # at launch, not enough memory: it waits for you to close programs (Enter: launch anyway)
RAM_NEEDED_MB = 8000    # Rocky ~4 GB + llama.cpp ~1.5 GB (measured), with some margin


class Report:
    def __init__(self):
        self.ko = 0

    def ok(self, msg):
        print(f"  OK  {msg}")

    def warn(self, msg):
        print(f"  !!  {msg}")

    def bad(self, msg):
        self.ko += 1
        print(f"  KO  {msg}")


def _ollama(r, model):
    if llm.is_hf(model):
        return r.ok(f"model {model} (downloaded by llama.cpp on the first start)")
    base = vc.OLLAMA_URL.rsplit("/api/", 1)[0]
    try:
        names = [m["name"] for m in requests.get(f"{base}/api/tags", timeout=3).json()["models"]]
    except (requests.RequestException, ValueError, KeyError):
        return r.bad("Ollama is not responding (start the Ollama app)")
    if model in names or f"{model}:latest" in names:
        r.ok(f"Ollama, model {model} installed")
    else:
        r.bad(f"model {model} missing from Ollama ({len(names)} models installed)")
    try:
        loaded = [m["name"] for m in requests.get(f"{base}/api/ps", timeout=3).json()["models"]]
        others = [n for n in loaded if not n.startswith(model)]
        if others:
            r.warn(f"other models in VRAM: {', '.join(others)} (they take up space)")
    except (requests.RequestException, ValueError, KeyError):
        pass


def vram_mb():
    """(used, total) in MB over the whole card, other programs included, or
    None. Uses nvidia-smi: on Windows, torch.cuda.mem_get_info reports ~1.1 GB
    more free memory than there really is (measured)."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        used, total = (int(x) for x in out.strip().splitlines()[0].split(","))
        return used, total
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def ram_mb():
    """(available, total) RAM in MB, or None."""
    if not accel.IS_WINDOWS:
        return accel.ram_mb()
    try:
        import ctypes

        class MemStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        st = MemStatus()
        st.dwLength = ctypes.sizeof(MemStatus)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return None
        return st.ullAvailPhys // 2 ** 20, st.ullTotalPhys // 2 ** 20
    except (AttributeError, OSError):
        return None


def ram_low(free_mb, limit_mb):
    """Is the memory running out? A Mac keeps little free memory on purpose:
    there, macOS's own verdict counts (see accel.memory_pressure)."""
    level = accel.memory_pressure()
    return free_mb < limit_mb if level is None else level >= 2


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


def _room():
    """(free memory in MB, programs to close): the Mac's shared memory, or the
    graphics card's. None if unreadable."""
    if accel.IS_MAC:
        ram = ram_mb()
        return ram and (ram[0], mac_apps())
    mb = vram_mb()
    return mb and (mb[1] - mb[0], gpu_apps())


def gpu_apps():
    """Names of the HEAVY_APPS programs using the graphics card (nvidia-smi
    table; on Windows the per-program memory is unreadable, "N/A"), and the
    compute programs with their memory ("python.exe 3200 MB": ComfyUI...)."""
    try:
        out = subprocess.run(["nvidia-smi"], capture_output=True, text=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in out.splitlines():
        m = re.search(r"\s(C\+G|C|G)\s+(.+?)\s+(\d+)?(?:MiB|N/A)\s*\|\s*$", line)
        if not m:
            continue
        exe = m.group(2).replace("/", "\\").rsplit("\\", 1)[-1].strip().lower()
        if exe in HEAVY_APPS:
            found.append(HEAVY_APPS[exe])
        elif m.group(3) and int(m.group(3)) >= 300:
            found.append(f"{exe} ({int(m.group(3))} MB)")
    return sorted(set(found))


def stale_llama_servers():
    """llama-server.exe left over from a Rocky session (or a test bench):
    they hold ~8.5 GB of the card. List of psutil.Process, empty if psutil is
    missing."""
    try:
        import psutil
        if not accel.IS_WINDOWS:   # only Rocky's (his port): llama-server may serve something else on a Mac
            port = str(llm.LLAMACPP_PORT)
            return [p for p in psutil.process_iter(["name", "cmdline"])
                    if p.info["name"] == "llama-server" and port in (p.info["cmdline"] or [])]
        return [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "llama-server.exe"]
    except Exception:  # noqa: BLE001
        return []


def launch_check(need_mb=None, wait_s=LAUNCH_WAIT_S, model=None):
    """At every Rocky launch, before loading the models: reminder to close
    everything, free graphics card memory, memory-hungry programs open. Not
    enough memory: it waits for you to close programs (checks again every 3s,
    Enter to launch anyway). Returns the free VRAM (MB) or None."""
    where = "memory" if accel.IS_MAC else "card"
    if need_mb is None:
        need_mb = accel.MAC_NEEDED_MB.get(model, 8500) if accel.IS_MAC else GPU_NEEDED_MB
    print("\n[lancement] Reminder: close the browser, Photoshop, Premiere, the slicer... before Rocky.")
    for p in stale_llama_servers():
        try:
            print(f"[lancement] an old model server is still running (pid {p.pid}): closing it")
            p.kill()
        except Exception as e:  # noqa: BLE001
            print(f"[lancement] cannot close it ({e}): close llama-server in the Task Manager / Activity Monitor")
    if stale_llama_servers():
        time.sleep(2.0)
    until, warned = time.time() + wait_s, False
    while True:
        room = _room()
        if room is None:
            print("[lancement] graphics card memory unreadable (nvidia-smi): launching anyway")
            return None
        free, apps = room
        if free >= need_mb:
            if apps:
                print(f"[lancement] {where}: {free / 1024:.1f} GB free, enough for now. Still open: "
                      f"{', '.join(apps)} (they may take some back during the session)")
            else:
                print(f"[lancement] {where}: {free / 1024:.1f} GB free -- OK")
            return free
        if not warned:
            print("\n" + "!" * 70)
            print(f"[lancement] WARNING: {free / 1024:.1f} GB free{'' if accel.IS_MAC else ' on the graphics card'}, "
                  f"Rocky needs ~{need_mb / 1024:.1f} GB. Otherwise everything slows down "
                  f"({'macOS starts swapping to disk' if accel.IS_MAC else 'Windows spills over into PC memory'}).")
            print(f"[lancement] To close: {', '.join(apps) if apps else 'the open programs (no known one found)'}")
            print("[lancement] Checking again every 3s. Enter: launch anyway.")
            print("!" * 70)
            warned = True
        if time.time() > until:
            print("[lancement] still not enough room: launching anyway")
            return free
        if _enter_pressed(3.0):
            print("[lancement] launching anyway, as you asked")
            return free


def _enter_pressed(seconds):
    """Waits `seconds`; True if Enter was pressed ."""
    if not accel.IS_WINDOWS:
        return accel.enter_pressed(seconds)
    try:
        import msvcrt
    except ImportError:
        time.sleep(seconds)
        return False
    end = time.time() + seconds
    while time.time() < end:
        if msvcrt.kbhit() and msvcrt.getwch() in ("\r", "\n"):
            return True
        time.sleep(0.05)
    return False


def _mac(r, model):
    """GPU, memory and macOS version of a Mac."""
    import platform
    version = tuple(int(x) for x in (platform.mac_ver()[0] or "0").split(".")[:2])
    if platform.machine() != "arm64":
        r.bad("Intel Mac, or Python running under Rosetta: an Apple Silicon Python is needed")
    elif version < (15, 0):
        r.warn(f"macOS {platform.mac_ver()[0]}: 15 or later is needed")
    elif accel.has_mlx():
        r.ok(f"voice on the Mac GPU (MLX), macOS {platform.mac_ver()[0]}")
    else:
        r.warn("mlx missing: the voice will be too slow (run brain-mac/install.sh)")
    import importlib.util
    if importlib.util.find_spec("mlx_whisper"):
        r.ok("Whisper on the GPU (MLX)")
    else:
        r.warn("mlx-whisper missing: Whisper on the CPU, slower (run brain-mac/install.sh)")
    free, total = ram_mb() or (0, 0)
    need = accel.MAC_NEEDED_MB.get(model, 8500)
    msg = f"free memory {free / 1024:.1f} GB of {total / 1024:.0f}"
    if free >= need:
        r.ok(msg)
    else:
        r.warn(msg + f" -- ~{need / 1024:.0f} GB needed, close: {', '.join(mac_apps()) or 'the open programs'}")


def _gpu(r):
    mb = vram_mb()
    if mb is None:
        return r.warn("VRAM: nvidia-smi unreadable")
    used, total = mb
    free = total - used
    msg = f"free VRAM {free / 1024:.1f} GB of {total / 1024:.1f}"
    if free >= GPU_NEEDED_MB:
        r.ok(msg)
    else:
        r.warn(msg + f" -- ~{GPU_NEEDED_MB / 1024:.0f} GB needed: close Premiere/the slicer, otherwise everything slows down")
    ram = ram_mb()
    if ram:
        msg = f"free RAM {ram[0] / 1024:.1f} GB of {ram[1] / 1024:.0f}"
        r.ok(msg) if ram[0] >= RAM_NEEDED_MB else r.warn(msg + " -- Rocky takes ~6 GB: close what uses it")


def _audio(r, args):
    try:
        out, wasapi = vc.output_device()
        out = out if out is not None else sd.default.device[1]
        r.ok(f"output: {sd.query_devices(out)['name']}" + ("" if args.speaker else " (system default)")
             + (", via WASAPI" if wasapi is not None else ", via CoreAudio" if accel.IS_MAC else ", via MME"))
    except Exception as e:  # noqa: BLE001
        r.bad(f"audio output: {e}")
    try:
        dev = vc.MIC_DEVICE if vc.MIC_DEVICE is not None else sd.default.device[0]
        name = sd.query_devices(dev)["name"]
        rec = sd.rec(vc.MIC_RATE, samplerate=vc.MIC_RATE, channels=1, dtype="float32", device=vc.MIC_DEVICE)
        sd.wait()
        level = float(np.sqrt(np.mean(rec ** 2)))
        msg = f"microphone: {name}" + ("" if args.mic else " (system default)") + f", level {level:.4f}"
        if level < 1e-5:
            r.bad(msg + " -- total silence: microphone muted, or DJI receiver not paired?"
                  + (" Or not allowed: System Settings > Privacy & Security > Microphone > Terminal"
                     if accel.IS_MAC else ""))
        else:
            r.ok(msg)
    except Exception as e:  # noqa: BLE001
        r.bad(f"microphone: {e}")


def _camera(r, source):
    import cv2
    cap = accel.open_webcam(source) if str(source).isdigit() else cv2.VideoCapture(str(source))
    ok, frame = (cap.read() if cap.isOpened() else (False, None))
    cap.release()
    if ok and frame is not None:
        h, w = frame.shape[:2]
        light = float(frame.mean())
        msg = f"camera {source}: {w}x{h}, brightness {light:.0f}/255"
        r.warn(msg + " -- quite dark, it will see poorly") if light < 40 else r.ok(msg)
    else:
        r.bad(f"camera {source}: no image" + (" (allowed? System Settings > Privacy & Security > Camera > Terminal)"
                                              if accel.IS_MAC and str(source).isdigit() else ""))


def _robot(r, url):
    base = url.replace("ws://", "http://").rsplit("/ws", 1)[0]
    try:
        st = requests.get(f"{base}/status", timeout=2).json()
    except (requests.RequestException, ValueError):
        return r.bad(f"robot unreachable ({base}): Pi on, same WiFi, main_serial.py running?")
    r.ok(f"robot reachable: standing={st.get('standing')}, mode={st.get('mode')}, armed={st.get('armed')}")
    if not st.get("standing"):
        r.warn("robot lying down: autonomous mode (L1+B) will be refused until it stands up")
    try:
        hb = requests.get(f"{base}/rocky/heartbeat", timeout=2).json()
    except (requests.RequestException, ValueError):
        return r.bad("robot without /rocky/heartbeat: Pi code not up to date (git pull + restart)")
    if "tof_ok" not in hb:
        r.warn("robot without ToF in its code: git pull on the Pi")
    elif hb.get("tof_ok"):
        r.ok(f"ToF: {hb.get('tof_mm')} mm" + (" -- OBSTACLE ahead" if hb.get("obstacle") else ""))
    else:
        r.warn("ToF missing: only the A button (STOP) protects autonomous walking")
    try:
        import websocket
        websocket.create_connection(url, timeout=3).close()
        r.ok("robot WebSocket")
    except Exception as e:  # noqa: BLE001
        r.bad(f"robot WebSocket: {e}")


def run(args, model):
    t = time.time()
    r = Report()
    print("\n=== Check before filming (no sound, no movement) ===")
    _ollama(r, model)   # with --llm llamacpp too: the model file comes from Ollama
    if getattr(args, "llm", "ollama") == "llamacpp":
        r.ok("llama.cpp present") if llm.find_server() else r.bad(
            "llama.cpp missing: brew install llama.cpp" if accel.IS_MAC
            else f"llama.cpp missing: {llm.LLAMACPP_DIR} (see llm.py)")
    _mac(r, model) if accel.IS_MAC else _gpu(r)
    _audio(r, args)
    if vc.voice_exists(args.speaker_wav):
        r.ok(f"reference voice: {os.path.basename(args.speaker_wav)}")
    else:
        r.bad(f"reference voice not found: {args.speaker_wav}")
    if not args.no_cam:
        _camera(r, args.camera)
    if args.robot:
        _robot(r, args.robot)
    elif args.body:
        r.warn("dry-run body (--body without --robot): nothing will be sent to the robot")
    print(f"=== {'READY' if r.ko == 0 else f'{r.ko} problem(s) to fix'} ({time.time() - t:.0f}s) ===")
    return r.ko == 0
