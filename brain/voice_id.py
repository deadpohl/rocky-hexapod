# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
voice_id.py -- Rocky recognizes your voice, at least enough to know when it
is not you speaking. Like faces.py, but by ear: a fingerprint of each
sentence heard, compared to the recorded ones.

Model: WeSpeaker ResNet34 (VoxCeleb, ONNX, 26 MB), on the CPU, ~25 ms per
sentence. Everything stays on the PC: model in models/, fingerprints in
memory/voices.json (personal, never versioned).

Usage:
    .venv-tts\\Scripts\\python voice_id.py --fetch                    # downloads the model
    .venv-tts\\Scripts\\python voice_id.py enroll <name> my_voice.wav video.mp4 ...
    .venv-tts\\Scripts\\python voice_id.py who phrase.wav
    .venv-tts\\Scripts\\python voice_id.py list
    .venv-tts\\Scripts\\python voice_id.py forget <name>
"""
import argparse
import json
import os
import sys
import threading

import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(SCRIPT_DIR, "models")
VOICES_PATH = os.path.join(SCRIPT_DIR, "memory", "voices.json")
MODEL = ("wespeaker_resnet34_LM.onnx",
         "https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/main/voxceleb_resnet34_LM.onnx")
RATE = 16000
MIN_SPEECH_S = 1.0     # shorter ("oui", "bien joue"): the fingerprint is not reliable, say nothing
SAME_PERSON = 0.35     # above: this person (your sentences: 94% above, other voices: 1%)
NOT_HIM = 0.15         # below: someone else (in between: unknown)
LEARN = 0.55           # sentence surely yours, at least LEARN_MIN_S long: added to your profile
LEARN_MIN_S = 1.5
ENROLL_CHUNK_S = 3.0   # a long recording is cut into pieces of this duration
MAX_PER_PERSON = 60    # fingerprints kept per person (the most recent)


def fetch():
    import requests
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, MODEL[0])
    if not os.path.exists(path):
        r = requests.get(MODEL[1], timeout=120)
        r.raise_for_status()
        with open(path, "wb") as f:
            f.write(r.content)
        print(f"  {MODEL[0]}: {len(r.content) // 1024} KB")


def available():
    return os.path.exists(os.path.join(MODELS_DIR, MODEL[0]))


def load_audio(path):
    """Audio of a file (wav, mp3, video...), mono 16 kHz."""
    import av
    chunks = []
    with av.open(path) as c:
        res = av.AudioResampler(format="flt", layout="mono", rate=RATE)
        for frame in c.decode(audio=0):
            for f in res.resample(frame):
                chunks.append(f.to_ndarray().reshape(-1))
    return np.concatenate(chunks) if chunks else np.zeros(0, np.float32)


class VoiceBook:
    def __init__(self, path=VOICES_PATH):
        import onnxruntime as ort
        self.path = path
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2   # the CPU also serves the camera, faces and music
        self.session = ort.InferenceSession(os.path.join(MODELS_DIR, MODEL[0]), opts,
                                            providers=["CPUExecutionProvider"])
        self._lock = threading.Lock()
        self.people = {}
        try:
            with open(path, encoding="utf-8") as f:
                self.people = {n: [np.array(e, np.float32) for e in es] for n, es in json.load(f).items()}
        except (OSError, ValueError):
            pass
        self._profiles = {}
        self._update_profiles()

    def _update_profiles(self):
        self._profiles = {}
        for name, embs in self.people.items():
            m = np.mean(embs, axis=0)
            self._profiles[name] = m / np.linalg.norm(m)

    def embed(self, audio):
        """Fingerprint (256 values, norm 1) of a mono 16 kHz sound."""
        import torch
        import torchaudio.compliance.kaldi as kaldi
        wav = torch.from_numpy(np.asarray(audio, np.float32) * (1 << 15)).unsqueeze(0)
        feats = kaldi.fbank(wav, num_mel_bins=80, frame_length=25, frame_shift=10, dither=0.0,
                            sample_frequency=RATE, window_type="hamming", use_energy=False)
        feats = feats - feats.mean(dim=0)
        with self._lock:
            e = self.session.run(None, {"feats": feats.unsqueeze(0).numpy()})[0][0]
        return e / np.linalg.norm(e)

    def identify(self, audio):
        """(name or None, score, fingerprint) for a sentence. Name None: unknown
        voice (score < NOT_HIM), uncertain, or sentence too short (score None)."""
        if len(audio) < MIN_SPEECH_S * RATE or not self._profiles:
            return None, None, None
        emb = self.embed(audio)
        name, score = max(((n, float(emb @ p)) for n, p in self._profiles.items()), key=lambda x: x[1])
        return (name if score >= SAME_PERSON else None), score, emb

    def learn(self, name, emb, audio_s, score):
        """Adds a sentence surely from this person to their profile (the
        profile adapts to Rocky's mic). Returns True if learned."""
        if name not in self.people or score < LEARN or audio_s < LEARN_MIN_S:
            return False
        self.enroll(name, [emb])
        return True

    def enroll(self, name, embeddings):
        self.people.setdefault(name, []).extend(embeddings)
        self.people[name] = self.people[name][-MAX_PER_PERSON:]
        self._update_profiles()
        self.save()

    def enroll_audio(self, name, audio):
        n = int(ENROLL_CHUNK_S * RATE)
        pieces = [audio[i:i + n] for i in range(0, max(1, len(audio) - n // 2), n)]
        embs = [self.embed(p) for p in pieces if len(p) >= MIN_SPEECH_S * RATE]
        if embs:
            self.enroll(name, embs)
        return len(embs)

    def forget(self, name):
        self.people.pop(name, None)
        self._update_profiles()
        self.save()

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({n: [e.round(5).tolist() for e in es] for n, es in self.people.items()}, f)
        os.replace(tmp, self.path)


def note(name, score, friend):
    """Note for the LLM: only when it is NOT you (by default, you are the one
    speaking). Nothing if unsure."""
    if score is None or not friend:
        return ""
    if name and name.lower() != friend.lower():
        return f" (Voice recognition: {name} said this, not {friend}.)"
    if name is None and score < NOT_HIM:
        # (without "do not guess": "Bonjour Alice !" to an unknown face, seen in chat_check)
        return (f" (Voice recognition: this is not {friend}'s voice, someone else said this; do not guess "
                f"their name.)")
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", nargs="?", choices=["enroll", "who", "list", "forget"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--fetch", action="store_true", help="download the model")
    a = ap.parse_args()
    if a.fetch:
        fetch()
    if not a.action:
        return
    if not available():
        sys.exit("model missing: voice_id.py --fetch")
    book = VoiceBook()
    if a.action == "list":
        for n, es in book.people.items():
            print(f"  {n}: {len(es)} fingerprint(s)")
    elif a.action == "forget":
        book.forget(a.args[0])
        print(f"{a.args[0]} forgotten")
    elif a.action == "who":
        for path in a.args:
            name, score, _ = book.identify(load_audio(path))
            print(path, name or "unknown", None if score is None else round(score, 2))
    else:   # enroll NAME files...
        name, n = a.args[0], 0
        for path in a.args[1:]:
            n += book.enroll_audio(name, load_audio(path))
        if not n:
            sys.exit("no audio long enough")
        print(f"{name}: {n} fingerprint(s) added ({len(book.people[name])} in total)")


if __name__ == "__main__":
    main()
