# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
The Mac side of the brain (accel.py, llm.py, brain-mac/): choices and
plumbing, checked on any system, without a GPU, a model or a Mac.
"""
import os
import subprocess
import sys
import threading
import time
import types

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "brain"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "brain-mac"))

import accel  # noqa: E402
import llm  # noqa: E402


def test_default_llm():
    for model in (accel.MAC_LLM, accel.MAC_LLM_BIG, accel.MAC_LLM_32GB):
        assert llm.is_hf(model) and llm.thinks(model) and model in accel.MAC_NEEDED_MB


def test_thinking_models():
    assert llm.thinks("gemma4-12b-nodraft") and llm.thinks("qwen3-vl:8b-instruct")
    assert not llm.thinks("gemma3:4b")
    assert not llm.is_hf("gemma4-12b-nodraft")


@pytest.mark.parametrize("mac", [True, False])
def test_server_command(monkeypatch, tmp_path, mac):
    """Mac: model downloaded by llama-server, mapped, small prompt cache."""
    monkeypatch.setattr(accel, "IS_MAC", mac)
    monkeypatch.setattr(llm, "find_server", lambda: "llama-server")
    monkeypatch.setattr(llm, "ollama_files", lambda m: ("model.gguf", "mmproj.gguf"))
    monkeypatch.setattr(llm.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(llm.LlamaServer, "_start", lambda self: None)
    monkeypatch.setattr(llm, "__file__", str(tmp_path / "llm.py"))
    monkeypatch.setattr(llm, "SERVER", None)
    cmd = llm.LlamaServer(accel.MAC_LLM if mac else "gemma4-12b-nodraft").cmd
    if mac:
        assert cmd[1:3] == ["-hf", accel.MAC_LLM]
        assert "--load-mode" not in cmd and cmd[cmd.index("--cache-ram") + 1] == "512"
    else:
        assert cmd[1:3] == ["-m", "model.gguf"] and cmd[-2:] == ["--mmproj", "mmproj.gguf"]
        assert cmd[cmd.index("--load-mode") + 1] == "none" and "--cache-ram" not in cmd


def test_mlx_whisper_single_thread(monkeypatch):
    """Whatever thread asks, MLX always runs on the same one; the result looks
    like faster-whisper's."""
    seen = []

    def transcribe(audio, **kw):
        seen.append((threading.get_ident(), kw))
        return {"language": "fr", "segments": [{"text": " Rocky.", "start": 0.0, "end": 0.5,
                                                 "words": [{"word": " Rocky.", "start": 0.0, "end": 0.5}],
                                                 "avg_logprob": float("nan")},
                                                {"text": " Camille," * 9, "start": 1.0, "end": 2.0,
                                                 "compression_ratio": 5.1},
                                                {"text": " And I'm going", "start": 2.0, "end": 3.0,
                                                 "avg_logprob": -1.4}]}
    core = types.ModuleType("mlx.core")
    core.set_cache_limit = lambda n: None
    mlx = types.ModuleType("mlx")
    mlx.core = core
    whisper = types.ModuleType("mlx_whisper")
    whisper.transcribe = transcribe
    for name, mod in (("mlx", mlx), ("mlx.core", core), ("mlx_whisper", whisper)):
        monkeypatch.setitem(sys.modules, name, mod)
    import whisper_mlx
    monkeypatch.setattr(whisper_mlx, "_folder", lambda repo: repo)   # no download
    monkeypatch.setattr(whisper_mlx, "_fix_timestamps", lambda: None)   # (its own test below)
    w = whisper_mlx.MlxWhisper("small")
    results = []
    threads = [threading.Thread(target=lambda: results.append(w.transcribe(
        np.zeros(16000, np.float32), language="fr", beam_size=1, hotwords="Rocky", word_timestamps=True)))
        for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len({ident for ident, _ in seen}) == 1
    assert seen[0][1]["initial_prompt"] == "Rocky" and seen[0][1]["path_or_hf_repo"].endswith("whisper-small-mlx")
    segments, info = results[0]
    assert len(segments) == 1   # the loop and the guess are dropped
    assert segments[0].text.strip() == "Rocky." and segments[0].words[0].end == 0.5 and info.language == "fr"


@pytest.mark.skipif(os.name == "nt", reason="Windows uses a job object")
def test_server_dies_with_rocky(tmp_path):
    """Rocky killed outright: the model server does not stay behind."""
    code = (f"import sys, subprocess, os, time; sys.path.insert(0, {os.path.dirname(accel.__file__)!r}); import accel\n"
            "p = subprocess.Popen(['sleep', '60'], start_new_session=True, stdout=subprocess.DEVNULL); accel.stop_with_parent(p)\n"
            "print(p.pid, flush=True); time.sleep(0.5); os.kill(os.getpid(), 9)")
    out = subprocess.run([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, timeout=20).stdout
    pid = int(out)
    end = time.time() + 5
    while time.time() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        if subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.startswith("Z"):
            return   # dead, not reaped yet
        time.sleep(0.2)
    os.kill(pid, 9)
    pytest.fail("the server is still running")


def test_memory_warning(monkeypatch):
    """On a Mac, macOS's own verdict decides, not the free memory."""
    pytest.importorskip("sounddevice")
    pytest.importorskip("TTS")
    import preflight
    monkeypatch.setattr(accel, "memory_pressure", lambda: 1)
    assert not preflight.ram_low(500, 3000)
    monkeypatch.setattr(accel, "memory_pressure", lambda: 2)
    assert preflight.ram_low(9000, 3000)
    monkeypatch.setattr(accel, "memory_pressure", lambda: None)
    assert preflight.ram_low(500, 3000) and not preflight.ram_low(9000, 3000)


def test_decoder_falls_back_to_cpu(monkeypatch, capsys):
    """Metal refuses XTTS's decoder: it runs on the CPU, the rest stays put."""
    pytest.importorskip("TTS")
    torch = pytest.importorskip("torch")
    import xtts_mps
    calls = []

    class Decoder:
        def forward(self, latents, g=None):
            calls.append((latents.dtype, latents.device.type))
            if len(calls) == 1:
                raise NotImplementedError("Output channels > 65536 not supported at the MPS device.")
            return latents.sum() + g.sum()

        def cpu(self):
            calls.append("cpu")
    model = types.SimpleNamespace(hifigan_decoder=Decoder(), device="cpu",
                                  args=types.SimpleNamespace(d_vector_dim=512),
                                  gpt=types.SimpleNamespace(text_embedding=torch.nn.Embedding(4, 1024)))
    xtts_mps.place_decoder(model)
    assert calls[-1] == "cpu" and "decoder on the CPU" in capsys.readouterr().out
    model.hifigan_decoder.forward(torch.ones(1, 2, 1024, dtype=torch.float16), g=torch.ones(1, 512, 1))
    assert calls[-1] == (torch.float32, "cpu")


def test_language_setting(monkeypatch, tmp_path):
    """ROCKY_LANGUAGE (simulator's selector): below the command line, above the launcher."""
    import brain_settings as bs
    conf = tmp_path / "settings.conf"
    monkeypatch.setattr(bs.load, "__defaults__", (str(conf),))
    assert bs.language_mode() == "mix" and bs.language_mode(fallback="fr") == "fr"
    conf.write_text("ROBOT_HOST=x\nROCKY_LANGUAGE=en\n", encoding="utf-8")
    assert bs.language_mode() == bs.language_mode(fallback="fr") == "en"
    assert bs.language_mode(mode="fr") == "fr" and bs.language_mode(language="fr") == "mix"
    conf.write_text("ROCKY_LANGUAGE=de\n", encoding="utf-8")
    assert bs.language_mode(fallback="fr") == "fr"


def test_voice_setting(monkeypatch, tmp_path):
    """ROCKY_VOICE: a studio voice by its name, or a clip; Rocky's own voice without it."""
    import brain_settings as bs
    conf = tmp_path / "settings.conf"
    monkeypatch.setattr(bs.load, "__defaults__", (str(conf),))
    assert bs.voice("builtin:Adde Michal") == "builtin:Adde Michal"
    for line, voice in (("Nova Hogarth", "builtin:Nova Hogarth"), ("builtin:Nova Hogarth", "builtin:Nova Hogarth"),
                        ("/a/b.wav", "/a/b.wav")):
        conf.write_text(f"ROCKY_VOICE={line}\n", encoding="utf-8")
        assert bs.voice("builtin:Adde Michal") == voice


def test_whisper_between_two_sentences():
    """After two time marks, text must stay possible even when marks look likely."""
    mx = pytest.importorskip("mlx.core")
    decoding = pytest.importorskip("mlx_whisper.decoding")
    import whisper_mlx
    whisper_mlx._fix_timestamps()
    whisper_mlx._fix_timestamps()   # (once is enough)
    # ids 0-9: words, 10: end, 11: no time marks, 12-20: time marks
    rules = decoding.ApplyTimestampRules(types.SimpleNamespace(no_timestamps=11, timestamp_begin=12, eot=10), 1, None)
    logits = mx.zeros((1, 21))
    logits[:, 12:] = 5.0
    logits[:, 3] = 1.0
    after_two_marks = np.array(rules.apply(logits, mx.array([[0, 12, 4, 15, 15]])))[0]
    assert after_two_marks.argmax() == 3 and np.isinf(after_two_marks[12:]).all()
    after_a_word = np.array(rules.apply(logits, mx.array([[0, 12, 4]])))[0]
    assert after_a_word.argmax() >= 12 and np.isinf(after_a_word[:12]).all()


def test_voice_on_mlx_same_as_pytorch():
    """brain-mac/xtts_mlx.py against the original networks, small and with
    random weights: same hidden states, same sound, streamed or not."""
    pytest.importorskip("TTS")
    mx = pytest.importorskip("mlx.core")
    torch = pytest.importorskip("torch")
    from TTS.tts.layers.xtts.gpt import GPT
    from TTS.vocoder.models.hifigan_generator import HifiganGenerator
    import xtts_mlx
    torch.manual_seed(0)
    gpt = GPT(layers=2, model_dim=64, heads=4, max_text_tokens=20, max_mel_tokens=30, number_text_tokens=50,
              num_audio_tokens=100, start_audio_token=98, stop_audio_token=99, use_perceiver_resampler=False).eval()
    gpt.init_gpt_for_inference()
    prefix = torch.randn(1, 7, 64)
    codes = [5, 17, 42, 3]
    with torch.inference_mode():
        x = torch.cat([prefix, gpt.mel_embedding(torch.tensor([[98, *codes]])) + gpt.mel_pos_embedding.emb.weight[:5]], 1)
        want = gpt.final_norm(gpt.gpt(inputs_embeds=x).last_hidden_state)[0, 7:].numpy()
    g = xtts_mlx.Gpt(gpt, mx.float32)
    cache = [None, None]
    start = (g.codes[98] + g.positions[0])[None, None]
    got = [g._forward(mx.concatenate([mx.array(prefix.numpy()), start], axis=1), cache, 0)]
    for i, c in enumerate(codes):
        got.append(g._forward((g.codes[c] + g.positions[i + 1])[None, None], cache, 8 + i))
    assert np.allclose(np.concatenate([np.array(h) for h in got]), want, atol=1e-4)
    out = list(g.stream(prefix.numpy(), top_k=10, top_p=0.9, temperature=1.0, repetition_penalty=2.0))
    assert 1 <= len(out) <= g.max_codes and out[0][1].shape == (1, 64)
    assert all(c != 99 for c, _ in out[:-1])

    gen = HifiganGenerator(16, 1, "1", [[1, 3, 5]] * 3, [3, 7, 11], [16, 16, 4, 4], 32, [8, 8, 2, 2],
                           inference_padding=0, cond_channels=8, conv_pre_weight_norm=False,
                           conv_post_weight_norm=False, conv_post_bias=False, cond_in_each_up_layer=True).eval()
    z, voice = torch.randn(1, 16, 40), torch.randn(1, 8, 1)
    with torch.inference_mode():
        whole = gen(z, g=voice)[0, 0].numpy()
    decoder = xtts_mlx.Decoder(gen)
    engine = xtts_mlx.Engine.__new__(xtts_mlx.Engine)
    engine._pool, engine.decoder, engine._frames = accel_pool(), decoder, 0
    assert np.allclose(engine.decode(z[:, :, :30], voice)[0, 0].numpy()[:-256 * 14], whole[:256 * 16], atol=1e-4)
    # second chunk: XTTS uses it from 1024 samples before the end of the first
    second = engine.decode(z[0], voice)[0, 0].numpy()
    assert len(second) == len(whole) and np.allclose(second[30 * 256 - 1024:], whole[30 * 256 - 1024:], atol=1e-4)


def accel_pool():
    import concurrent.futures
    return concurrent.futures.ThreadPoolExecutor(1)


def test_short_words_need_less_certainty(capsys):
    import whisper_mlx
    assert whisper_mlx._heard({"text": " Continue.", "avg_logprob": -1.07})
    assert not whisper_mlx._heard({"text": " Continue.", "avg_logprob": -1.31})
    assert not whisper_mlx._heard({"text": " Je ne sais pas trop.", "avg_logprob": -1.07})
    for stop in (" Hey Rocky, stop, or Lee.", " Rocky, arrête-toi tout de suite !"):
        assert whisper_mlx._heard({"text": stop, "avg_logprob": -1.4})
        assert not whisper_mlx._heard({"text": stop, "avg_logprob": -0.2, "compression_ratio": 5})
    capsys.readouterr()
    assert not whisper_mlx._heard({"text": " ...", "avg_logprob": -1.3})
    assert not capsys.readouterr().out


def test_llm_size(monkeypatch):
    """"./Rocky.command standard": one word picks the LLM."""
    pytest.importorskip("sounddevice")
    pytest.importorskip("TTS")
    import rocky_voice as rv
    monkeypatch.setattr(accel, "IS_MAC", True)

    def pick(model=None, size=None):
        return rv.default_model(types.SimpleNamespace(model=model, size=size, llm="llamacpp", body=True, robot=None))
    assert pick() == pick(size="light") == accel.MAC_LLM
    assert pick(size="standard") == pick(model="standard") == accel.MAC_LLM_BIG
    assert pick(model="owner/other:Q4_0", size="light") == "owner/other:Q4_0"


@pytest.mark.parametrize("check_s, order", [(0.0, "push first"), (0.7, "synthesis first")])
def test_no_silence_in_a_short_checked_piece(monkeypatch, check_s, order):
    """A slow check (Whisper turbo on a Mac): the start of a short piece waits
    for the end of its synthesis, so that it still plays while its end is checked."""
    pytest.importorskip("sounddevice")
    pytest.importorskip("TTS")
    torch = pytest.importorskip("torch")
    import voice_core as vc
    events = []

    def stream(piece, *a, **k):
        for _ in range(4):
            events.append("synth")
            yield torch.full((vc.TTS_RATE // 2,), 0.1)

    def check(audio, piece):
        events.append("check")
        return audio
    monkeypatch.setitem(vc.CHECK, "seconds", check_s)
    player = types.SimpleNamespace(push=lambda audio: events.append("push") if len(audio) else None)
    args = types.SimpleNamespace(max_pause=0.5, tts_max_piece=200, speed=1.0, stream_chunk=20, language="fr")
    vc.speak_reply(types.SimpleNamespace(inference_stream=stream), (None, None), [vc.FinalPiece("Je m'arrête là, ami.")],
                   player, args, {}, {"sentences": []}, check=check, check_final_only=True)
    first = events.index("push")
    assert events.index("check") > first
    assert (first > events.index("synth", 0) and "synth" in events[first:]) == (order == "push first")
    assert events.count("synth") == 4 and events[-1] == "push"


def test_two_whispers_take_turns(monkeypatch):
    """turbo listens, small checks his voice: mlx-whisper holds one model, which
    is not loaded again at every turn."""
    loads = []

    class ModelHolder:
        model = model_path = None

    def transcribe(audio, path_or_hf_repo, **kw):
        if ModelHolder.model is None or ModelHolder.model_path != path_or_hf_repo:
            loads.append(path_or_hf_repo)
            ModelHolder.model, ModelHolder.model_path = object(), path_or_hf_repo
        return {"segments": []}
    names = ("mlx", "mlx.core", "mlx_whisper", "mlx_whisper.transcribe")
    mods = {n: types.ModuleType(n) for n in names}
    mods["mlx"].core = mods["mlx.core"]
    mods["mlx.core"].set_cache_limit = lambda n: None
    mods["mlx_whisper"].transcribe = transcribe
    mods["mlx_whisper.transcribe"].ModelHolder = ModelHolder
    for name, mod in mods.items():
        monkeypatch.setitem(sys.modules, name, mod)
    import whisper_mlx
    monkeypatch.setattr(whisper_mlx, "_folder", lambda repo: repo)
    monkeypatch.setattr(whisper_mlx, "_fix_timestamps", lambda: None)   # (its own test above)
    turbo, small = whisper_mlx.MlxWhisper("turbo"), whisper_mlx.MlxWhisper("small")
    for w in (turbo, small, turbo, small, small, turbo):
        w.transcribe(np.zeros(16000, np.float32))
    assert loads == [turbo.repo, small.repo]


def test_models_list(monkeypatch, capsys):
    import models
    monkeypatch.setattr(models, "llm_there", lambda size: size == "light")
    monkeypatch.setattr(models, "voice_there", lambda: True)
    monkeypatch.setattr(models, "whisper_there", lambda name: True)
    fetched = []
    monkeypatch.setattr(models, "fetch_llm", lambda size, local_only=False: fetched.append(size))
    monkeypatch.setattr(models.shutil, "disk_usage", lambda p: types.SimpleNamespace(free=100e9))
    monkeypatch.setattr(sys, "argv", ["models.py", "light", "standard"])
    models.main()
    assert fetched == ["standard"]
    monkeypatch.setattr(models.shutil, "disk_usage", lambda p: types.SimpleNamespace(free=8e9))
    with pytest.raises(SystemExit, match="disk space"):
        models.main()
    assert models.llm_patterns(accel.MAC_LLM_BIG) == ["gemma*-Q4_0.gguf", "mmproj-*-Q8_0.gguf"]
