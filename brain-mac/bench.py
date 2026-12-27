# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
bench.py -- Measures the brain on this computer, without microphone,
speaker or robot: hearing, voice and LLM, first alone, then the voice with
everything loaded, plus the memory left.

    .venv/bin/python bench.py                 the default settings
    .venv/bin/python bench.py --all-voices    also XTTS through PyTorch, on the GPU and on the CPU
    .venv/bin/python bench.py --model ggml-org/gemma-4-12B-it-GGUF:Q4_0

What to look at: the voice must run faster than speech (speed above ~1.3x,
otherwise there are gaps), and the first sound come quickly. Results are also
written to logs/bench.json.
"""
import argparse
import gc
import json
import os
import platform
import statistics
import sys
import threading
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "brain"))

import voice_core as vc  # noqa: E402
from accel import MAC_LLM, MAC_SIZES, default_whisper, empty_cache, has_mlx, load_whisper, memory_pressure, ram_mb  # noqa: E402
from rocky_voice import ROCKY_VOICE  # noqa: E402

SENTENCES = ("Bonjour ami ! Moi très content de te voir, question ?",
             "Cette machine, beaucoup de boutons, moi pas comprendre.",
             "On trouve ensemble. Bien bien bien.")


class VoiceArgs:
    tts_temperature, speed = 0.5, 1.0


def memory():
    free, total = ram_mb() or (0, 0)
    level = memory_pressure()
    return f"{free / 1024:.1f} GB free of {total / 1024:.0f}" + (
        f", pressure {({1: 'normal', 2: 'TIGHT', 4: 'CRITICAL'}).get(level, level)}" if level else "")


def bench_voice(xtts, voice, tries=2):
    """(median time to the first sound in s, speed as a multiple of real time, last audio)"""
    settings = vc.tts_settings(xtts, VoiceArgs)
    first, spent, seconds, audio = [], 0.0, 0.0, None
    # warm-up: the GPU compiles its programs on the first pass
    list(xtts.inference_stream("On chauffe la voix.", "fr", *voice, stream_chunk_size=8, **settings))
    for text in SENTENCES * tries:
        t, chunks = time.time(), []
        for chunk in xtts.inference_stream(text, "fr", *voice, stream_chunk_size=8, **settings):
            if not chunks:
                first.append(time.time() - t)
            chunks.append(chunk.detach().float().cpu().numpy())
        audio = np.concatenate(chunks)
        spent += time.time() - t
        seconds += len(audio) / vc.TTS_RATE
    if not np.isfinite(audio).all() or np.abs(audio).max() < 0.01:
        raise RuntimeError("the voice is silent or invalid")
    return statistics.median(first), seconds / spent, audio


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=MAC_LLM, type=lambda name: MAC_SIZES.get(name, name),
                    help="LLM: light (default), standard, large, or any model (see accel.py)")
    ap.add_argument("--whisper-model", default=default_whisper(), help="Whisper (default: Rocky's)")
    ap.add_argument("--all-voices", action="store_true", help="also XTTS through PyTorch, on the GPU and on the CPU")
    ap.add_argument("--no-llm", action="store_true")
    args = ap.parse_args()
    results = {"machine": platform.machine(), "system": platform.platform(), "torch": vc.torch.__version__}
    print(f"{platform.platform()}, memory: {memory()}")

    print("\n--- Voice (XTTS-v2)")
    gpu = vc.accel.torch_device()
    setups = [("mlx", True)] if has_mlx() else [(gpu, gpu != "cpu")]
    if args.all_voices:   # the default one last: it stays loaded
        setups = [s for s in (("cpu", False), (gpu, gpu != "cpu")) if s not in setups] + setups
    xtts = voice = audio = None
    for device, half in setups:
        xtts = voice = None
        gc.collect()
        empty_cache()
        label = f"{device} {'fp16' if half else 'fp32'}"
        try:
            xtts = vc.load_xtts(half=half, device=device)
            voice = vc.load_voice(xtts, ROCKY_VOICE)[:2]
            first, speed, audio = bench_voice(xtts, voice)
        except Exception as e:  # noqa: BLE001 -- one setup failing must not hide the others
            print(f"  {label}: FAILED ({type(e).__name__}: {e})")
            results[f"voice {label}"] = f"failed: {e}"
            continue
        decoder = "mlx" if hasattr(xtts, "mlx") else next(xtts.hifigan_decoder.parameters()).device.type
        print(f"  {label} (decoder: {decoder}): first sound {first:.2f} s, {speed:.1f}x real time")
        results[f"voice {label}"] = {"first_s": round(first, 3), "speed_x": round(speed, 2), "decoder": decoder}

    print(f"\n--- Hearing (Whisper {args.whisper_model})")
    whisper = load_whisper(args.whisper_model, "int8_float16")
    if audio is not None:
        from scipy.signal import resample_poly
        heard = resample_poly(audio, 2, 3).astype(np.float32)
        vc.transcribe(whisper, heard, "fr")   # loading
        times = []
        for _ in range(5):
            t = time.time()
            text = vc.transcribe(whisper, heard, "fr", hotwords="Rocky")
            times.append(time.time() - t)
        print(f"  {len(heard) / vc.MIC_RATE:.1f} s of speech in {statistics.median(times):.2f} s: {text!r} "
              f"(said: {SENTENCES[-1]!r})")
        results["whisper_s"] = round(statistics.median(times), 3)

    if not args.no_llm:
        import llm
        print(f"\n--- LLM ({args.model})")
        llm.configure("llamacpp")
        server = llm.LlamaServer(args.model)
        try:
            with open(os.path.join(vc.SCRIPT_DIR, "system_prompt.txt"), encoding="utf-8") as f:
                messages = [{"role": "system", "content": f.read()}]
            extra = {"think": False} if llm.thinks(args.model) else None
            llm.warmup(args.model, messages[0]["content"], extra=extra)
            firsts, rates = [], []
            for question in ("Rocky, what do you see?", "What is a star?", "Are you tired?"):
                t, n, t1 = time.time(), 0, None
                for _ in llm.stream_chat(args.model, messages + [{"role": "user", "content": question}],
                                         {"num_predict": 80}, extra):
                    t1 = t1 or time.time()
                    n += 1
                if t1 is None:
                    raise RuntimeError("empty reply")
                firsts.append(t1 - t)
                if n > 5:
                    rates.append((n - 1) / (time.time() - t1))
            rate = statistics.median(rates) if rates else 0
            print(f"  first word {statistics.median(firsts):.2f} s, ~{rate:.0f} tokens/s")
            results["llm"] = {"model": args.model, "first_s": round(statistics.median(firsts), 3), "tok_s": round(rate, 1)}
            if xtts is not None:
                first, speed, _ = bench_voice(xtts, voice, 1)
                print(f"\n--- Everything loaded\n  voice: first sound {first:.2f} s, {speed:.1f}x real time")
                results["voice_loaded"] = {"first_s": round(first, 3), "speed_x": round(speed, 2)}
                # As in a conversation: the LLM writes the next sentences while the voice speaks
                writing = threading.Event()
                writing.set()

                def write():
                    while writing.is_set():
                        for _ in llm.stream_chat(args.model, messages + [{"role": "user", "content": "Tell me a long "
                                                 "story."}], {"num_predict": 200}, extra):
                            if not writing.is_set():
                                break
                th = threading.Thread(target=write)
                th.start()
                time.sleep(1.0)
                try:
                    first, speed, _ = bench_voice(xtts, voice, 1)
                finally:
                    writing.clear()
                    th.join()
                print(f"  voice while the LLM writes: first sound {first:.2f} s, {speed:.1f}x real time")
                results["voice_llm_busy"] = {"first_s": round(first, 3), "speed_x": round(speed, 2)}
            print(f"  memory: {memory()}")
            results["memory_loaded"] = memory()
        finally:
            server.stop()

    path = os.path.join(vc.SCRIPT_DIR, "logs", "bench.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"\nWritten to {path}")


if __name__ == "__main__":
    main()
