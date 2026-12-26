<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# The brain on a Mac (Apple Silicon)

*The Mac version of [guide 01](../docs/guides/brain/01-brain-on-pc.md).*

> **State:** installed, measured and used for real conversations (microphone,
> camera, speakers) on one MacBook Pro M1 Pro, 32 GB, macOS 26. Never tried
> with the robot, nor on a 16 GB Mac.

What only a Mac needs is in this folder. Rocky's behavior (conversation, memory,
gestures, faces) is common to both computers, in [`brain/`](../brain/).

| File | What |
|---|---|
| `install.sh`, `requirements.txt` | installer, Python packages |
| `Rocky*.command` | launchers |
| `xtts_mlx.py` | the voice (XTTS-v2) on the GPU, through MLX |
| `whisper_mlx.py` | speech recognition on the GPU, through MLX |
| `xtts_mps.py` | the same voice through PyTorch, if MLX is missing |
| `mac_check.py` | the Mac's part of the check at launch |
| `models.py` | downloads the models, says which ones are there |
| `scenarios/` | test conversations, for `brain/chat_check.py` |
| `bench.py` | measures this Mac |

Target: a Mac with Apple Silicon, 16 GB of memory, macOS 15 or later.
About 15 GB of free disk space (23 GB with the 12B).

In short, with [Homebrew](https://brew.sh) installed:

```bash
git clone https://github.com/deadpohl/rocky-hexapod
cd rocky-hexapod/brain-mac
./install.sh                    # packages and models, 9 GB to download
./Rocky_dry_run.command         # talk to him, without the robot
```

## What changes from the PC

The CPU and the GPU of a Mac share one memory, and there is no CUDA.

| | PC (NVIDIA) | Mac |
|---|---|---|
| LLM | Gemma 4 12B, llama.cpp CUDA, file from Ollama | llama.cpp Metal (Homebrew), which downloads the model itself; no Ollama |
| Voice | XTTS-v2 on CUDA | the same voice and weights, on MLX |
| Hearing | faster-whisper on CUDA | Whisper on MLX (turbo from 24 GB of memory, else small) |
| Voice detector, faces, your voice | CPU | CPU |
| Memory watch | `nvidia-smi` | free memory at launch, then macOS's memory pressure |

Rocky's LLM on a Mac is `ggml-org/gemma-4-E4B-it-GGUF:Q4_0` (4.6 GB), whatever
the memory. The author's tests were made with the 12B (it points at the right
side 32 times out of 32); the smaller one has not been through them. One word
after the launcher picks another one:

| | LLM | For |
|---|---|---|
| `./Rocky.command light` | Gemma 4 E4B, 4.6 GB | the default, and 16 GB Macs |
| `./Rocky.command standard` | Gemma 4 12B, 7.2 GB | fewer mistakes, about twice slower; 24 GB of memory advised |
| `./Rocky.command large` | Gemma 4 26B, 15 GB | 32 GB Macs |

Each one is downloaded by `./install.sh` or `models.py` with the same word, else
the first time it is used. `--model` takes any other.

Measured on a MacBook Pro M1 Pro, 32 GB, on battery with other programs open:

| | Result |
|---|---|
| Voice, MLX, LLM loaded but idle | 2.1x to 3.2x real time, first sound in 0.13 to 0.20 s |
| Voice, MLX, while the E4B writes | 1.6x to 1.7x (about 1.3x is needed), first sound in 0.25 s |
| Voice, PyTorch (MPS), for comparison | 0.6x to 1.0x, first sound in 0.30 to 0.47 s |
| Whisper small, 2 s of speech | 0.18 to 0.31 s |
| Whisper turbo, 2.5 s of speech | 0.7 s; 6.6% of wrong words against 12.9% (synthetic voices, no noise) |
| E4B | 30 tokens/s, first word in 0.07 s, 11.1 GB of memory left |
| 12B | 7 to 8 tokens/s, first word in 0.40 to 0.46 s, 8 GB left |

Speech recognition is Whisper `turbo` from 24 GB of memory, `small` below
(`--whisper-model` to choose).

On a Mac, Rocky looks at the camera only when your words ask for it ("regarde",
"de quelle couleur...", see `brain/understand.py`) or when he speaks up on his
own. With an image on every sentence, the E4B described the person in front of
it instead of answering: 16 good replies out of 33, against 30 without the
image (one photo, `brain-mac/scenarios/comprehension.json`). `--vision auto`
gives the author's behavior back.

A question that deserves thought (a reason, an opinion, a story) gets 3 to 5
linked sentences instead of 1 to 3 short ones, and a calculation or a
comparison a short silent plan first (`--thought`; `none` gives the author's
behavior back). Measured on the same Mac, on battery, text only, one run of 16
questions each (`brain-mac/scenarios/reflexion.json`), median time to the first
sentence:

| LLM | Memory | Short replies | Longer | Silent plan first |
|---|---|---|---|---|
| `light` (E4B) | 5.4 GB | 0.6 s | 0.9 s | 3.0 s |
| `standard` (12B) | 8.4 GB | 1.6 s | 2.8 s | 6.5 s |
| `large` (26B) | 15.6 GB | 0.9 s | 1.3 s | 3.0 s |

Four small problems (an age, eggs left, an arrival time, who is the smallest),
a few tries each on another computer: straight away the E4B got 4 of 9 right,
with the plan 13 of 13. It still mixes up perspective and family links at
times. The 26B writes the most natural
French; the voice keeps up with it (1.6x while it writes), but it left 2.7 GB of
memory on a 32 GB Mac, which macOS calls tight: close the other programs.

## Install

1. Install [Homebrew](https://brew.sh) if you do not have it. macOS may first
   offer to install Apple's command line tools (they hold `git`): accept.
2. In the Terminal, the four lines at the top of this page. `install.sh` puts
   llama.cpp and Python 3.13 (Homebrew), the Python packages in
   `brain-mac/.venv`, the face and voice recognition models, then the big
   models:

   | | Download |
   |---|---|
   | `./install.sh` or `./install.sh light` | Gemma 4 E4B, voice, hearing: about 9 GB |
   | `./install.sh standard` | Gemma 4 12B instead: about 11 GB |
   | `./install.sh light standard` | both: about 16 GB |
   | `./install.sh none` | none now, each one on the first start |

   Interrupted? Run it again: what is there is not downloaded twice.
   `.venv/bin/python models.py --list` says what is there. The models live
   outside this folder, in `~/.cache/huggingface/hub` and
   `~/Library/Application Support/tts`: delete them there to get the space
   back. The voice (XTTS-v2) is under Coqui's
   [non-commercial license](https://coqui.ai/cpml); using it here accepts it.
3. With a robot: put its address in `brain/settings.conf` (`ROBOT_HOST`).
   Photos go to `~/Movies/Rocky` (`VIDEOS_DIR`).

## Measure

```bash
.venv/bin/python bench.py
```

No microphone, speaker or robot needed. Close the programs that use the GPU
(3D, slicer, video): one run beside them gave 1.1x instead of 1.7x. The first run downloads the models.
It gives the delay before the first sound, the speed of the voice (it must
stay above real time, about 1.3x, or there are gaps), the time to understand a
sentence, the speed of the LLM, and the memory left with everything loaded.
`--all-voices` also measures the voice through PyTorch, on the GPU and the CPU.

## Launchers

Double-click them, or run them in the Terminal. Options go after the name,
the LLM first if you want another one: `./Rocky_dry_run.command standard`.

| Launcher | What |
|---|---|
| `Rocky_dry_run.command` | Without the robot: webcam, microphone and speakers of the Mac; the movements are only printed |
| `Rocky.command` | On the robot |
| `Rocky_EN.command` | On the robot, always in English |

The first two speak French, unless `settings.conf` holds `ROCKY_LANGUAGE=en`.
It is read when Rocky starts. So is `ROCKY_VOICE`, for another voice:
`ROCKY_VOICE=Nova Hogarth`, for example, is a woman's voice. `.venv/bin/python
../brain/voices.py --list` gives the 58 names.

Check first with `./Rocky_dry_run.command --check`: `OK` is good, `!!` needs an
eye, `KO` must be fixed.

macOS asks once for the microphone and the camera, on behalf of the Terminal.
If you refused: System Settings > Privacy & Security > Microphone, and Camera.

## Tests

They need no microphone, model or robot:

```bash
.venv/bin/pip install pytest flask flask-sock
.venv/bin/python -m pytest ../tests
```

## If something is wrong

- **Rocky sees through your iPhone.** Continuity Camera can come first: try
  `--camera 1`, or turn it off on the iPhone (AirPlay & Continuity).
- **Rocky answers his own voice.** Lower the speakers, use headphones, or raise
  `--echo-guard 1.0`.
- **Gaps in the voice, everything slow.** The memory is full: close the browser
  and the big programs. The end-of-session report gives the lowest free memory.
- **The LLM does not start.** Read `brain/logs/llama_server.log`, and update
  llama.cpp: `brew upgrade llama.cpp`.
