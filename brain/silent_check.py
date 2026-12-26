# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
silent_check.py -- End-to-end check of rocky_voice.py, IN SILENCE: no
sound (muted player), no movement (dry-run body), the microphone replaced by
synthesized lines (XTTS, rendered in memory) and synthetic music, played in
real time like a real microphone. The real webcam and the real LLM are used.


Usage:
    .venv-tts\\Scripts\\python silent_check.py
    .venv-tts\\Scripts\\python silent_check.py --model qwen3-vl:8b-instruct
"""
import argparse
import io
import os
import shutil
import sys
import tempfile
import time

import numpy as np

import voice_core as vc

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


class SilentPlayer:
    """Replaces vc.Player: counts the audio received, plays none of it."""

    def __init__(self, rate):
        self.pushed = 0.0
        self.level = 0.0
        self.gain = 1.0   # [voice: louder] (see vc.Player)

    def push(self, audio):
        self.pushed += len(audio) / vc.TTS_RATE

    def remaining(self):
        return 0.0

    def busy(self):
        return False

    def wait_until_idle(self):
        pass

    def mute(self, on=True):
        pass

    def close(self):
        pass


class Tee(io.TextIOBase):
    """Prints AND keeps the output, to check how the run went."""

    def __init__(self, out):
        self.out, self.lines = out, []

    def write(self, s):
        self.out.write(s)
        self.lines.append(s)
        return len(s)

    def flush(self):
        self.out.flush()

    def text(self):
        return "".join(self.lines)


def synth(texts_langs, speaker_wav):
    import librosa
    import torch
    xtts = vc.load_xtts()
    gpt, spk, _ = vc.load_voice(xtts, speaker_wav)

    class A:
        tts_temperature, speed = 0.65, 1.0

    settings = vc.tts_settings(xtts, A)
    out = [librosa.resample(vc.render_full(xtts, (gpt, spk), t, lang, settings, 0.35),
                            orig_sr=vc.TTS_RATE, target_sr=vc.MIC_RATE).astype(np.float32) * 0.5
           for t, lang in texts_langs]
    del xtts
    torch.cuda.empty_cache()
    return out


def synthetic_music(seconds):
    sr = vc.MIC_RATE
    t = np.arange(int(sr * seconds)) / sr
    chords = [(261.6, 329.6, 392.0), (196.0, 246.9, 293.7), (220.0, 261.6, 329.6), (174.6, 220.0, 261.6)]
    y = np.zeros_like(t)
    for i in range(int(seconds / 1.5) + 1):
        seg = (t >= i * 1.5) & (t < (i + 1) * 1.5)
        for f in chords[i % 4]:
            y[seg] += 0.12 * np.sin(2 * np.pi * f * t[seg]) * np.exp(-((t[seg] - i * 1.5) % 0.5) * 2)
    for b in np.arange(0, seconds, 0.5):   # 120 bpm
        k = (t >= b) & (t < b + 0.15)
        y[k] += 0.6 * np.sin(2 * np.pi * 55 * (t[k] - b)) * np.exp(-(t[k] - b) * 25)
    return y.astype(np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gemma4-12b-nodraft")
    args, extra_args = ap.parse_known_args()   # the rest is passed to rocky_voice.py (e.g. --early-silence 0)

    import memory
    import rocky_voice as rv

    # Voice of the synthetic "you": your recorded voice if it exists. "Rocky"
    # is said in English lines: the French synthetic voice pronounces it too
    # badly for Whisper (measured), your real voice does not have that issue.
    speaker = next(p for p in (
        os.path.join(SCRIPT_DIR, "my_voice.wav"),
        rv.CLONED_VOICE) if os.path.exists(p))
    lines = [("Il fait beau aujourd'hui, je pense aller courir.", "fr"), ("Hey Rocky, what do you see?", "en"),
             ("Hey Rocky, come to me.", "en"), ("Hey Rocky, stop.", "en"),
             ("Hey Rocky, your new name is Max.", "en"), ("Hey Max, what is your name?", "en")]
    print("[check] synthesizing the fake microphone lines (in memory, nothing is played)...")
    unnamed, named, come, stop, rename, renamed = synth(lines, speaker)
    sr = vc.MIC_RATE
    gap = lambda s: np.zeros(int(sr * s), np.float32)   # noqa: E731
    # 16s after "what do you see": its reply (2 sentences, ~9s of speech) covered "come to me" at 10s
    signal = np.concatenate([gap(2), unnamed, gap(4), named, gap(16), come, gap(12), stop, gap(12),
                             rename, gap(14), renamed, gap(14),
                             synthetic_music(rv.MUSIC_COMMENT_MIN_S + 18), gap(16)])   # margin: late detection
    signal += np.random.default_rng(1).normal(0, 0.003, len(signal)).astype(np.float32)
    signal = np.concatenate([signal, gap((-len(signal)) % vc.VAD_FRAME / sr)]).reshape(-1, vc.VAD_FRAME)
    clock = {"t0": None}

    def fake_mic_frames():
        if clock["t0"] is None:
            clock["t0"] = time.time()
        i = int((time.time() - clock["t0"]) * sr / vc.VAD_FRAME)
        while True:
            if i >= len(signal):
                raise KeyboardInterrupt
            wait = clock["t0"] + (i + 1) * vc.VAD_FRAME / sr - time.time()
            if wait > 0:
                time.sleep(wait)
            vc.RECENT.append((time.time(), signal[i]))
            yield signal[i]
            i += 1

    tmp = tempfile.mkdtemp(prefix="rocky_check_")
    vc.Player = SilentPlayer
    vc.mic_frames = fake_mic_frames
    rv.RockyMemory = lambda: memory.RockyMemory(os.path.join(tmp, "memory", "rocky_memory.json"))
    rv.brain_settings.save = lambda *a, **k: None   # never the real settings.conf
    rv.MOVE_LOG_DIR = os.path.join(tmp, "moves")
    import faces
    real_book = faces.FaceBook
    faces.FaceBook = lambda: real_book(path=os.path.join(tmp, "faces.json"))   # never the real face book
    import room
    real_room = room.RoomMemory
    room.RoomMemory = lambda: real_room(os.path.join(tmp, "room"))              # nor the real views
    import voice_id
    real_voices = voice_id.VoiceBook

    def voices_copy():
        # Your voice is recognized as usual, but what it learns (synthetic voices) goes to a copy
        path = os.path.join(tmp, "voices.json")
        if os.path.exists(voice_id.VOICES_PATH) and not os.path.exists(path):
            shutil.copy(voice_id.VOICES_PATH, path)
        return real_voices(path=path)
    voice_id.VoiceBook = voices_copy
    sys.argv = ["rocky_voice.py", "--body", "--no-greeting", "--model", args.model,
                "--whisper-compute", "int8_float16", "--scan-every", "0", "--idle", "999", "--no-launch-check",
                *extra_args]
    tee = Tee(sys.stdout)
    sys.stdout = tee
    try:
        rv.main()
    finally:
        sys.stdout = tee.out
    out = tee.text()
    files = [f for _, _, fs in os.walk(tmp) for f in fs]
    checks = [
        ("asleep, a line without its name is ignored", "[veille] pas appele" in out),
        ("\"Rocky, ...\" opens the session and it answers", "[session] ouverte" in out and "[rocky]" in out),
        ("\"come to me\" starts the behavior", "[come] debut" in out),
        ("the behavior decides from the image", "[come] {" in out),
        ("\"stop\" stops it at once (before its reply)", "[come] fin (STOP dit)" in out
         and out.index("[come] fin (STOP dit)") < out.rindex("[rocky]")),
        ("\"come to me\" starts before its reply",
         "[come] debut" in out and out.index("[come] debut") < out.index("[rocky]", out.index("come to me"))),
        ("a new name said out loud is taken", "-> Max" in out),
        ("... and he gives it when asked", "Max" in " ".join(
            line for line in out[out.find("is your name?"):].split("[latency]")[0].splitlines() if "[rocky]" in line)
         and "is your name?" in out),
        ("the music is recognized", "[musique] musique !" in out),
        ("it dances (dry run)", "rocky_dance" in out),
        ("a word when the music stops", "[musique] finie -- Rocky commente" in out),
        ("no error", "Traceback" not in out and "[erreur]" not in out),
    ]
    shutil.rmtree(tmp, ignore_errors=True)
    print("\n=== Silent check ===")
    for label, ok in checks:
        print(f"  {'OK' if ok else 'KO'}  {label}")
    ko = sum(not ok for _, ok in checks)
    print(f"=== {'ALL GOOD' if ko == 0 else f'{ko} problem(s)'} ===")
    raise SystemExit(1 if ko else 0)


if __name__ == "__main__":
    main()
