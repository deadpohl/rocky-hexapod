# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
music.py -- Rocky hears music (and dances). Every second, a thread
classifies the last 2 seconds of the mic with AST (Audio Spectrogram
Transformer trained on AudioSet, MIT/ast-finetuned-audioset-10-10-0.4593,
~350 MB downloaded once), on the CPU: ~0.7s per analysis, no VRAM taken from
the LLM. Tempo estimated by librosa to time the swaying.

Measured: synthetic music -> "Music" on top, speech -> "Speech" 0.73,
silence -> "Static".

Responsiveness (on the first real try he was slow to start dancing and kept
going long after):
- start: 2 positive analyses, or only one if the music is clear
  (Music >= STRONG_MUSIC) -> ~1.5 to 3s;
- end: the mic falls back to silence for ~1s (without waiting for the
  analysis), or 2 negative analyses -> ~1 to 3s.
"""
import threading
import time

import numpy as np

MODEL = "MIT/ast-finetuned-audioset-10-10-0.4593"
START_HITS = 2
STOP_MISSES = 2
STRONG_MUSIC = 0.5
WINDOW_S = 2.0
SILENCE_S = 1.0
SILENCE_RATIO = 0.15      # silence = level below 15% of the music's...
SILENCE_FLOOR = 0.004     # ... and at least below this floor (mic background noise)


def rms(y):
    return float(np.sqrt(np.mean(np.square(y)))) if y is not None and len(y) else 0.0


class MusicWatch:
    def __init__(self, on_start, on_stop, busy, recent_audio, rate=16000, threshold=0.2, period=1.0,
                 log=print, start=True, debug=False):
        """on_start(tempo_bpm), on_stop(): called from the analysis thread.
        busy(): True while Rocky speaks (his own voice is not analyzed).
        recent_audio(seconds): latest mic audio or None
        (voice_core.recent_audio)."""
        self.on_start = on_start
        self.on_stop = on_stop
        self.busy = busy
        self.recent_audio = recent_audio
        self.rate = rate
        self.threshold = threshold
        self.period = period
        self.log = log
        self.playing = False
        self.tempo = 120.0
        self.music_level = 0.0
        # debug (--music-debug): the top 5 scores of each analysis, to tune
        # the detection on a real song (Billie Eilish's Bad Guy was detected
        # late: bass, claps, whispered voice).
        self.debug = debug
        # trace(dict): every second, the analysis or why there was none (Rocky
        # speaking, mic not listened to), to review a session afterwards (music
        # was once detected ~14s after it started, with no way to know why).
        self.trace = None
        self._hits = self._misses = 0
        if start:
            threading.Thread(target=self._loop, daemon=True).start()

    def is_music(self, scores):
        m, s = scores.get("Music", 0.0), scores.get("Speech", 0.0)
        return m >= self.threshold and m > s

    def is_silent(self, y):
        """The music stopped: the mic fell back close to the background noise."""
        return rms(y) < max(SILENCE_FLOOR, SILENCE_RATIO * self.music_level)

    def update(self, positive, strong=False):
        """Hysteresis; returns "start", "stop" or None (testable without audio)."""
        if positive:
            self._hits, self._misses = self._hits + 1, 0
        else:
            self._hits, self._misses = 0, self._misses + 1
        if not self.playing and (self._hits >= START_HITS or (strong and positive)):
            self.playing = True
            return "start"
        if self.playing and self._misses >= STOP_MISSES:
            self.playing = False
            return "stop"
        return None

    def silence(self):
        """Immediate stop (silent mic); returns "stop" if he was dancing."""
        self._hits = 0
        if self.playing:
            self.playing = False
            return "stop"
        return None

    @staticmethod
    def fold_tempo(bpm):
        """librosa sometimes doubles or halves the tempo: fold it into 60..160."""
        while bpm > 160:
            bpm /= 2
        while bpm and bpm < 60:
            bpm *= 2
        return bpm or 120.0

    def estimate_tempo(self, y):
        import librosa
        tempo, _ = librosa.beat.beat_track(y=y, sr=self.rate)
        return self.fold_tempo(float(np.atleast_1d(tempo)[0]))

    def beat_grid(self, seconds=6.0):
        """The beats of the music heard: (beat duration in s, time of the last
        beat), or None. So the robot's eyes pulse on them; redo it now and
        then, the estimated tempo drifts."""
        y = self.recent_audio(seconds)
        t_end = time.time()
        if y is None:
            return None
        import librosa
        # Comb over the onset energy: librosa's beat tracker placed the beats
        # badly (0.1-0.3s off on a noisy metronome) and got the tempo wrong
        # (~120 for 95 bpm). For each period from 60 to 160 bpm, find the
        # offset whose beats land most on strong onsets; double a tempo scores
        # as well as the tempo itself (one beat out of two), so on equal
        # scores the shortest period wins.
        hop = 256
        env = librosa.onset.onset_strength(y=y, sr=self.rate, hop_length=hop)
        if env.max() <= 0:
            return None
        step = hop / self.rate
        results = []
        for p in np.geomspace(0.375, 1.0, 500):   # 0.2% steps: a fast tempo does not drift over 6s
            offsets = np.arange(0.0, p, step)
            beats = offsets[:, None] + np.arange(0.0, len(env) * step - p * 0.5, p)[None, :]
            idx = np.clip(np.round(beats / step).astype(int), 0, len(env) - 1)
            score = env[idx].mean(axis=1)
            k = int(score.argmax())
            results.append((float(score[k]), float(p), float(offsets[k])))
        top = max(r[0] for r in results)
        near = [r for r in results if r[0] >= 0.85 * top]
        shortest = min(r[1] for r in near)
        _, period, offset = max((r for r in near if r[1] <= shortest * 1.08), key=lambda r: r[0])
        length = len(y) / self.rate
        last = offset + np.floor((length - offset) / period) * period
        return period, t_end - length + float(last)

    def _trace(self, **fields):
        if self.trace is not None:
            try:
                self.trace({"t": time.time(), "playing": self.playing, **fields})
            except Exception:  # noqa: BLE001 -- a failed trace does not stop the listening
                pass

    def _fire(self, event, scores=None):
        if event == "start":
            longer = self.recent_audio(6.0)
            self.tempo = self.estimate_tempo(longer if longer is not None else self.recent_audio(WINDOW_S))
            self.music_level = rms(self.recent_audio(WINDOW_S))
            self.log(f"[musique] musique ! (Music {(scores or {}).get('Music', 0):.2f}, ~{self.tempo:.0f} bpm)")
            self.on_start(self.tempo)
        elif event == "stop":
            self.log("[musique] music stopped")
            self.on_stop()

    def _loop(self):
        try:
            from transformers import pipeline
            clf = pipeline("audio-classification", model=MODEL, device="cpu", top_k=None)
        except Exception as e:  # noqa: BLE001 -- no network on first launch, etc.
            self.log(f"[musique] detection unavailable ({type(e).__name__}: {e})")
            return
        self.log("[musique] listening")
        while True:
            time.sleep(self.period)
            if self.busy():
                self._trace(skip="speaking")
                continue
            if self.playing:
                quiet = self.recent_audio(SILENCE_S)
                if quiet is not None and self.is_silent(quiet):
                    self._trace(skip="silence")
                    self._fire(self.silence())
                    continue
            y = self.recent_audio(WINDOW_S)
            if y is None:
                self._trace(skip="mic not listened to")
                continue
            t0 = time.time()
            try:
                scores = {r["label"]: r["score"] for r in clf({"raw": y, "sampling_rate": self.rate})}
            except Exception as e:  # noqa: BLE001
                self.log(f"[musique] analysis: {e}")
                continue
            positive = self.is_music(scores)
            top = sorted(scores.items(), key=lambda kv: -kv[1])[:4]
            self._trace(music=round(scores.get("Music", 0.0), 2), speech=round(scores.get("Speech", 0.0), 2),
                        oui=positive, analyse_s=round(time.time() - t0, 2), rms=round(rms(y), 4),
                        top={k: round(v, 2) for k, v in top})
            if self.debug:
                top = sorted(scores.items(), key=lambda kv: -kv[1])[:5]
                self.log(f"[musique] {'YES' if positive else 'no'}: " + ", ".join(f"{k} {v:.2f}" for k, v in top))
            self._fire(self.update(positive, strong=scores.get("Music", 0.0) >= STRONG_MUSIC), scores)
