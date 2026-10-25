# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
startle.py -- A sudden noise startles Rocky (makes him feel more alive).

A slamming door, a falling object, clapping hands: the mic level jumps at
once (RISE_DB within at most RISE_FRAMES frames of 32 ms, well above the
background noise) then drops fast (FALL_DB within FALL_S). A voice rises less
abruptly and above all stays sustained: it does not startle him. The
thresholds were not calibrated on a mic recording: they are reasonable
defaults, adjustable (rocky_voice --startle-db), to tune on the real robot.

Pure logic (audio passed in); the listening thread is in rocky_voice.py.
"""
import numpy as np

FRAME = 512            # 32 ms at 16 kHz, like the VAD
RISE_DB = 20.0         # jump above the background noise...
RISE_FRAMES = 2        # ... within 64 ms at most
FALL_DB = 10.0         # then a drop of at least this...
FALL_S = 0.3           # ... within this time
MIN_DBFS = -25.0       # and loud enough in absolute terms (otherwise a distant noise)
BASE_S = 2.0           # background noise: median of these seconds before the jump


def levels_db(audio):
    """Level (dBFS) of each frame of FRAME samples."""
    n = len(audio) // FRAME
    if n == 0:
        return np.zeros(0)
    frames = np.asarray(audio[:n * FRAME], dtype=np.float32).reshape(n, FRAME)
    return 20 * np.log10(np.sqrt(np.mean(frames * frames, axis=1)) + 1e-9)


LOOK_FRAMES = 4        # the peak is searched in these frames, just before the drop window


def is_startle(audio, rate=16000, min_dbfs=MIN_DBFS):
    """Did an impact noise just happen? Judged afterwards: the peak is
    searched just before the last FALL_S seconds, which must show the drop
    (the thread checks every ~0.1s, LOOK_FRAMES covers that).
    audio: the last ~BASE_S + 0.5 seconds of the mic (float, -1..1)."""
    db = levels_db(audio)
    fall_n = max(1, round(FALL_S * rate / FRAME))
    base_n = round(BASE_S * rate / FRAME)
    if len(db) < fall_n + LOOK_FRAMES + RISE_FRAMES + 8:
        return False
    start = len(db) - fall_n - LOOK_FRAMES
    i = start + int(db[start:len(db) - fall_n].argmax())
    peak = float(db[i])
    if peak < min_dbfs:
        return False
    base = float(np.median(db[max(0, i - RISE_FRAMES - base_n):i - RISE_FRAMES]))
    sharp = peak - float(db[i - RISE_FRAMES]) >= 0.75 * RISE_DB   # jump within 64 ms, not a ramp
    falls = peak - float(db[-3:].max()) >= FALL_DB                # and drops: not a sustained voice
    return peak - base >= RISE_DB and sharp and falls
