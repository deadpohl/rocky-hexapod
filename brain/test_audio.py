# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
test_audio.py -- Checks that the PC's mic and audio output work, before
plugging STT/TTS into rocky_chat.py.

Records a few seconds from the default mic, then plays them back on the
default output. If you hear yourself with a delay, the mic AND the speakers
are OK.

Usage:
    python test_audio.py                # list the devices, then a 4s test
    python test_audio.py --list         # list the devices only
    python test_audio.py --seconds 6
    python test_audio.py --input 1 --output 3   # force device indices
"""
import argparse

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 44100


def list_devices():
    print(sd.query_devices())
    print(f"\nDefault input : {sd.default.device[0]}")
    print(f"Default output: {sd.default.device[1]}")


def record_and_playback(seconds, input_device, output_device):
    print(f"\n[recording] {seconds}s -- speak into the mic...")
    recording = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE,
                        channels=1, dtype="float32", device=input_device)
    sd.wait()

    peak = float(np.abs(recording).max())
    print(f"[recording] done. max level = {peak:.3f} "
          f"({'signal detected' if peak > 0.01 else 'WARNING: close to silence, check the mic/volume'})")

    print("[playback] playing the recording back...")
    sd.play(recording, samplerate=SAMPLE_RATE, device=output_device)
    sd.wait()
    print("[playback] done.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="list the devices and exit")
    ap.add_argument("--seconds", type=float, default=4.0)
    ap.add_argument("--input", type=int, default=None, help="input device index")
    ap.add_argument("--output", type=int, default=None, help="output device index")
    args = ap.parse_args()

    list_devices()
    if args.list:
        return

    record_and_playback(args.seconds, args.input, args.output)


if __name__ == "__main__":
    main()
