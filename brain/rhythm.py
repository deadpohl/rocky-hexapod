# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
rhythm.py -- You tap a rhythm (hands, table), Rocky repeats it by tapping
his foot.

Sharp, short taps: the level jumps (RISE_DB within one 10 ms frame) then
drops fast (DECAY_DB within DECAY_S), and it is quiet between two taps.
Speech also has attacks (syllables), but it stays sustained: one frame out
of two or more is loud, vs only a few for claps (LOUD_FRAC). A rhythm:
MIN_TAPS to MAX_TAPS taps, gaps of MIN_GAP_S to MAX_GAP_S, then END_S of
silence (you are done).

A single clap startles Rocky (startle.py); several in a row are a rhythm:
rocky_voice waits CONFIRM_S before startling.

Pure logic (audio passed in); the listening thread is in rocky_voice.py.
"""
import numpy as np

FRAME = 160            # 10 ms at 16 kHz
RISE_DB = 15.0         # jump above the previous frames...
MIN_DBFS = -35.0       # ... and loud enough in absolute terms
DECAY_DB = 10.0        # then a drop of at least this...
DECAY_S = 0.12         # ... within this time (a clap, not a vowel)
REFRACT_S = 0.1        # two taps closer than this: the same one
MIN_TAPS = 3
MAX_TAPS = 12
MIN_GAP_S = 0.12
MAX_GAP_S = 1.0
END_S = 1.0            # silence after the last tap: you are done
LOUD_FRAC = 0.25       # max share of loud frames in the rhythm (speech: much more)
CONFIRM_S = 0.6        # a sharp tap followed by another within this time: not a startle


def levels_db(audio):
    n = len(audio) // FRAME
    if n == 0:
        return np.zeros(0)
    frames = np.asarray(audio[:n * FRAME], dtype=np.float32).reshape(n, FRAME)
    return 20 * np.log10(np.sqrt(np.mean(frames * frames, axis=1)) + 1e-9)


def onsets(audio, rate=16000):
    """Times (s from the start of `audio`) of the sharp, short taps."""
    db = levels_db(audio)
    decay_n = max(1, round(DECAY_S * rate / FRAME))
    out = []
    for i in range(3, len(db) - decay_n):
        before = db[i - 3:i].min()
        if db[i] < MIN_DBFS or db[i] - before < RISE_DB:
            continue
        peak = db[i:i + 2].max()
        if peak - db[i + decay_n] < DECAY_DB:
            continue   # no drop: a vowel, a sustained noise
        t = i * FRAME / rate
        if out and t - out[-1] < REFRACT_S:
            continue
        out.append(t)
    return out


def pattern(audio, rate=16000):
    """The rhythm just tapped in `audio` (the last seconds of the mic): list
    of gaps between taps (s), or None. Only once it has been over for END_S
    (no more than END_S + 0.5: it is replayed only once)."""
    times = onsets(audio, rate)
    total = len(audio) / rate
    if len(times) < MIN_TAPS or not END_S <= total - times[-1] <= END_S + 0.5:
        return None
    # The rhythm: the last taps, as long as the gap stays within bounds
    taps = [times[-1]]
    for t in reversed(times[:-1]):
        if taps[0] - t > MAX_GAP_S:
            break
        taps.insert(0, t)
    gaps = [b - a for a, b in zip(taps, taps[1:])]
    if not MIN_TAPS <= len(taps) <= MAX_TAPS or min(gaps) < MIN_GAP_S:
        return None
    db = levels_db(audio)
    a, b = int(taps[0] * rate / FRAME), int(taps[-1] * rate / FRAME) + 1
    if np.mean(db[a:b] > db.max() - 20.0) > LOUD_FRAC:
        return None   # too sustained: someone is talking
    return [round(g, 3) for g in gaps]


def more_taps(audio, rate=16000, within=CONFIRM_S + 0.6):
    """More than one sharp tap in the last `within` seconds: the tap that
    startled him (detected ~0.3s later, see startle.FALL_S) then another
    during CONFIRM_S. It was a rhythm, not a sudden noise."""
    times = onsets(audio, rate)
    total = len(audio) / rate
    return sum(1 for t in times if t >= total - within) >= 2
