# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# macOS port by fbizot, https://github.com/fbizot/macrocky
"""
whisper_mlx.py -- Speech recognition on the GPU of a Mac, through MLX.
"""
import concurrent.futures
import types

import accel

# Whisper size -> weights converted for MLX
MLX_WHISPER = {"tiny": "mlx-community/whisper-tiny-mlx", "base": "mlx-community/whisper-base-mlx",
               "small": "mlx-community/whisper-small-mlx", "medium": "mlx-community/whisper-medium-mlx-8bit",
               "large-v3": "mlx-community/whisper-large-v3-mlx",
               "large-v3-turbo": "mlx-community/whisper-large-v3-turbo", "turbo": "mlx-community/whisper-turbo"}


class MlxWhisper:
    """Whisper on the Mac's GPU (MLX), with the part of faster-whisper's
    interface the brain uses: transcribe() -> (segments, info).

    All calls go through one thread: MLX ties its GPU queue to the thread
    that created it, while the brain transcribes from several (early
    transcription, keepwarm, end-of-voice check)."""

    def __init__(self, name="small"):
        self.repo = MLX_WHISPER.get(name, name)
        self._pool = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix="mlx-whisper")

    def transcribe(self, audio, language=None, condition_on_previous_text=False, word_timestamps=False,
                   hotwords=None, beam_size=1, **_):
        # beam_size: MLX's Whisper only decodes with beam_size=1, the brain's setting.
        # hotwords: faster-whisper puts them where an initial prompt goes.
        return self._pool.submit(self._run, audio, language, condition_on_previous_text, word_timestamps,
                                 hotwords).result()

    def _run(self, audio, language, condition, words, hotwords):
        import mlx.core as mx
        import mlx_whisper
        mx.set_cache_limit(accel.MLX_CACHE_MB * 2 ** 20)
        r = mlx_whisper.transcribe(audio, path_or_hf_repo=self.repo, language=language, verbose=None,
                                   condition_on_previous_text=condition, word_timestamps=words,
                                   initial_prompt=hotwords)
        segments = [types.SimpleNamespace(
            text=s["text"], start=s["start"], end=s["end"],
            words=[types.SimpleNamespace(word=w["word"], start=w["start"], end=w["end"]) for w in s.get("words", [])])
            for s in r["segments"]]
        return segments, types.SimpleNamespace(language=r.get("language"))
