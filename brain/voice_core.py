# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
voice_core.py -- Real-time voice pipeline shared by the brain's character
scripts (rocky_voice.py and others), streaming end to end:

    mic (Silero VAD) -> faster-whisper (STT, GPU)
      -> Ollama streaming (sentence by sentence)
      -> XTTS-v2 streaming (chunk by chunk, cloned voice)
      -> continuous playback on a persistent audio stream

About 1s between the end of your sentence and the start of the reply (measured).

Latency sources found and fixed:
- Ollama called via "localhost": on Windows this tries IPv6 before falling
  back to IPv4, losing ~2s on EVERY request. Use 127.0.0.1 instead.
- The LLM is unloaded after 5 min of inactivity (~12s to reload):
  keep_alive=-1 plus a warmup at startup.
- Energy-based end-of-speech detection sometimes fired 5 to 10s too late
  (background noise near the threshold). Replaced by the Silero VAD already
  bundled with faster-whisper.
- Full synthesis before playback (3 to 9s of silence): replaced by XTTS
  streaming, sentence by sentence as the LLM generates.
- Reference voice latents recomputed on every call: now computed once and
  cached on disk.
"""
import collections
import functools
import hashlib
import itertools
import json
import os
import queue
import re
import socket
import threading
import time

os.environ.setdefault("COQUI_TOS_AGREED", "1")

import accel  # before torch (see PYTORCH_ENABLE_MPS_FALLBACK)

import numpy as np
import requests
import sounddevice as sd
import soundfile as sf
import torch
# TTS (torch) must be imported BEFORE faster_whisper (ctranslate2): both
# bundle their own cuDNN, and whichever is imported first wins the DLL name
# in the process -- otherwise torch ends up with ctranslate2's cuDNN
# (missing symbol, "Could not load symbol cudnnGetLibConfig").
from TTS.api import TTS  # noqa: F401 -- re-exported for the character scripts
if not accel.IS_MAC:   # (Mac: Whisper runs on MLX, see accel.vad_session)
    from faster_whisper import WhisperModel  # noqa: F401

import llm

# 127.0.0.1, not localhost: on Windows, localhost tries ::1 first and
# Ollama only listens on IPv4 -- ~2s of timeout on every call (measured).
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
VOICE_CACHE_DIR = os.path.join(SCRIPT_DIR, "voice_cache")
MIC_RATE = 16000
TTS_RATE = 24000
VAD_FRAME = 512  # 32 ms at 16 kHz, the frame size Silero expects
# Audio devices (None = Windows default), see --mic/--speaker.
MIC_DEVICE = None
SPEAKER_DEVICE = None
OUT_LATENCY = None   # --out-latency (MME): None = PortAudio default ("high", ~0.18s measured on Windows)
# Audio output over WASAPI: 25ms buffer reported instead of 182 with MME,
# about 0.15s less before each reply; no audio gap in 30s with XTTS and
# Whisper both busy (measured in silence). The mic stays on MME (32ms
# reported, vs 64 on WASAPI). Falls back to MME if WASAPI fails.
OUT_API = "wasapi"
# Wait after the reply ends before reopening the mic (see
# Player.wait_until_idle); None = default calculation (~0.5s).
ECHO_GUARD_S = None


def _hostapi(name):
    for i, a in enumerate(sd.query_hostapis()):
        if name.lower() in a["name"].lower():
            return i
    return None


def find_device(query, kind, api=None):
    """sounddevice index of an 'input'/'output' device: a number, or part of
    its name (case insensitive). On Windows each device appears once per
    audio API: prefer `api` if given, otherwise the default device's API
    (usually MME, which accepts the mic's 16 kHz)."""
    if query is None or query == "":
        return None
    if str(query).isdigit():
        return int(query)
    devices = sd.query_devices()
    channels = "max_input_channels" if kind == "input" else "max_output_channels"
    matches = [i for i, d in enumerate(devices) if d[channels] > 0 and query.lower() in d["name"].lower()]
    if not matches:
        raise SystemExit(f"no {kind} device whose name contains {query!r} -- see --list-devices")
    if api is not None and any(devices[i]["hostapi"] == api for i in matches):
        return next(i for i in matches if devices[i]["hostapi"] == api)
    default = sd.default.device[0 if kind == "input" else 1]
    if default is not None and default >= 0:
        api = devices[default]["hostapi"]
        matches = [i for i in matches if devices[i]["hostapi"] == api] or matches
    return matches[0]


def output_device():
    """(device, settings) for the audio output: over WASAPI if OUT_API asks
    for it and the device exists there, otherwise SPEAKER_DEVICE (MME)."""
    if OUT_API == "wasapi":
        try:
            api = _hostapi("WASAPI")
            if api is not None:
                dev = (find_device(_SPEAKER_QUERY, "output", api) if _SPEAKER_QUERY
                       else sd.query_hostapis(api)["default_output_device"])
                if dev is not None and dev >= 0 and sd.query_devices(dev)["hostapi"] == api:
                    return dev, sd.WasapiSettings(auto_convert=True)
        except (Exception, SystemExit):  # noqa: BLE001 -- no WASAPI: fall back to MME
            pass
    return SPEAKER_DEVICE, None


def apply_device_args(args):
    global MIC_DEVICE, SPEAKER_DEVICE, OUT_LATENCY, OUT_API
    if args.list_devices:
        print(sd.query_devices())
        raise SystemExit(0)
    global _MIC_QUERY, _SPEAKER_QUERY
    _MIC_QUERY, _SPEAKER_QUERY = args.mic, args.speaker
    MIC_DEVICE = find_device(args.mic, "input")
    SPEAKER_DEVICE = find_device(args.speaker, "output")
    OUT_LATENCY = getattr(args, "out_latency", None)
    OUT_API = getattr(args, "out_api", OUT_API)
    global MIC_ALWAYS_ON, ECHO_GUARD_S
    ECHO_GUARD_S = getattr(args, "echo_guard", None)
    if getattr(args, "mic_always_on", False) and MIC_ALWAYS_ON is None:
        MIC_ALWAYS_ON = AlwaysOnMic()
    for label, dev in (("mic", MIC_DEVICE), ("output", SPEAKER_DEVICE)):
        if dev is not None:
            print(f"[audio] {label}: {sd.query_devices(dev)['name']}")


_MIC_QUERY = _SPEAKER_QUERY = None


def refresh_devices():
    """Device reconnected (DJI receiver, Bluetooth speaker): Windows may give
    it a different index, so we look it up again by name."""
    global MIC_DEVICE, SPEAKER_DEVICE
    try:
        sd._terminate()   # PortAudio only sees new devices after reinit
        sd._initialize()
    except Exception:  # noqa: BLE001
        pass
    for kind, query in (("input", _MIC_QUERY), ("output", _SPEAKER_QUERY)):
        if query:
            try:
                dev = find_device(query, kind)
            except (Exception, SystemExit):  # noqa: BLE001 -- not back (yet): keep the old index
                continue
            if kind == "input":
                MIC_DEVICE = dev
            else:
                SPEAKER_DEVICE = dev


def rms(block):
    return float(np.sqrt(np.mean(block.astype(np.float64) ** 2))) if len(block) else 0.0


# ---------------------------------------------------------------- audio out

class Player:
    """Output stream kept open all the time, fed from a queue of chunks.

    Replaces sd.play() for each sentence: no reopening the device (which cut
    the start of the audio on Windows), and the chunks streamed by XTTS
    follow each other without a gap.

    Hiss (KEEPALIVE): the JBL Go 3 cuts its amp on a perfectly silent signal.
    The camera-shutter sound (a quarter second after a blank) was swallowed,
    and after a long silence it stopped playing voice at all. A very faint
    hiss keeps it awake. Added outside the voice track."""
    KEEPALIVE = 1e-4   # about -80 dB: 3e-4 (-70 dB) could be heard
    # WASAPI output buffer (small gaps heard on the PC): "low" (~25 ms) left
    # the sound card with nothing as soon as Python was late to fill it
    # (Whisper checking for sentence ends, on top of XTTS and the LLM); 0.1s
    # isn't noticeable as delay and absorbs those stalls.
    WASAPI_LATENCY_S = 0.1

    def __init__(self, rate):
        self.rate = rate
        self.underflows = self._underflows_said = 0   # the sound card ran out of audio (see _callback)
        self.chunks = collections.deque()
        self.lock = threading.Lock()
        self.cur = np.zeros(0, dtype=np.float32)
        self.pos = 0
        self.muted = False
        self.gain = 1.0    # "speak louder" (see rocky_voice [voice: louder])
        self.effect = None  # effect applied to the voice, chunk by chunk (fly buzz), or None
        self.level = 0.0   # level of what is currently playing (0..1), for the robot's eye
        self._rec = None   # voice track (start_recording): queue of blocks to a writer thread
        self.t_callback = time.time()
        self._open()
        print(f"[audio] output {self.api}, reported latency: {self.stream.latency:.3f}s (not counting a Bluetooth speaker)")

    def _open(self):
        dev, wasapi = output_device()
        if wasapi is not None:
            try:
                self.stream = sd.OutputStream(samplerate=self.rate, channels=1, dtype="float32",
                                              callback=self._callback, device=dev, latency=self.WASAPI_LATENCY_S,
                                              extra_settings=wasapi)
                self.stream.start()
                self.api = "WASAPI"
                self.t_callback = time.time()
                return
            except Exception as e:  # noqa: BLE001 -- fall back to MME, the previous setting
                print(f"[audio] WASAPI output failed ({e}) -- MME")
        latency = OUT_LATENCY or (self.WASAPI_LATENCY_S if accel.IS_MAC else None)   # same margin on a Mac
        self.stream = sd.OutputStream(samplerate=self.rate, channels=1, dtype="float32", callback=self._callback,
                                      device=SPEAKER_DEVICE, **({"latency": latency} if latency else {}))
        self.stream.start()
        self.api = "CoreAudio" if accel.IS_MAC else "MME"
        self.t_callback = time.time()

    def _alive(self):
        """Is the output still running? A Bluetooth speaker going to sleep
        (the JBL cuts itself off after a while with no sound) stops the
        stream or its callbacks with no visible error."""
        try:
            return self.stream.active and time.time() - self.t_callback < 1.0
        except Exception:  # noqa: BLE001
            return False

    def _reopen(self):
        print("[audio] audio output stopped responding (speaker asleep?) -- reopening")
        try:
            self.stream.abort()
            self.stream.close()
        except Exception:  # noqa: BLE001
            pass
        refresh_devices()
        try:
            self._open()
            print("[audio] audio output reopened")
        except Exception as e:  # noqa: BLE001 -- will retry on the next sentence
            print(f"[audio] audio output unavailable ({e})")
            with self.lock:   # do not wait for sound that will not come out
                self.chunks.clear()
                self.cur = np.zeros(0, dtype=np.float32)
                self.pos = 0

    def push(self, audio):
        if self.underflows != self._underflows_said:
            print(f"[audio] the sound card ran out of audio ({self.underflows - self._underflows_said} time(s)): "
                  f"possible small glitch")
            self._underflows_said = self.underflows
        if len(audio):
            if not self._alive():
                self._reopen()
            audio = np.ascontiguousarray(audio, dtype=np.float32)
            if self.effect is not None:
                audio = np.ascontiguousarray(self.effect(audio), dtype=np.float32)
            if self.gain != 1.0:
                audio = np.clip(audio * self.gain, -1.0, 1.0)
            with self.lock:
                if not self.muted:
                    self.chunks.append(audio)

    def mute(self, on=True):
        """Cuts off the current speech right away and ignores the rest while
        muted (e.g. taking back control of the robot while the character
        speaks)."""
        with self.lock:
            self.muted = on
            if on:
                self.chunks.clear()
                self.cur = np.zeros(0, dtype=np.float32)
                self.pos = 0

    def _callback(self, outdata, frames, time_info, status):
        self.t_callback = time.time()
        if status and status.output_underflow:
            self.underflows += 1   # reported outside the callback (see push)
        out = outdata[:, 0]
        filled = 0
        with self.lock:
            while filled < frames:
                if self.pos >= len(self.cur):
                    if not self.chunks:
                        break
                    self.cur = self.chunks.popleft()
                    self.pos = 0
                n = min(frames - filled, len(self.cur) - self.pos)
                out[filled:filled + n] = self.cur[self.pos:self.pos + n]
                filled += n
                self.pos += n
        out[filled:] = 0.0
        # Voice RMS is about 0.05-0.25: x4 to fill the 0..1 range.
        self.level = min(1.0, 4.0 * float(np.sqrt(np.mean(out * out)))) if filled else 0.0
        if filled:
            self.t_last_audio = time.time() + self.stream.latency   # actual end of the audio
        if self._rec is not None:
            self._rec.put(out.copy())   # never write to disk from the audio callback
        if self.KEEPALIVE:
            out += (np.random.standard_normal(frames) * self.KEEPALIVE).astype(np.float32)   # added after the voice track

    def stop_recording(self):
        q, self._rec = self._rec, None
        if q is not None:
            q.put(None)
            self._rec_thread.join(timeout=5)

    def busy(self):
        with self.lock:
            return self.pos < len(self.cur) or bool(self.chunks)

    def remaining(self):
        """Seconds of audio still queued."""
        with self.lock:
            return (len(self.cur) - self.pos + sum(len(c) for c in self.chunks)) / self.rate

    def wait_until_idle(self):
        # Never wait forever: if the output dies mid-sentence, reopen it; and
        # at worst, give up on the end of the sentence.
        deadline = time.time() + self.remaining() + 5.0
        while self.busy():
            if not self._alive():
                self._reopen()
                deadline = time.time() + self.remaining() + 5.0
            if time.time() > deadline:
                print("[audio] the end of the sentence isn't coming out -- giving up")
                self.mute(True)
                self.mute(False)
                break
            time.sleep(0.02)
        # Let the device drain its buffer BEFORE reopening the mic. Windows
        # buffers beyond the latency PortAudio reports (0.18s here), and
        # reopening the mic while the end of the sentence was still playing
        # used to cut it off (Windows lowers other sounds by 80% by default
        # when it detects a "communication"). ECHO_GUARD_S (--echo-guard)
        # overrides this calculation, to try a shorter wait.
        time.sleep(ECHO_GUARD_S if ECHO_GUARD_S is not None else max(0.4, 2 * self.stream.latency) + 0.1)

    def close(self):
        self.stream.stop()
        self.stream.close()
        self.stop_recording()


ROBOT_AUDIO_PORT = 8091       # see rocky_audio_sink.py on the Pi
ROBOT_AUDIO_BLOCK_S = 0.02
ROBOT_AUDIO_LATENCY_S = 0.4   # Pi buffer (0.2s) + Bluetooth A2DP to the JBL (~0.2s)


class _NetStream:
    """What Player expects from its stream (reported latency, active)."""

    def __init__(self, latency):
        self.latency = latency
        self.active = True

    def stop(self):
        self.active = False

    close = abort = stop


class RobotPlayer(Player):
    """Like Player, but the voice goes to the robot's Pi over WiFi, which
    plays it on the JBL over Bluetooth (the JBL connected directly to the PC
    used to cut off as soon as it moved away; see rocky_audio_sink.py).

    A thread paces the output like the sound card would: a 20ms block every
    20ms, silences included (the continuous stream keeps the JBL awake),
    with the same _callback as Player (level for the eye, voice track, end
    of sound for the timeline). Lost connection (WiFi): the sound from that
    moment is lost, Rocky carries on, reconnecting every 2s."""

    KEEPALIVE = 0.0   # the Pi recognizes silence by its zeros (rocky_audio_sink), and keeps the JBL awake itself

    def __init__(self, rate, host, port=ROBOT_AUDIO_PORT):
        self.host, self.port = host, port
        self.sock = None
        self._last_try = 0.0
        super().__init__(rate)

    def _open(self):
        self._connect()   # robot unreachable at startup: exception, caller falls back to the PC
        self.stream = _NetStream(ROBOT_AUDIO_LATENCY_S)
        self.api = f"robot ({self.host}, Pi's JBL)"
        self.t_callback = time.time()
        threading.Thread(target=self._pump, daemon=True).start()

    def _connect(self):
        s = socket.create_connection((self.host, self.port), timeout=2.0)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        s.settimeout(1.0)
        self.sock = s

    def _alive(self):
        return True   # reconnection is handled by _pump

    def _pump(self):
        n = int(self.rate * ROBOT_AUDIO_BLOCK_S)
        block = np.zeros((n, 1), dtype=np.float32)
        t_next = time.time()
        while self.stream.active:
            t_next += ROBOT_AUDIO_BLOCK_S
            delay = t_next - time.time()
            if delay > 0:
                time.sleep(delay)
            elif delay < -0.2:
                t_next = time.time()   # PC too busy: don't catch up in a burst
            self._callback(block, n, None, None)
            self._send((np.clip(block[:, 0], -1.0, 1.0) * 32767).astype("<i2").tobytes())

    def _send(self, pcm):
        if self.sock is None:
            if time.time() - self._last_try < 2.0:
                return
            self._last_try = time.time()
            try:
                self._connect()
                print("[audio] robot: voice reconnected")
            except OSError:
                return
        try:
            self.sock.sendall(pcm)
        except OSError:
            print("[audio] robot: voice link dropped (WiFi?) -- reconnecting")
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
            self._last_try = time.time()

    def close(self):
        self.stream.stop()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.stop_recording()


class SilenceLimiter:
    """Caps internal gaps to max_pause, while streaming (chunk by chunk,
    state kept between chunks).

    XTTS leaves pauses that are much too long after every period or comma.
    The excess is removed on the fly; each cut is softened by a short fade
    on both sides, otherwise splicing two raw segments creates a tiny click
    (the "silence" is never perfectly at zero). One block is held back
    internally (20ms) so it can be faded before being emitted."""

    def __init__(self, rate, max_pause, block_seconds=0.02, thresh=0.02, fade_seconds=0.006):
        self.block = int(rate * block_seconds)
        self.max_blocks = max(1, int(max_pause / block_seconds))
        self.thresh = thresh
        self.fade = max(1, int(rate * fade_seconds))
        self.rest = np.zeros(0, dtype=np.float32)
        self.held = None
        self.run = 0
        self.cut_pending = False

    def process(self, audio):
        x = np.concatenate([self.rest, audio.astype(np.float32)])
        n_full = len(x) // self.block
        out = []
        for i in range(n_full):
            b = x[i * self.block:(i + 1) * self.block].copy()
            if rms(b) < self.thresh:
                self.run += 1
                keep = self.run <= self.max_blocks
            else:
                self.run = 0
                keep = True
            if not keep:
                self.cut_pending = True
                continue
            if self.cut_pending:
                if self.held is not None:
                    self.held[-self.fade:] *= np.linspace(1.0, 0.0, self.fade, dtype=np.float32)
                b[:self.fade] *= np.linspace(0.0, 1.0, self.fade, dtype=np.float32)
                self.cut_pending = False
            if self.held is not None:
                out.append(self.held)
            self.held = b
        self.rest = x[n_full * self.block:]
        return np.concatenate(out) if out else np.zeros(0, dtype=np.float32)

    def flush(self):
        out = [a for a in (self.held, self.rest) if a is not None and len(a)]
        self.held, self.rest = None, np.zeros(0, dtype=np.float32)
        if not out:
            return np.zeros(0, dtype=np.float32)
        tail = np.concatenate(out)
        n = min(len(tail), int(TTS_RATE * 0.03))
        if n:
            tail[-n:] *= np.linspace(1.0, 0.0, n, dtype=np.float32)
        return tail


def fade_in(audio, seconds=0.06):
    n = min(len(audio) // 2, int(TTS_RATE * seconds))
    if n:
        audio = audio.copy()
        audio[:n] *= np.linspace(0.0, 1.0, n, dtype=np.float32)
    return audio


# ----------------------------------------------------------------- audio in

class StreamingVAD:
    """Silero VAD (the ONNX model already bundled with faster-whisper), run
    frame by frame while keeping the LSTM state between frames."""

    CONTEXT = 64

    def __init__(self):
        self.session = accel.vad_session()
        self.reset()

    def reset(self):
        self.h = np.zeros((1, 1, 128), dtype=np.float32)
        self.c = np.zeros((1, 1, 128), dtype=np.float32)
        self.context = np.zeros(self.CONTEXT, dtype=np.float32)

    def __call__(self, frame):
        x = np.concatenate([self.context, frame]).reshape(1, -1).astype(np.float32)
        out, self.h, self.c = self.session.run(None, {"input": x, "h": self.h, "c": self.c})
        self.context = frame[-self.CONTEXT:]
        return float(np.asarray(out).reshape(-1)[0])


def endpoint(frames_iter, vad, silence_seconds, max_seconds, interrupt=None, start_frames=3,
             preroll_seconds=0.3, speech_thresh=0.5, silence_thresh=0.35, early=None, early_seconds=0.3,
             info=None, on_start=None):
    """Consumes 512-sample frames until a speech turn ends: waits for speech
    to start (no limit), then stops after silence_seconds of non-speech per
    the VAD (or max_seconds as a fallback). Returns the kept audio (with a
    short pre-roll before the start).

    interrupt: optional function checked about twice a second while no one
    is speaking; if it returns True, listening is abandoned and None is
    returned (the character wants to speak on its own).

    early (latency): function audio -> (text, sentence_finished), started in
    a thread after early_seconds of silence, while listening continues. If
    the sentence is finished, we stop there without waiting for the full
    silence_seconds; either way the transcription is already done. If you
    start talking again in the meantime, it is discarded. info (dict)
    receives "text" (the transcription already done, or absent) and
    "t_speech_end" (time of your last syllable).

    on_start: called (without waiting: it must return control right away) as
    soon as you start talking, see rocky_voice.prefill_start."""
    vad.reset()
    info = {} if info is None else info
    frames = []
    speech_start = None
    voiced_run = 0
    silent_run = 0
    silent_needed = int(silence_seconds * MIC_RATE / VAD_FRAME)
    early_needed = max(1, int(early_seconds * MIC_RATE / VAD_FRAME))
    # Transcription started about 0.1s before early_seconds: Whisper
    # sometimes takes 0.4s instead of 0.15 (first sentence after quiet) and
    # used to arrive after the end of the silence. The early cutoff itself
    # still happens at early_seconds.
    start_needed = max(1, early_needed - 3)
    max_frames = int(max_seconds * MIC_RATE / VAD_FRAME)
    keep_before = int(1 * MIC_RATE / VAD_FRAME)
    preroll = int(preroll_seconds * MIC_RATE / VAD_FRAME)
    job = None   # early transcription in progress: {"result": None or (text, finished)}
    for frame in frames_iter:
        frames.append(frame)
        p = vad(frame)
        if speech_start is None:
            voiced_run = voiced_run + 1 if p >= speech_thresh else 0
            if voiced_run >= start_frames:
                speech_start = len(frames) - start_frames
                info["t_speech_end"] = time.time()
                SPEECH["t_start"] = SPEECH["t_voice"] = info["t_speech_end"]
                SPEECH["active"] = True
                if on_start is not None:
                    on_start()
            else:
                if len(frames) > 5 * keep_before:
                    frames = frames[-keep_before:]
                if interrupt is not None and voiced_run == 0 and len(frames) % 16 == 0 and interrupt():
                    return None
            continue
        if p < silence_thresh:
            silent_run += 1
        else:
            silent_run = 0
            job = None   # you started talking again: the early transcription no longer applies
            info["t_speech_end"] = SPEECH["t_voice"] = time.time()
        if early is not None and job is None and silent_run == start_needed:
            snap = np.concatenate(frames[max(0, speech_start - preroll):])
            job = {"result": None}

            def run(j=job, a=snap):
                t = time.time()
                j["result"] = early(a)
                info["early_stt_s"] = time.time() - t
            threading.Thread(target=run, daemon=True).start()
        if job is not None and job["result"] is not None and job["result"][1] and silent_run >= early_needed:
            break   # sentence finished: no need to wait for the full silence
        if silent_run >= silent_needed or len(frames) - speech_start >= max_frames:
            break
    if speech_start is None:
        return np.zeros(0, dtype=np.float32)
    if job is not None:
        while job["result"] is None:   # already started: faster than starting over
            time.sleep(0.005)
        info["text"] = job["result"][0]
    return np.concatenate(frames[max(0, speech_start - preroll):])


# Someone is talking right now (between the detected start and the end of a
# speech turn): Whisper's keepwarm (rocky_voice.whisper_keepwarm) waits.
# t_start / t_voice: start of your speech turn, your last syllable (its
# small nods when you pause, see gaze.Gaze.nod).
SPEECH = {"active": False, "t_start": 0.0, "t_voice": 0.0}

# Last seconds heard (timestamped), for music detection (see music.py): the
# mic is only open while listening, hence the gaps.
RECENT = collections.deque(maxlen=int(10 * MIC_RATE / VAD_FRAME))


def recent_audio(seconds):
    """The last `seconds` seconds from the mic, or None if the mic wasn't
    listening for (almost) all of that time."""
    since = time.time() - seconds
    frames = [f for t, f in list(RECENT) if t >= since]
    if len(frames) * VAD_FRAME < 0.8 * seconds * MIC_RATE:
        return None
    return np.concatenate(frames)


class AlwaysOnMic:
    """Mic opened only once for the whole session (--mic-always-on):
    reopening the MME stream on every turn loses about 0.16s of audio
    (measured: 88 blocks received in 3s vs 93), which is the start of your
    sentence if you answer quickly. On every turn, whatever was captured
    before (while the character was talking) is discarded: it isn't heard
    any more than before."""

    def __init__(self):
        self.stream = None
        self.device = None
        self.blocks = collections.deque(maxlen=int(3 * MIC_RATE / VAD_FRAME))
        self.event = threading.Event()

    def _callback(self, indata, frames, time_info, status):
        self.blocks.append(indata[:, 0].copy())
        self.event.set()

    def _open(self):
        if self.stream is not None and self.device == MIC_DEVICE and self.stream.active:
            return
        self.close()
        self.stream = sd.InputStream(samplerate=MIC_RATE, channels=1, dtype="float32", blocksize=VAD_FRAME,
                                     device=MIC_DEVICE, callback=self._callback)
        self.device = MIC_DEVICE
        self.stream.start()

    def close(self):
        stream, self.stream = self.stream, None
        if stream is not None:
            try:
                stream.abort()
                stream.close()
            except Exception:  # noqa: BLE001
                pass

    def frames(self):
        self._open()
        self.blocks.clear()
        while True:
            try:
                yield self.blocks.popleft()
            except IndexError:
                self.event.clear()
                if self.blocks:
                    continue
                if not self.event.wait(1.0):
                    self.close()   # mic unplugged...: reopened on the next turn (see refresh_devices)
                    raise RuntimeError("the mic isn't giving anything anymore")


MIC_ALWAYS_ON = None   # AlwaysOnMic if --mic-always-on


def mic_frames():
    if MIC_ALWAYS_ON is not None:
        for frame in MIC_ALWAYS_ON.frames():
            RECENT.append((time.time(), frame))
            yield frame
        return
    with sd.InputStream(samplerate=MIC_RATE, channels=1, dtype="float32", blocksize=VAD_FRAME,
                        device=MIC_DEVICE) as stream:
        while True:
            block, _ = stream.read(VAD_FRAME)
            frame = block[:, 0].copy()
            RECENT.append((time.time(), frame))
            yield frame


def record_utterance(vad, silence_seconds, max_seconds, interrupt=None, early=None, early_seconds=0.3, info=None,
                     on_start=None):
    """Returns (audio, end time); audio is None if interrupt() asked for the
    floor before you started talking. early / info / on_start: see endpoint
    (early transcription, start of your speech)."""
    print("[mic] your turn...")
    info = {} if info is None else info
    try:
        audio = endpoint(mic_frames(), vad, silence_seconds, max_seconds, interrupt, early=early,
                         early_seconds=early_seconds, info=info, on_start=on_start)
    finally:
        SPEECH["active"] = False
    t_end = time.time()
    if audio is not None:
        quick = " (sentence finished: early cutoff)" if "text" in info and \
            t_end - info.get("t_speech_end", t_end) < silence_seconds - 0.05 else ""
        stt = f", transcribed in {info['early_stt_s']:.2f}s during the silence" if "early_stt_s" in info else ""
        print(f"[mic] end of speech detected ({len(audio) / MIC_RATE:.1f}s kept{stt}){quick}")
    return audio, t_end


_WHISPER_HALLUCINATIONS = ("amara.org", "sous-titres réalisés", "sous-titres par", "sous-titrage", "merci d'avoir regardé",
                           "thanks for watching", "thank you for watching", "abonnez-vous")


def transcribe(whisper, audio, language="fr", hotwords=None):
    """hotwords: words to favor, e.g. "Rocky" (with a synthetic voice:
    first name recognized 23/40 -> 30-34/40, no false call over 30 trap
    sentences, same time; an initial_prompt made it hear "Rocky" as "Ricky").
    beam_size=1 (same test, 80 sentences from 5 voices): 30ms less (105
    instead of 137ms), first name recognized the same (33/40, 0 false
    call), and the final period landed on a finished sentence more often
    (early turn end 48/50 instead of 42) without landing more often on a
    sentence cut mid-way (27/50 vs 26)."""
    segments, _ = whisper.transcribe(audio, language=language, condition_on_previous_text=False, beam_size=1,
                                     **({"hotwords": hotwords} if hotwords else {}))
    text = " ".join(seg.text.strip() for seg in segments).strip()
    if any(h in text.lower() for h in _WHISPER_HALLUCINATIONS):
        return ""
    return text


# ---------------------------------------------------------------------- LLM

def ollama_warmup(model, system_prompt, extra=None, options=None):
    """Loads the model into VRAM for good (keep_alive=-1) and caches the
    system prompt on the Ollama side -- the first real turn no longer has to
    do it. options must have the same num_ctx as the real requests, or
    Ollama reloads the model on the first turn. Ollama or llama.cpp (see
    llm.py)."""
    llm.warmup(model, system_prompt, extra=extra, options=options)


def ollama_unload(model):
    """Frees the VRAM when leaving (the model is loaded with keep_alive=-1)."""
    llm.unload(model)


_SENTENCE_END = re.compile(r"[.?!…]+[\"»”)]*(?=\s)")
_JUNK = re.compile(r"[*_#\"«»“”()\[\]]")
# Silent commands slipped by the LLM into its reply, e.g. "[point: left]"
# (brackets or parentheses): never spoken.
_TAG = re.compile(r"[\[(]\s*([A-Za-z_]+)\s*:\s*([^\])]*?)\s*[\])]")
# His silent plan (understand.PLAN_NOTE), with dots and parentheses inside, and
# the same still being written: nothing is spoken until it is closed.
_THINK = re.compile(r"\[\s*(think)\s*:\s*([^\]]*?)\s*\]", re.IGNORECASE)
_OPEN_THINK = re.compile(r"\[\s*think\s*:[^\]]*$", re.IGNORECASE)
# Written without its name ("[turn_left]", "turn_left."): not spoken either.
_BARE_TAG = re.compile(r"\[\s*([a-z]+(?:_[a-z]+)*)\s*\]|\b([a-z]+(?:_[a-z]+)+)\b", re.IGNORECASE)


def clean_for_tts(text):
    text = text.replace("...", ".").replace("…", ".").replace("’", "'")
    return re.sub(r"\s+", " ", _JUNK.sub("", text)).strip()


def extract_tags(text, on_tag=None):
    """Removes the [name: value] commands from the text, calling
    on_tag(name, value) for each one (in order)."""
    if on_tag is not None:
        for m in _THINK.finditer(text):
            on_tag("think", m.group(2))
    text = _THINK.sub(" ", text)
    if on_tag is not None:
        for m in _TAG.finditer(text):
            on_tag(m.group(1).lower(), m.group(2).strip())
        for m in _BARE_TAG.finditer(_TAG.sub(" ", text)):
            on_tag("move", (m.group(1) or m.group(2)).lower())   # (an unknown movement is ignored)
    return _BARE_TAG.sub(" ", _TAG.sub(" ", text))


def _sentence_end(text):
    """End of the first sentence, or 0. A dot inside a command does not count."""
    tags = [m.span() for tag in (_THINK, _TAG) for m in tag.finditer(text)]
    for m in _SENTENCE_END.finditer(text):
        if not any(a <= m.start() < b for a, b in tags):
            return m.end()
    return 0


SHORT_PIECE_CHARS = 15   # below this, a sentence never goes to the voice alone
FIRST_HOLD_S = 0.25      # max wait on the 1st chunk to see if a short sentence follows


class FinalPiece(str):
    """A chunk stream_sentences delivers once the LLM is done: its synthesis
    no longer shares the GPU with it, so checking its end (trim_tail) does
    not leave gaps (see speak_reply check_final_only)."""


def stream_sentences(model, messages, max_sentences, max_chars, min_chars=60, extra=None, options=None,
                     on_tag=None, first_min_chars=None):
    """Streams the reply and delivers it sentence by sentence as soon as a
    sentence is complete. Merges short sentences with the next one up to
    min_chars: XTTS "goes off the rails" much more often on short text
    (measured: chunks under ~30 characters account for most of the odd
    sentence endings). Cuts the stream as soon as the length limit is
    reached -- always on a complete sentence, never in the middle.

    extra: fields added to the Ollama request (e.g. {"think": False}).
    options: Ollama options added to the defaults (e.g. num_ctx).
    on_tag: called for each [name: value] command found, right when its
    sentence is delivered -- so just before that sentence is spoken.
    first_min_chars: threshold for the FIRST chunk (default min_chars); lower
    makes the voice start sooner (measured: 30 characters ready ~0.15s before 50)."""
    first_min_chars = min_chars if first_min_chars is None else first_min_chars
    buf = ""
    pending = ""
    emitted_chars = 0
    sentences = 0
    # A ready chunk is held back to see the next sentence first: a very
    # short sentence ("Curious.", "It's asleep.") used to go to the voice
    # ALONE at the end of a reply, and XTTS fails on it 38% of the time
    # under 15 characters (measured): "truncated sentence endings" (12
    # chunks out of 87 in practice). It is now glued to the previous chunk.
    # As soon as the next sentence goes over SHORT_PIECE_CHARS, the chunk is
    # released; the 1st one never waits more than FIRST_HOLD_S (the voice
    # starts only slightly later).
    held, held_t = None, 0.0
    # Ollama or llama.cpp (see llm.py); a final None means the reply is done.
    # Leaving the loop closes the stream: generation stops server side.
    gen = llm.stream_chat(model, messages, options=options, extra=extra)
    done = False

    def mark(text):   # (see FinalPiece)
        return FinalPiece(text) if done or sentences >= max_sentences else text
    try:
        for piece in itertools.chain(gen, [None]):
            done = piece is None
            buf += piece or ""
            if _OPEN_THINK.search(buf):
                if not done:
                    continue
                buf = _OPEN_THINK.sub("", buf)   # never closed: not spoken
            parts = []
            while (end := _sentence_end(buf)):
                parts.append(buf[:end])
                buf = buf[end:]
            if done and buf.strip():
                parts.append(buf)
                buf = ""
            for i, raw in enumerate(parts):
                part = clean_for_tts(extract_tags(raw, on_tag))
                if not part:
                    continue
                sentences += 1
                if held is not None:
                    if len(part) < SHORT_PIECE_CHARS:
                        held = f"{held} {part}"   # too short to go alone
                        if sentences >= max_sentences:
                            yield mark(held)
                            return
                        continue
                    yield mark(held)
                    emitted_chars += len(held)
                    held = None
                pending = f"{pending} {part}".strip()
                last = done and i == len(parts) - 1
                need = first_min_chars if emitted_chars == 0 else min_chars
                if len(pending) < need and not last and sentences < max_sentences:
                    continue
                if emitted_chars and emitted_chars + len(pending) > max_chars:
                    return
                if len(pending) > max_chars:
                    pending = pending[:max_chars].rsplit(" ", 1)[0].rstrip(",;:- ")
                if last or sentences >= max_sentences:
                    yield mark(pending)
                    return
                held, held_t, pending = pending, time.time(), ""
            if held is not None and (len(clean_for_tts(extract_tags(buf))) >= SHORT_PIECE_CHARS
                                     or (emitted_chars == 0 and time.time() - held_t > FIRST_HOLD_S)):
                # the next sentence will be long enough, or the 1st chunk has waited enough
                yield mark(held)
                emitted_chars += len(held)
                held = None
            if done:
                break
    finally:
        gen.close()
    if held:
        yield FinalPiece(held)
    if pending:
        yield FinalPiece(pending)


# ---------------------------------------------------------------------- TTS

BUILTIN_PREFIX = "builtin:"


def voice_exists(speaker_wav):
    return speaker_wav.startswith(BUILTIN_PREFIX) or os.path.exists(speaker_wav)


XTTS_NAME = "tts_models/multilingual/multi-dataset/xtts_v2"


def _zeros_half(ids, dim):
    return torch.zeros((ids.shape[0], ids.shape[1], dim), device=ids.device, dtype=torch.float16)


def load_xtts(half=True, device="auto"):
    """XTTS-v2 on the GPU. half: its GPT (441M of 467M parameters) in half
    precision: 588 MB less VRAM, same speed (1st sound 358ms vs 340, same
    2.7x real time), same voice (6 sentences: 6% word errors for Whisper in
    both cases, same 0.91 timbre match). The conditioning encoders stay in
    fp32 (computing a new voice, see load_voice); so does the HiFi-GAN
    decoder (small, more sensitive).
    device: "auto" = NVIDIA GPU, else Mac GPU (MLX, see brain-mac/xtts_mlx.py;
    "mps" is the same GPU through PyTorch, slower), else CPU."""
    if device == "auto" and accel.has_mlx():
        device = "mlx"
    if device == "mlx":
        import xtts_mlx
        return xtts_mlx.install(TTS(XTTS_NAME).synthesizer.tts_model)
    device = accel.torch_device(device)
    model = TTS(XTTS_NAME).to(device).synthesizer.tts_model
    if device == "mps":
        import xtts_mps
        xtts_mps.place_decoder(model)
    if half and device != "cpu":   # (half precision is slow on a CPU)
        g = model.gpt
        g.half()
        for keep in ("conditioning_encoder", "conditioning_perceiver"):
            if getattr(g, keep, None) is not None:
                getattr(g, keep).float()
        # GPT-2 positions replaced by zeros in XTTS, created in fp32: they
        # were pushing the whole network back to fp32 (dtype mismatch)
        g.gpt.wpe = functools.partial(_zeros_half, dim=g.gpt.wpe.keywords["dim"])
        dec = model.hifigan_decoder
        decode = dec.forward
        dec.forward = lambda latents, g=None: decode(latents.float(), g=None if g is None else g.float())
    return model


def load_voice(model, speaker_wav):
    """Conditioning latents for the cloned voice, computed once (~10s for a
    33s clip) then cached on disk. Same settings as tts_to_file to keep
    exactly the same voice. GPT latent in the GPT's own dtype (fp16 after
    load_xtts)."""
    gpt, spk, key = _load_voice(model, speaker_wav)
    return gpt.to(model.gpt.text_embedding.weight.dtype), spk, key


def _load_voice(model, speaker_wav):
    if speaker_wav.startswith(BUILTIN_PREFIX):
        # "Studio" voice shipped with XTTS-v2 (58 of them, see voices.py
        # --list): its latents are already computed in the model.
        name = speaker_wav[len(BUILTIN_PREFIX):]
        if name not in model.speaker_manager.speakers:
            raise SystemExit(f"[voice] no studio voice called \"{name}\": see brain/voices.py --list "
                             "(ROCKY_VOICE in settings.conf, or --speaker-wav)")
        d = model.speaker_manager.speakers[name]
        return d["gpt_cond_latent"].to(model.device), d["speaker_embedding"].to(model.device), speaker_wav
    c = model.config
    settings = {"gpt_cond_len": c.gpt_cond_len, "gpt_cond_chunk_len": c.gpt_cond_chunk_len,
                "max_ref_length": c.max_ref_len, "sound_norm_refs": c.sound_norm_refs}
    st = os.stat(speaker_wav)
    key = hashlib.md5(f"{os.path.abspath(speaker_wav)}|{st.st_size}|{st.st_mtime}|{sorted(settings.items())}"
                      .encode("utf-8")).hexdigest()
    path = os.path.join(VOICE_CACHE_DIR, f"{key}.pt")
    if os.path.exists(path):
        d = torch.load(path)
        return d["gpt"].to(model.device), d["spk"].to(model.device), key
    print("[init] computing the voice fingerprint (once for this clip)...")
    gpt, spk = model.get_conditioning_latents(audio_path=[speaker_wav], **settings)
    os.makedirs(VOICE_CACHE_DIR, exist_ok=True)
    torch.save({"gpt": gpt.cpu(), "spk": spk.cpu()}, path)
    return gpt, spk, key


def tts_settings(model, args):
    c = model.config
    return {"temperature": args.tts_temperature, "length_penalty": c.length_penalty,
            "repetition_penalty": c.repetition_penalty, "top_k": c.top_k, "top_p": c.top_p,
            "speed": args.speed}


def render_full(model, voice, text, language, settings, max_pause):
    """Full synthesis (not streamed), for pre-rendered sentences."""
    gpt, spk = voice
    if hasattr(model, "mlx"):   # (Mac: only the streaming synthesis exists; 0 = in one block)
        wav = torch.cat(list(model.inference_stream(text, language, gpt, spk, stream_chunk_size=0, **settings)))
    else:
        wav = model.inference(text, language, gpt, spk, **settings)["wav"]
    audio = (wav.cpu().numpy() if torch.is_tensor(wav) else np.asarray(wav)).astype(np.float32)
    lim = SilenceLimiter(TTS_RATE, max_pause)
    return fade_in(np.concatenate([lim.process(audio), lim.flush()]))


def split_for_tts(sentence, max_len, min_len=45):
    """Splits a long sentence into chunks at commas/semicolons.

    While streaming, XTTS redecodes EVERYTHING already generated on every
    new chunk: the cost grows with the sentence length, and on a sentence of
    ~150 characters the synthesis used to fall behind playback (micro-cuts
    measured). Shorter chunks keep the synthesis ahead. No chunk too short
    (XTTS artifacts)."""
    if max_len <= 0 or len(sentence) <= max_len:
        return [sentence]
    pieces, cur = [], ""
    for clause in re.split(r"(?<=[,;:])\s+", sentence):
        if cur and len(cur) + 1 + len(clause) > max_len and len(cur) >= min_len:
            pieces.append(cur)
            cur = clause
        else:
            cur = f"{cur} {clause}".strip()
    if cur:
        if pieces and len(cur) < min_len:
            pieces[-1] = f"{pieces[-1]} {cur}"
        else:
            pieces.append(cur)
    return pieces


def max_piece_seconds(text, speed):
    """Plausible max raw audio duration for a piece of text.

    XTTS sometimes "overruns" at the end of a chunk: it keeps generating
    made-up syllables or noises (breathing, growls) after the text.
    Measured over dozens of chunks: ~70 ms/character median at speed 1.1,
    up to 230+ ms/character when it goes off the rails. Generation stops
    beyond this cap."""
    return (0.11 * len(text) + 0.7) * 1.1 / max(speed, 0.1)


# A chunk synthesized as one block (speak_reply whole): beyond this
# duration for its text, XTTS has gone off the rails (made-up syllables
# after the sentence; measured, ~60 ms/character at speed 1.0, 170+ when it
# derails). It is retried once, then cut at this duration.
WHOLE_S_PER_CHAR = 0.09
WHOLE_S_BASE = 0.8


def render_capped(model, voice, text, language, settings, max_pause, stats=None, tries=2):
    """Synthesizes a block, stopping as soon as XTTS goes off the rails (too
    long for the text): retried up to `tries` times, otherwise cut with a
    fade."""
    gpt, spk = voice
    budget = int((WHOLE_S_PER_CHAR * len(text) + WHOLE_S_BASE) / max(settings.get("speed", 1.0), 0.1) * TTS_RATE)
    for attempt in range(tries):
        parts, n = [], 0
        for chunk in model.inference_stream(text, language, gpt, spk, stream_chunk_size=20, **settings):
            parts.append(chunk.detach().float().cpu().numpy())
            n += len(parts[-1])
            if n > budget:
                break
        audio = np.concatenate(parts) if parts else np.zeros(0, np.float32)
        if n <= budget:
            break
        print(f"[voice] went off the rails ({n / TTS_RATE:.1f}s for {len(text)} characters)"
              + (" -- retrying" if attempt < tries - 1 else " -- cut"))
        if stats is not None:
            stats["truncated"] = stats.get("truncated", 0) + 1
    audio = audio[:budget].astype(np.float32)
    k = min(len(audio), int(TTS_RATE * 0.05))
    if k and n > budget:
        audio[-k:] *= np.linspace(1.0, 0.0, k, dtype=np.float32)
    lim = SilenceLimiter(TTS_RATE, max_pause)
    return fade_in(np.concatenate([lim.process(audio), lim.flush()]))


# A syllable invented right after the end of the text: too short to go
# past the allowed duration (render_capped). Whisper finds the last word of
# the text; beyond TAIL_EXTRA_S of extra voice, it is cut right after it.
# Whisper often ends a word 0.2 to 0.35 s before its real end (an English
# "Bad idea." once lost half of "idea"): the cut goes at the first pause
# (TAIL_PAUSE_S under TAIL_QUIET) within TAIL_SEARCH_S, else TAIL_KEEP_S
# after the word.
TAIL_EXTRA_S = 0.25
TAIL_KEEP_S = 0.35
TAIL_SEARCH_S = 0.6
TAIL_PAUSE_S = 0.06
TAIL_QUIET = 0.01
# In live mode: the voice starts playing from the beginning of the chunk,
# but after HOLD_FROM of its expected duration (EXPECT_S_PER_CHAR at speed
# 1.0, ~60-65 ms measured), it waits for synthesis to finish and be
# checked. XTTS runs ~2.7x faster than speech: the end is usually ready
# before the voice gets there. In practice, the LLM writing the next
# sentence on the same GPU can slow XTTS down, so the end arrives too late
# (gaps of 40 to 600ms mid-word were measured over a 4 min session). Cut by
# default (checked_voice feature); kept for replies synthesized as one
# block (real Rocky, his apologies).
EXPECT_S_PER_CHAR = 0.065
HOLD_FROM = 0.6


def _norm_word(w):
    return re.sub(r"[^\w]", "", w.lower())


def tail_cut(audio, word_end):
    """Where to cut after a word ending at word_end (s) according to Whisper:
    the start of the next pause, else word_end + TAIL_KEEP_S (see TAIL_*)."""
    frame = int(TTS_RATE * 0.01)
    start = int(word_end * TTS_RATE)
    zone = audio[start:start + int(TAIL_SEARCH_S * TTS_RATE)]
    n = len(zone) // frame
    if n:
        quiet = np.sqrt((zone[:n * frame].reshape(n, frame) ** 2).mean(axis=1)) < TAIL_QUIET
        need = max(1, round(TAIL_PAUSE_S / 0.01))
        run = 0
        for i, q in enumerate(quiet):
            run = run + 1 if q else 0
            if run >= need:
                return start + (i + 1 - need) * frame
    return int((word_end + TAIL_KEEP_S) * TTS_RATE)


def trim_tail(whisper, audio, text, language):
    """Cuts whatever XTTS said after the last word of `text` (see TAIL_*).
    Nothing is cut if Whisper can't find that word."""
    from scipy.signal import resample_poly
    last = next((_norm_word(w) for w in reversed(text.split()) if _norm_word(w)), None)
    if not last or len(audio) < TTS_RATE // 2:
        return audio
    segs, _ = whisper.transcribe(resample_poly(audio, 2, 3).astype(np.float32), language=language,
                                 word_timestamps=True, condition_on_previous_text=False, beam_size=1)
    words = [w for s in segs for w in (s.words or [])]
    idx = next((i for i in range(len(words) - 1, -1, -1) if _norm_word(words[i].word) == last), None)
    # (the word found must be near the end: in "Rocky est juste Rocky", if Whisper
    # only hears the 1st "Rocky", the end of the sentence must not be lost)
    if idx is None or idx + 1 < 0.6 * len([w for w in text.split() if _norm_word(w)]):
        return audio
    hit = words[idx]
    end = tail_cut(audio, hit.end)
    voiced = np.nonzero(np.abs(audio[end:]) > 0.02)[0]
    if len(voiced) == 0 or (voiced[-1] - voiced[0]) / TTS_RATE < TAIL_EXTRA_S:
        return audio
    extra = " ".join(w.word.strip() for w in words if w.start > hit.end)
    print(f"[voice] invented syllables after \"{last}\" cut ({len(audio[end:]) / TTS_RATE:.1f}s: {extra or '?'})")
    out = audio[:end].copy()
    k = min(len(out), int(TTS_RATE * 0.04))
    if k:
        out[-k:] *= np.linspace(1.0, 0.0, k, dtype=np.float32)
    return out


CHECK = {"seconds": 0.0}   # what the last check of a piece took (see trim_tail)
SYNTH_SHARE = 0.4          # synthesis time over duration, at worst (2.5x real time)


def speak_reply(model, voice, sentences, player, args, settings, stats, label="voix", transform=None, whole=None,
                check=None, check_final_only=False):
    """For each sentence delivered by the LLM, streams the XTTS synthesis
    chunk by chunk to the player. transform: optional rewrite of each
    sentence before display/synthesis (e.g. Rocky's syntax).
    whole ("real Rocky" voice): an effect applied to a whole piece (pitch
    shift); the piece is then synthesized in one block and played: a bit
    longer before the 1st sound, but no seams between chunks.
    check_final_only: check only the chunk delivered once the LLM is done
    (FinalPiece), where most invented endings were heard, without mid-word
    gaps (see HOLD_FROM)."""
    gpt, spk = voice
    limiter = SilenceLimiter(TTS_RATE, args.max_pause)
    all_check = check
    for sentence in sentences:
        check = all_check if not check_final_only or isinstance(sentence, FinalPiece) else None
        if transform is not None:
            sentence = transform(sentence)
            if not sentence:
                continue
        stats["sentences"].append(sentence)
        stats.setdefault("t_first_sentence", time.time())
        print(f"[{label}] {sentence}")
        if whole is not None:
            # Piece by piece, as the LLM delivers it, cut if it goes off the
            # rails ("real Rocky" voice in French: 0 failures out of 24 at
            # temperature 0.5, vs 7 out of 36 at 0.75). Not split into
            # sentences anymore: that added a gap between each one.
            for piece in split_for_tts(sentence, args.tts_max_piece):
                audio = render_capped(model, voice, piece, args.language, settings, args.max_pause, stats)
                if check is not None:
                    audio = check(audio, piece)   # (syllables invented after the text, see trim_tail)
                audio = whole(audio)
                stats.setdefault("t_first_audio", time.time())
                player.push(audio)
            continue
        for piece in split_for_tts(sentence, args.tts_max_piece):
            budget = int(max_piece_seconds(piece, args.speed) * TTS_RATE)
            # First piece of the reply in small chunks: earlier 1st sound
            # (measured: 0.18s at 8 vs 0.38s at 20), then the normal, cheaper
            # setting (the synthesis stays ahead).
            first = "t_first_audio" not in stats
            chunk_size = getattr(args, "first_stream_chunk", args.stream_chunk) if first else args.stream_chunk
            # With check: the start plays live, the end (after HOLD_FROM of the
            # expected duration) waits until the piece is done and checked (see trim_tail)
            hold_at = int(HOLD_FROM * EXPECT_S_PER_CHAR * len(piece) / max(args.speed, 0.1) * TTS_RATE) \
                if check is not None else None
            # Short piece and slow check (Whisper turbo on a Mac: 0.7 s): its start
            # would be over before its end is checked, a silence mid-sentence (up
            # to 1 s measured). Its start then waits for the end of the synthesis.
            late = hold_at is not None and hold_at / TTS_RATE < CHECK["seconds"] + SYNTH_SHARE * hold_at / HOLD_FROM / TTS_RATE
            sent, held, n_sent = [], [], 0
            for chunk in model.inference_stream(piece, args.language, gpt, spk,
                                                stream_chunk_size=chunk_size, **settings):
                raw = chunk.detach().float().cpu().numpy()
                truncated = len(raw) >= budget
                if truncated:
                    raw = raw[:budget]
                    n = min(len(raw), int(TTS_RATE * 0.05))
                    if n:
                        raw[-n:] *= np.linspace(1.0, 0.0, n, dtype=np.float32)
                budget -= len(raw)
                audio = limiter.process(raw)
                if len(audio):
                    if "t_first_audio" not in stats:
                        stats["t_first_audio"] = time.time()
                        audio = fade_in(audio)
                    if hold_at is None:
                        player.push(audio)
                    elif not held and n_sent < hold_at:
                        head, tail = audio[:hold_at - n_sent], audio[hold_at - n_sent:]
                        if not late:
                            player.push(head)
                        sent.append(head)
                        n_sent += len(head)
                        if len(tail):
                            held.append(tail)
                    else:
                        held.append(audio)
                if truncated:
                    stats["truncated"] = stats.get("truncated", 0) + 1
                    break
            if late and sent:
                if first:
                    stats["t_first_audio"] = time.time()
                for head in sent:
                    player.push(head)
            if held:
                t0 = time.time()
                checked = check(np.concatenate(sent + held), piece)
                CHECK["seconds"] = time.time() - t0
                if len(checked) > n_sent:
                    player.push(checked[n_sent:])
    player.push(limiter.flush())


def run_reply(xtts, voice, player, args, settings, sentences, label, transform=None, whole=None, check=None,
              check_final_only=False):
    """Runs speak_reply in a thread (so Ctrl+C stays responsive in the main
    thread) and returns (stats, error or None)."""
    stats = {"sentences": []}
    error = []

    def worker():
        try:
            speak_reply(xtts, voice, sentences, player, args, settings, stats, label, transform, whole, check,
                        check_final_only)
        except Exception as e:  # noqa: BLE001 -- passed up to the main thread
            error.append(e)

    th = threading.Thread(target=worker, daemon=True)
    th.start()
    while th.is_alive():
        th.join(0.1)
    # PyTorch keeps the GPU memory reserved during synthesis (+0.7 GB
    # measured). With a big vision model in Ollama we got close to 12 GB and
    # Windows spilled into (slow) shared memory: the next LLM request
    # sometimes took 2-3s longer. Release it right away.
    accel.empty_cache()
    return stats, (error[0] if error else None)


def timing_line(stats, t_end, t_stt, filler=False):
    first_sentence = stats["t_first_sentence"] - t_end
    first_audio = stats.get("t_first_audio", time.time()) - t_end
    n = stats.get("truncated")
    return (f"[timing] since the end of your sentence: stt={t_stt - t_end:.2f}s "
            f"1st LLM sentence={first_sentence:.2f}s 1st reply sound ready={first_audio:.2f}s"
            f"{' (filler played while waiting)' if filler else ''}"
            f"{f' -- {n} XTTS overrun(s) cut' if n else ''}")


def add_voice_args(ap, speed=1.1):
    """Voice and listening settings shared by the scripts."""
    ap.add_argument("--silence", type=float, default=0.7,
                     help="silence (s) after your last syllable before the sentence counts as finished")
    ap.add_argument("--max-seconds", type=float, default=20.0, help="max duration of one spoken turn")
    ap.add_argument("--speed", type=float, default=speed,
                     help="speech rate of the voice (1.0 = normal). Fluency comes mostly from --max-pause.")
    ap.add_argument("--max-pause", type=float, default=0.35,
                     help="max duration (s) of a gap in the synthesized voice")
    # 0.5 (was 0.65, far too many invented syllables): at 0.5, 0 failures out
    # of 24 for the "real Rocky" voice, against 7 out of 36 at 0.75
    ap.add_argument("--tts-temperature", type=float, default=0.5,
                     help="0.75 = XTTS default; lower = steadier voice, fewer artifacts")
    ap.add_argument("--stream-chunk", type=int, default=20,
                     help="XTTS tokens per streamed chunk (smaller = earlier 1st sound, more compute)")
    ap.add_argument("--first-stream-chunk", type=int, default=8,
                     help="same for the 1st piece of each reply (earlier 1st sound)")
    ap.add_argument("--early-silence", type=float, default=0.3,
                     help="silence (s) after which your sentence is transcribed early; if it is finished "
                          "(final period), Rocky does not wait the whole --silence (0 = never)")
    ap.add_argument("--tts-max-piece", type=int, default=100,
                     help="max length (characters) of a piece sent to XTTS; longer sentences "
                          "are split at commas (0 = never)")
    ap.add_argument("--max-sentences", type=int, default=2)
    ap.add_argument("--max-chars", type=int, default=240)
    ap.add_argument("--xtts-fp32", action="store_true",
                    help="whole XTTS in fp32 (588 MB more VRAM; default: its GPT in fp16, see load_xtts)")
    ap.add_argument("--tts-device", default="auto", choices=["auto", "cuda", "mlx", "mps", "cpu"],
                    help="where XTTS runs: auto = NVIDIA GPU, else Mac GPU (mlx; mps: the same through PyTorch, "
                         "slower), else CPU")
    ap.add_argument("--whisper-model", default=accel.default_whisper(),
                    help="default: small; on a Mac with 24 GB or more, turbo")
    ap.add_argument("--whisper-compute", default="float16",
                    help="NVIDIA only: float16 or int8_float16 (frees ~0.4 GB of VRAM, useful with a 12b LLM)")
    ap.add_argument("--mic", default=None,
                    help="mic: number or part of the name (e.g. \"DJI\"); default = Windows default mic")
    ap.add_argument("--speaker", default=None,
                    help="output: number or part of the name (e.g. \"JBL\"); default = Windows default output")
    ap.add_argument("--list-devices", action="store_true", help="list the audio devices and exit")
    ap.add_argument("--out-latency", default=None, choices=["low", "high"],
                    help="MME audio output buffer: low saves ~0.1s, check by ear (crackling?); "
                         "default: the Windows one")
    ap.add_argument("--out-api", default="wasapi", choices=["wasapi", "mme"],
                    help="Windows API for the audio output: wasapi (default, 25 ms buffer) or mme (182 ms, the old "
                         "setting)")
    ap.add_argument("--mic-always-on", action="store_true",
                    help="mic open for the whole session (the start of your sentence is no longer lost when it "
                         "reopens); check by ear: Windows may lower other sounds while a mic is open")
    ap.add_argument("--echo-guard", type=float, default=None,
                    help="seconds to wait after its reply before listening (default ~0.5): shorter = you can "
                         "answer faster, but it may hear the end of its own voice")
