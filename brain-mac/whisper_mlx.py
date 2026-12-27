# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# macOS port by fbizot, https://github.com/fbizot/macrocky
"""
whisper_mlx.py -- Speech recognition on the GPU of a Mac, through MLX.
"""
import concurrent.futures
import os
import re
import sys
import types

import accel

# Whisper size -> weights converted for MLX
MLX_WHISPER = {"tiny": "mlx-community/whisper-tiny-mlx", "base": "mlx-community/whisper-base-mlx",
               "small": "mlx-community/whisper-small-mlx", "medium": "mlx-community/whisper-medium-mlx-8bit",
               "large-v3": "mlx-community/whisper-large-v3-mlx",
               "turbo": "mlx-community/whisper-large-v3-turbo-8bit",   # 0.9 GB, large-v3 with a light decoder
               "large-v3-turbo": "mlx-community/whisper-large-v3-turbo"}

# Above this, the text repeats itself ("Camille, Camille, Camille..."): noise that
# Whisper fills with the names given as hints. Its own limit, but it keeps the
# text of the last try.
LOOP_RATIO = 2.4
# Below this average log-probability, Whisper is guessing. Measured with turbo on
# synthetic French (217 right sentences, the least sure at -0.80): none is lost,
# 23 wrong ones out of 76 are, and every text invented on noise.
SURE_ENOUGH = -0.9
# One to three words score lower even heard right: "Continue" -0.96 to -1.31,
# "Merci" -1.14 in a real conversation.
SURE_ENOUGH_SHORT, SHORT_WORDS = -1.2, 3
# An order to stop is always heard, however doubtful ("Rocky, stop" at -0.96):
# stopping for nothing costs less than walking on. (moves.move_from_words, "stop")
_STOP_RE = re.compile(r"\b(stop\w*|arr[êe]te\w*|ne bouge plus|reste là|stay)\b", re.IGNORECASE)


def _heard(segment):
    """False for a segment Whisper made up."""
    score = segment.get("avg_logprob", 0.0)
    # ("not <": the score is sometimes NaN on a sentence heard right)
    text = segment["text"].strip()
    limit = SURE_ENOUGH_SHORT if len(text.split()) <= SHORT_WORDS else SURE_ENOUGH
    kept = (not score < limit or _STOP_RE.search(text) is not None) and segment.get("compression_ratio", 0) <= LOOP_RATIO
    if not kept and any(c.isalnum() for c in text):   # ("...": silence)
        print(f"[whisper] not sure, ignored ({score:.2f}): {text[:60]}")
    return kept


def _folder(repo):
    """Folder of the weights, downloaded the first time. Some repositories
    name them model.safetensors, which mlx-whisper does not look for."""
    if os.path.isdir(repo):
        return repo
    from huggingface_hub import snapshot_download
    try:
        folder = snapshot_download(repo, local_files_only=True)   # (no network needed once there)
    except Exception:  # noqa: BLE001 -- not downloaded yet
        folder = snapshot_download(repo)
    named, wanted = (os.path.join(folder, n) for n in ("model.safetensors", "weights.safetensors"))
    if os.path.exists(named) and not os.path.exists(wanted) and not os.path.exists(os.path.join(folder, "weights.npz")):
        os.symlink("model.safetensors", wanted)
    return folder


def _fix_timestamps():
    """mlx-whisper 0.4.3 decides "a time mark comes now" before it removes the
    marks that are forbidden (OpenAI's Whisper: after). Between two sentences,
    nothing at all was left to choose: a stray "!", a NaN score, and sometimes a
    loop that made a sentence heard right look made up."""
    import mlx.core as mx
    from mlx_whisper.decoding import ApplyTimestampRules
    if hasattr(ApplyTimestampRules.apply, "fixed"):
        return
    original = ApplyTimestampRules.apply

    def apply(self, logits, tokens):
        # What the rules forbid, seen on scores where no time mark is likely
        neutral = mx.zeros(logits.shape)
        neutral[:, 0] = 1e4
        forbidden = mx.isinf(original(self, neutral, tokens))
        return original(self, mx.where(forbidden, -mx.inf, logits), tokens)
    apply.fixed = True
    ApplyTimestampRules.apply = apply


_POOL = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix="mlx-whisper")


class MlxWhisper:
    """Whisper on the Mac's GPU (MLX), with the part of faster-whisper's
    interface the brain uses: transcribe() -> (segments, info).

    All calls go through one thread: MLX ties its GPU queue to the thread
    that created it, while the brain transcribes from several (early
    transcription, keepwarm, end-of-voice check). mlx-whisper keeps one model
    in memory: each object keeps its own and puts it back before using it."""

    def __init__(self, name="small"):
        self.repo = MLX_WHISPER.get(name, name)
        self.folder = self.model = None

    def transcribe(self, audio, language=None, condition_on_previous_text=False, word_timestamps=False,
                   hotwords=None, beam_size=1, **_):
        # beam_size: MLX's Whisper only decodes with beam_size=1, the brain's setting.
        # hotwords: faster-whisper puts them where an initial prompt goes.
        return _POOL.submit(self._run, audio, language, condition_on_previous_text, word_timestamps,
                                 hotwords).result()

    def _run(self, audio, language, condition, words, hotwords):
        import mlx.core as mx
        import mlx_whisper
        _fix_timestamps()
        self.folder = self.folder or _folder(self.repo)
        mx.set_cache_limit(accel.MLX_CACHE_MB * 2 ** 20)
        held = getattr(sys.modules.get("mlx_whisper.transcribe"), "ModelHolder", None)
        if held and self.model is not None:
            held.model, held.model_path = self.model, self.folder
        r = mlx_whisper.transcribe(audio, path_or_hf_repo=self.folder, language=language, verbose=None,
                                   condition_on_previous_text=condition, word_timestamps=words,
                                   initial_prompt=hotwords,
                                   # By default, a doubtful sentence is read again up to 5 times, more
                                   # and more at random: 5 to 8 s with turbo, and no better text
                                   temperature=0.0)
        self.model = held and held.model
        segments = [types.SimpleNamespace(
            text=s["text"], start=s["start"], end=s["end"],
            words=[types.SimpleNamespace(word=w["word"], start=w["start"], end=w["end"]) for w in s.get("words", [])])
            for s in r["segments"] if _heard(s)]
        return segments, types.SimpleNamespace(language=r.get("language"))
