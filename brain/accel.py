# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# macOS port by fbizot, https://github.com/fbizot/macrocky
"""
accel.py -- Everything that depends on the computer running the brain:
Windows + NVIDIA (the author's setup, unchanged) or a Mac with Apple Silicon.
The rest of brain/ is common; what only a Mac needs is in brain-mac/.

On a Mac the CPU and the GPU share the same memory, so there is no "VRAM" to
watch: what counts is the memory left on the whole machine. Who runs where:

    LLM      llama.cpp, Metal (Homebrew's llama-server)
    voice    XTTS-v2, MLX on the GPU (brain-mac/xtts_mlx.py)
    hearing  Whisper, MLX on the GPU (brain-mac/whisper_mlx.py)
    the rest (VAD, faces, voice recognition) on the CPU, as on Windows

No torch at import time: light scripts can use this module.
"""
import importlib.util
import os
import subprocess
import sys
import time

IS_MAC = sys.platform == "darwin"
IS_WINDOWS = os.name == "nt"

MAC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "brain-mac")
if IS_MAC:
    sys.path.append(MAC_DIR)
    # An operation missing from PyTorch's Metal backend runs on the CPU
    # instead of stopping Rocky. Must be set before torch is imported.
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

# MLX keeps freed buffers for itself: capped, the memory is shared with the LLM
MLX_CACHE_MB = 512

# Default LLM: the E4B model (4.6 GB). On an M1 Pro it writes ~30 tokens/s,
# against 7 to 10 for the 12B (7.2 GB), the model of the author's tests: too
# close to the pace of speech, and it would fill a 16 GB Mac. Both see images.
# "owner/repo:quant" names are downloaded by llama-server itself (no Ollama).
MAC_LLM = "ggml-org/gemma-4-E4B-it-GGUF:Q4_0"
MAC_LLM_BIG = "ggml-org/gemma-4-12B-it-GGUF:Q4_0"
# 15 GB on disk, 15.6 GB in memory: for a 32 GB Mac. Only part of it works on each
# word: 25 tokens/s on an M1 Pro, faster than the 12B.
MAC_LLM_32GB = "ggml-org/gemma-4-26B-A4B-it-GGUF:Q4_0"
# Free memory wanted at launch, in MB (estimates: LLM file + image module +
# context, and ~3 GB for Python, XTTS and Whisper).
MAC_NEEDED_MB = {MAC_LLM: 8500, MAC_LLM_BIG: 11500, MAC_LLM_32GB: 19000}
# Words for the launchers and --model: "./Rocky.command standard"
MAC_SIZES = {"light": MAC_LLM, "standard": MAC_LLM_BIG, "large": MAC_LLM_32GB}

# Whisper: turbo (0.9 GB) makes half the mistakes of small on clean speech and
# hears names better in noise, but takes 0.7 s a sentence instead of 0.17
# (M1 Pro). On 16 GB, small.
TURBO_FROM_GB = 24


def default_whisper():
    ram = ram_mb() if IS_MAC else None
    return "turbo" if ram and ram[1] >= TURBO_FROM_GB * 1000 else "small"


# ------------------------------------------------------------------- memory

def ram_mb():
    """(available, total) memory in MB, through psutil, or None."""
    try:
        import psutil
        m = psutil.virtual_memory()
        return m.available // 2 ** 20, m.total // 2 ** 20
    except Exception:  # noqa: BLE001
        return None


def memory_pressure():
    """macOS's own verdict: 1 normal, 2 tight, 4 critical (it is swapping);
    None elsewhere. Better than free memory, which macOS always keeps low."""
    if not IS_MAC:
        return None
    try:
        return int(subprocess.run(["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
                                  capture_output=True, text=True, timeout=5).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


# -------------------------------------------------------------------- torch

def torch_device(wanted="auto"):
    """"cuda", "mps" or "cpu"."""
    import torch
    if wanted != "auto":
        return wanted
    if torch.cuda.is_available():
        return "cuda"
    return "mps" if torch.backends.mps.is_available() else "cpu"


def has_mlx():
    return IS_MAC and importlib.util.find_spec("mlx") is not None


def empty_cache():
    """Gives back the GPU memory PyTorch keeps in reserve (MLX: see
    MLX_CACHE_MB)."""
    import torch
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    elif torch.backends.mps.is_available():
        torch.mps.empty_cache()


# ------------------------------------------------------------------ hearing

def load_whisper(name, compute_type):
    """Whisper on the best device: NVIDIA, Mac GPU (MLX), else the CPU."""
    if IS_MAC and importlib.util.find_spec("mlx_whisper"):
        from whisper_mlx import MlxWhisper
        return MlxWhisper(name)
    from faster_whisper import WhisperModel
    import torch
    if torch.cuda.is_available():
        return WhisperModel(name, device="cuda", compute_type=compute_type)
    print("[init] no GPU for whisper: on the CPU (slower)")
    return WhisperModel(name, device="cpu", compute_type="int8")


def tail_whisper(whisper, name):
    """The Whisper that checks the end of his sentences (voice_core.trim_tail).
    On a Mac, turbo takes 0.7 s for it, heard as a silence in the middle of a
    sentence: small (0.17 s, 0.5 GB) does it."""
    if IS_MAC and "turbo" in name and importlib.util.find_spec("mlx_whisper"):
        return load_whisper("small", None)
    return whisper


def vad_session():
    """The Silero VAD shipped with faster-whisper. On a Mac its file is opened
    directly: importing faster-whisper would load a second OpenMP library next
    to PyTorch's, which can abort the program."""
    if not IS_MAC:
        from faster_whisper.vad import get_vad_model
        return get_vad_model().session
    import onnxruntime
    root = os.path.dirname(importlib.util.find_spec("faster_whisper").origin)
    opts = onnxruntime.SessionOptions()
    opts.inter_op_num_threads = opts.intra_op_num_threads = 1
    opts.enable_cpu_mem_arena = False
    opts.log_severity_level = 4
    return onnxruntime.InferenceSession(os.path.join(root, "assets", "silero_vad_v6.onnx"),
                                        providers=["CPUExecutionProvider"], sess_options=opts)


# ------------------------------------------------------------ camera, keys

def open_webcam(index):
    """cv2.VideoCapture on a webcam, with the system's own backend."""
    import cv2
    backend = cv2.CAP_DSHOW if IS_WINDOWS else cv2.CAP_AVFOUNDATION if IS_MAC else cv2.CAP_ANY
    return cv2.VideoCapture(int(index), backend)


def getwch():
    """One key, without Enter (msvcrt.getwch, on every system)."""
    if IS_WINDOWS:
        import msvcrt
        return msvcrt.getwch()
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)   # Ctrl+C still works
        return sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def enter_pressed(seconds):
    """Waits `seconds`; True if Enter was pressed (macOS, Linux)."""
    import select
    if not sys.stdin or not sys.stdin.isatty():
        time.sleep(seconds)
        return False
    if select.select([sys.stdin], [], [], seconds)[0]:
        sys.stdin.readline()
        return True
    return False


# ---------------------------------------------------------------- processes

def stop_with_parent(proc):
    """macOS, Linux: a tiny shell watches this process and stops `proc` once
    it is gone, however it died (window closed, kill -9). The equivalent of
    llm.kill_with_parent on Windows."""
    script = 'while kill -0 "$1" 2>/dev/null && kill -0 "$2" 2>/dev/null; do sleep 1; done; kill "$2" 2>/dev/null'
    return subprocess.Popen(["/bin/sh", "-c", script, "sh", str(os.getpid()), str(proc.pid)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)
