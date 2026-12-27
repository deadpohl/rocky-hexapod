# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
llm.py -- Access to the local LLM, through Ollama or llama.cpp (Rocky's
default, see rocky_voice --llm). BACKEND is "ollama" until configure() is
called (lightweight scripts).

Why llama.cpp: with gemma4 (sliding window attention), Ollama 0.35 re-reads
the WHOLE system prompt (~2400-2900 tokens) on every exchange (0.27s
measured): its prompt cache does not help. llama-server with --swa-full
reuses it: 1st token in 0.1s instead of 0.4s, 30 characters ready in 0.36s
instead of 0.6-0.7 (measured on a typical Rocky conversation, with and
without an image). With flash attention and a q8_0 cache, 8.3 GB of VRAM vs
8.1 for Ollama.

The llama.cpp server is started and stopped by Rocky (LlamaServer). It reuses
the model file already downloaded by Ollama (ollama show --modelfile):
nothing is downloaded twice. Binaries: tools/llama.cpp/ at the repo root
(not versioned; Windows CUDA release from github.com/ggml-org/llama.cpp,
llama-*-bin-win-cuda-13.4-x64.zip + cudart-*.zip unzipped in the same place).
On a Mac: "brew install llama.cpp" (Metal), and the model can be named
"owner/repo:quant": llama-server downloads it itself, without Ollama.

No torch in this module: usable by lightweight scripts (translate_subs.py).
"""
import json
import os
import shutil
import subprocess
import time

import requests

import accel

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
LLAMACPP_PORT = 8081
LLAMACPP_URL = f"http://127.0.0.1:{LLAMACPP_PORT}"
LLAMACPP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "llama.cpp")
BACKEND = "ollama"   # or "llamacpp" (configure())
SERVER = None        # running LlamaServer: restarted if it stopped (see _ensure_server)
ON_RESTART = None    # called just before a restart (Rocky says it out loud)


def _ensure_server():
    if BACKEND == "llamacpp" and SERVER is not None and not SERVER.alive():
        if ON_RESTART:
            try:
                ON_RESTART()
            except Exception:  # noqa: BLE001
                pass
        SERVER.restart()


def configure(backend):
    global BACKEND
    if backend not in ("ollama", "llamacpp"):
        raise ValueError(backend)
    BACKEND = backend


def _openai_messages(messages):
    """Ollama format ({"images": [b64]}) -> llama-server OpenAI format."""
    out = []
    for m in messages:
        if m.get("images"):
            parts = [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
                     for b64 in m["images"]]
            out.append({"role": m["role"], "content": parts + [{"type": "text", "text": m.get("content", "")}]})
        else:
            out.append({"role": m["role"], "content": m.get("content", "")})
    return out


def _llamacpp_payload(messages, options, extra, stream):
    o = options or {}
    payload = {"messages": _openai_messages(messages), "stream": stream,
               "temperature": o.get("temperature", 0.8), "max_tokens": o.get("num_predict", 150),
               "top_k": o.get("top_k", 64), "top_p": o.get("top_p", 0.95), "cache_prompt": True}
    if (extra or {}).get("think") is False:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    elif (extra or {}).get("think_tokens"):
        # Reasoning before the reply, cut after that many tokens. It comes apart
        # (reasoning_content): never spoken, never kept in the history. Gemma marks
        # it at the START of the prompt: switching it from one reply to the next
        # makes the server read everything again.
        payload["chat_template_kwargs"] = {"enable_thinking": True}
        payload["thinking_budget_tokens"] = extra["think_tokens"]
        payload["max_tokens"] += extra["think_tokens"]
    return payload


def _post_fitting(messages, options, extra, stream, timeout):
    """POST to llama-server. If the request is too long for the context
    (error 400 "exceeds the available context size"), the oldest exchanges
    are removed one by one and it retries. Rocky's system prompt alone was
    3271 tokens out of 4096: with an image and history, it barely fits."""
    msgs = list(messages)
    while True:
        resp = requests.post(LLAMACPP_URL + "/v1/chat/completions", json=_llamacpp_payload(msgs, options, extra, stream),
                             stream=stream, timeout=timeout)
        if resp.status_code == 400 and "context" in resp.text and len(msgs) > 2:
            resp.close()
            msgs.pop(1)   # the oldest message after the system prompt
            print(f"[llm] request too long for the context -- history shortened ({len(msgs) - 1} messages)")
            continue
        resp.raise_for_status()
        return resp


def stream_chat(model, messages, options=None, extra=None, timeout=120):
    """Text pieces of the reply, as they are generated."""
    _ensure_server()
    if BACKEND == "llamacpp":
        with _post_fitting(messages, options, extra, True, timeout) as resp:
            for line in resp.iter_lines():
                if not line.startswith(b"data: ") or line == b"data: [DONE]":
                    continue
                d = json.loads(line[6:])
                piece = (d.get("choices") or [{}])[0].get("delta", {}).get("content")
                if piece:
                    yield piece
        return
    payload = {"model": model, "messages": messages, "stream": True, "keep_alive": -1,
               "options": {"temperature": 0.8, "num_predict": 150, **(options or {})}}
    payload.update(extra or {})
    with requests.post(OLLAMA_URL, json=payload, stream=True, timeout=timeout) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines():
            if not line:
                continue
            msg = json.loads(line)
            piece = msg.get("message", {}).get("content", "")
            if piece:
                yield piece
            if msg.get("done"):
                return


def chat(model, messages, options=None, extra=None, timeout=300):
    """Complete reply (not streamed)."""
    _ensure_server()
    if BACKEND == "llamacpp":
        return _post_fitting(messages, options, extra, False, timeout).json()["choices"][0]["message"]["content"]
    payload = {"model": model, "messages": messages, "stream": False, "keep_alive": "5m",
               "options": options or {}}
    payload.update(extra or {})
    r = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json()["message"]["content"]


def warmup(model, system_prompt, extra=None, options=None):
    """Loads the model and caches the system prompt before the 1st turn."""
    msgs = [{"role": "system", "content": system_prompt}, {"role": "user", "content": "Hello."}]
    if BACKEND == "llamacpp":
        chat(model, msgs, {**(options or {}), "num_predict": 1}, extra, timeout=180)
        return
    payload = {"model": model, "stream": False, "keep_alive": -1, "messages": msgs,
               "options": {"num_predict": 1, **(options or {})}}
    payload.update(extra or {})
    requests.post(OLLAMA_URL, json=payload, timeout=180).raise_for_status()


def unload(model):
    """Frees Ollama's VRAM on exit (llama.cpp: LlamaServer.stop)."""
    if BACKEND == "llamacpp":
        return
    try:
        requests.post(OLLAMA_URL, json={"model": model, "messages": [], "keep_alive": 0}, timeout=10)
    except requests.RequestException:
        pass


def is_hf(model):
    """"owner/repo:quant" on Hugging Face, downloaded by llama-server itself?"""
    return "/" in model


def thinks(model):
    """qwen3 and gemma4 "think" before answering unless told not to."""
    return model.lower().rsplit("/", 1)[-1].startswith(("qwen3", "gemma4", "gemma-4"))


def find_server():
    """llama-server: tools/llama.cpp/, else the one on the PATH (Homebrew),
    or None."""
    exe = os.path.join(LLAMACPP_DIR, "llama-server.exe" if os.name == "nt" else "llama-server")
    if os.path.exists(exe):
        return exe
    if os.name == "nt":
        return None
    return shutil.which("llama-server") or next(   # (a double-clicked launcher may have a short PATH)
        (p for p in ("/opt/homebrew/bin/llama-server", "/usr/local/bin/llama-server") if os.path.exists(p)), None)


def ollama_files(model):
    """(model .gguf, image projector .gguf or None) of an Ollama model."""
    out = subprocess.run(["ollama", "show", "--modelfile", model], capture_output=True, text=True, check=True).stdout
    files = [line[5:].strip() for line in out.splitlines() if line.startswith("FROM ") and os.path.exists(line[5:].strip())]
    if not files:
        raise RuntimeError(f"model file for {model} not found (ollama show --modelfile)")
    return files[0], (files[1] if len(files) > 1 else None)


def kill_with_parent(proc):
    """Windows: attaches `proc` to a "job" the system closes when this process
    dies, however it dies, and `proc` dies with it. When Rocky's window is
    closed with the X button, atexit does not run: two orphan llama-server
    processes kept 9 GB of VRAM and the next Rocky got stuck. Returns the job
    (keep it), or None on other systems / on failure."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", ctypes.c_ulonglong * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = k32.CreateJobObjectW(None, None)
    info = Extended()
    info.BasicLimitInformation.LimitFlags = 0x2000   # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not job or not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)) \
            or not k32.AssignProcessToJobObject(job, int(proc._handle)):   # 9: JobObjectExtendedLimitInformation
        return None
    return job


class LlamaServer:
    """llama-server started for the session, stopped at the end (even if
    Rocky is killed, see kill_with_parent)."""

    def __init__(self, model, ctx=5120, log=print):
        global SERVER
        exe = find_server()
        if exe is None:
            raise RuntimeError(f"llama.cpp missing ({LLAMACPP_DIR}) -- see the header of llm.py")
        if is_hf(model):
            source, mmproj = ["-hf", model], None   # (the image projector comes with it)
            self.start_timeout = 3600   # the first start downloads the model (several GB)
        else:
            gguf, mmproj = ollama_files(model)
            source = ["-m", gguf]
            self.start_timeout = 120
            # The same model loaded in Ollama would take the VRAM twice
            subprocess.run(["ollama", "stop", model], capture_output=True)
        # --load-mode none: without it, the model file (7 GB) also stayed in
        # RAM although it is entirely on the graphics card: 7.6 GB used
        # instead of 1.4, and a 15s startup instead of 4 (the PC choked with
        # a browser open next to it).
        self.cmd = [exe, *source, "-ngl", "99", "-c", str(ctx), "--swa-full", "-fa", "on", "-ctk", "q8_0",
                    "-ctv", "q8_0", "--host", "127.0.0.1", "--port", str(LLAMACPP_PORT),
                    "-np", "1"]
        if accel.IS_MAC:
            # Memory shared by the CPU and the GPU: Metal reads the mapped file
            # where it is (the default load mode), a copy would cost its size
            # again. And llama-server keeps up to 8 GB of old prompts in RAM by
            # default: half of a 16 GB Mac. The conversation takes about 50 MB
            # there, a question on an image 8 to 14: with 256 MB, a series of them
            # pushed the conversation out, and it was read again (7 to 10 s).
            self.cmd += ["--cache-ram", "512"]
        else:
            self.cmd += ["--load-mode", "none"]
        if mmproj:
            self.cmd += ["--mmproj", mmproj]
        self.log = log
        self.log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "llama_server.log")
        os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
        open(self.log_path, "w").close()   # log of this session only
        self._start()
        SERVER = self

    def alive(self):
        return self.proc.poll() is None

    def restart(self):
        """The server stopped mid-session: restart it (~15-25s)."""
        self.log(f"[llm] llama.cpp stopped (code {self.proc.poll()}) -- restarting")
        self._log.close()
        self._start()

    def _start(self):
        log = self.log
        self._log = open(self.log_path, "a", encoding="utf-8", errors="replace")
        log("[llm] starting llama.cpp (prompt cache reused)...")
        self.proc = subprocess.Popen(self.cmd, stdout=self._log, stderr=subprocess.STDOUT,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                     start_new_session=os.name != "nt")   # Ctrl+C is for Rocky, not for it
        try:
            self._job = kill_with_parent(self.proc) if os.name == "nt" else accel.stop_with_parent(self.proc)
        except Exception:  # noqa: BLE001 -- without it, the normal stop still works
            self._job = None
        if os.name == "nt" and self._job is None:
            log("[llm] (the server will not be stopped if the window is closed with the X button)")
        t0, said = time.time(), False
        while time.time() - t0 < self.start_timeout:
            if self.proc.poll() is not None:
                raise RuntimeError(f"llama.cpp stopped during startup (see {self.log_path})")
            try:
                if requests.get(LLAMACPP_URL + "/health", timeout=1).status_code == 200:
                    log(f"[llm] llama.cpp ready ({time.time() - t0:.0f}s)")
                    return
            except requests.RequestException:
                pass
            if not said and time.time() - t0 > 30 and self.start_timeout > 120:
                said = True
                log("[llm] still loading: on the first start the model is downloaded (several GB), let it run")
            time.sleep(0.5)
        self.stop()
        raise RuntimeError(f"llama.cpp is not responding (see {self.log_path})")

    def stop(self):
        global SERVER
        if SERVER is self:
            SERVER = None   # intended stop: no more automatic restart
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self._log.close()
