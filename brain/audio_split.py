# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
audio_split.py -- Splits a sentence rendered in one go into words, at the
silences. XTTS invents syllables on a single word ("Three." lasted 2s, "Un."
1.4s: the photo countdown was not understandable); "Un. Deux. Trois..." in
one go comes out clean, and is cut afterwards.
Pure module (numpy only).
"""
import numpy as np

FRAME_S = 0.02
QUIET = 0.04          # below this level (relative to the loudest of the sentence): silence
MIN_GAP_S = 0.08      # a gap between two words lasts at least this
MIN_WORD_S = 0.15
MAX_WORD_S = 1.3
PAD_S = 0.03          # margin kept around each word


def split_on_pauses(audio, n, rate):
    """The n words of `audio` (in order), cut at the n - 1 longest silences;
    None if it does not look like n words (the word-by-word rendering is kept
    then)."""
    audio = np.asarray(audio, np.float32)
    hop = int(FRAME_S * rate)
    frames = len(audio) // hop
    if n < 1 or frames < n:
        return None
    level = np.sqrt(np.mean(audio[:frames * hop].reshape(frames, hop) ** 2, axis=1))
    loud = level > QUIET * max(1e-6, float(level.max()))
    idx = np.flatnonzero(loud)
    if not len(idx):
        return None
    first, last = idx[0], idx[-1]
    gaps, start = [], None   # gaps between the first and last sound: (length, start, end)
    for i in range(first, last + 1):
        if not loud[i] and start is None:
            start = i
        elif loud[i] and start is not None:
            gaps.append((i - start, start, i))
            start = None
    gaps = [g for g in gaps if g[0] * FRAME_S >= MIN_GAP_S]
    if len(gaps) < n - 1:
        return None
    cuts = sorted(sorted(gaps, reverse=True)[:n - 1], key=lambda g: g[1])
    bounds = [first] + [x for _, a, b in cuts for x in (a, b)] + [last + 1]
    pad = int(PAD_S * rate)
    words = []
    for k in range(n):
        a, b = bounds[2 * k] * hop, bounds[2 * k + 1] * hop
        if not MIN_WORD_S <= (b - a) / rate <= MAX_WORD_S:
            return None
        words.append(audio[max(0, a - pad):min(len(audio), b + pad)].copy())
    return words
