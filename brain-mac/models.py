# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# macOS port by fbizot, https://github.com/fbizot/macrocky
"""
models.py -- Downloads Rocky's models before the first start: the LLM, the
voice (XTTS-v2) and Whisper. Can be run again: only what is missing downloads.

Usage (install.sh runs the first one):
    .venv/bin/python models.py                  # light: Gemma 4 E4B, voice, hearing
    .venv/bin/python models.py standard         # the 12B as well (several words are fine)
    .venv/bin/python models.py --list           # what is there, what is missing

The LLMs and Whisper go to Hugging Face's cache (~/.cache/huggingface/hub),
where llama-server looks for them, the voice to Coqui's folder.
"""
import argparse
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "brain"))
sys.path.insert(1, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("COQUI_TOS_AGREED", "1")   # (as in brain/voice_core.py)

import accel  # noqa: E402
import whisper_mlx  # noqa: E402

VOICE = "tts_models/multilingual/multi-dataset/xtts_v2"
# GB on disk, image module included
SIZES_GB = {"light": 5.2, "standard": 7.4, "large": 15.5, "voice": 1.9, "turbo": 0.9, "small": 0.5}
VOICE_BYTES = 1.86e9   # model.pth, when it is complete
MARGIN_GB = 5   # left free on the disk


def llm_patterns(model):
    """The files llama-server -hf takes: the model in this quantization, and
    the image module in 8 bits."""
    return [f"gemma*-{model.rsplit(':', 1)[1]}.gguf", "mmproj-*-Q8_0.gguf"]


def fetch_llm(size, local_only=False):
    from huggingface_hub import snapshot_download
    model = accel.MAC_SIZES[size]
    folder = snapshot_download(model.rsplit(":", 1)[0], allow_patterns=llm_patterns(model), local_files_only=local_only)
    names = os.listdir(folder)
    if not (any(n.startswith("gemma") for n in names) and any(n.startswith("mmproj") for n in names)):
        raise FileNotFoundError(f"{model}: files missing in {folder}")


def voice_folder():
    from TTS.utils.manage import ModelManager
    return os.path.join(ModelManager().output_prefix, VOICE.replace("/", "--"))


def voice_there():
    """Complete: Coqui writes the files one after the other (hash.md5 is among
    the last), and takes a download cut in the middle for a finished one."""
    folder = voice_folder()
    files = [os.path.join(folder, n) for n in ("model.pth", "config.json", "vocab.json", "speakers_xtts.pth", "hash.md5")]
    return all(os.path.exists(f) for f in files) and os.path.getsize(files[0]) > VOICE_BYTES


def fetch_voice():
    from TTS.utils.manage import ModelManager
    if os.path.isdir(voice_folder()):
        shutil.rmtree(voice_folder())   # cut in the middle: Coqui cannot go on, it starts again
    ModelManager(progress_bar=True).download_model(VOICE)


def whisper_there(name):
    from huggingface_hub import snapshot_download
    try:
        snapshot_download(whisper_mlx.MLX_WHISPER[name], local_files_only=True)
        return True
    except Exception:  # noqa: BLE001 -- not there
        return False


def llm_there(size):
    try:
        fetch_llm(size, local_only=True)
        return True
    except Exception:  # noqa: BLE001 -- not there
        return False


def wanted(sizes):
    """[(name, what, is it there?, how to download it)]"""
    # (small also checks the end of his sentences, see accel.tail_whisper)
    hearing = sorted({accel.default_whisper(), "small"})
    return [*((s, f"LLM {s} ({accel.MAC_SIZES[s].split('/')[1].split('-it')[0]})", lambda s=s: llm_there(s),
               lambda s=s: fetch_llm(s)) for s in sizes),
            ("voice", "voice (XTTS-v2)", voice_there, fetch_voice),
            *((w, f"hearing (Whisper {w})", lambda w=w: whisper_there(w),
               lambda w=w: whisper_mlx._folder(whisper_mlx.MLX_WHISPER[w])) for w in hearing)]


def main():
    ap = argparse.ArgumentParser(description="Downloads Rocky's models.")
    ap.add_argument("sizes", nargs="*", metavar="light|standard|large", help="LLMs to download (default: light)")
    ap.add_argument("--list", action="store_true", help="only say what is there")
    args = ap.parse_args()
    unknown = [s for s in args.sizes if s not in accel.MAC_SIZES]
    if unknown:
        ap.error(f"unknown: {', '.join(unknown)} (light, standard or large)")
    items = wanted(args.sizes or (list(accel.MAC_SIZES) if args.list else ["light"]))
    missing = [i for i in items if not i[2]()]
    for i in items:
        print(f"  {'missing' if i in missing else 'OK     '}  {i[1]}, {SIZES_GB[i[0]]} GB")
    if args.list or not missing:
        return
    need, free = sum(SIZES_GB[i[0]] for i in missing), shutil.disk_usage(os.path.expanduser("~")).free / 1e9
    if free < need + MARGIN_GB:
        sys.exit(f"Not enough disk space: {need:.0f} GB to download, {free:.0f} GB free ({MARGIN_GB} GB must remain).")
    for name, what, _, fetch in missing:
        print(f"\nDownloading: {what}, {SIZES_GB[name]} GB")
        fetch()
    print("\nModels ready.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nInterrupted: run it again to go on.")
