<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# 01. The brain on the PC

*Brain guide: part 3, the AI brain. Optional and experimental; the robot works without it.*

This is **part 3**, and it is optional: the robot (guides in
[`docs/guides/robot/`](../robot/01-print-and-assemble.md)) works without it. Do
the robot guides first, up to "first steps". The brain talks to the robot
over wifi, see [protocol.md](../../protocol.md).

Goal: Rocky runs on a Windows PC with an NVIDIA GPU (about 12 GB of VRAM),
talks through the robot and passes the preflight check.

Developed on Windows 11 with an RTX 3060 12 GB, Python 3.13, torch
2.6.0+cu124. Everything runs locally.

## Steps

1. **Prerequisites:** a recent NVIDIA driver, [Python 3.13](https://www.python.org/downloads/windows/)
   for Windows, Git, and the repo cloned on the PC.
2. **Python environment.** The launchers expect it in `brain\.venv-tts`:

   ```bat
   cd rocky-hexapod\brain
   py -3.13 -m venv .venv-tts
   ```

3. **CUDA build of torch first** (see the
   [PyTorch install selector](https://pytorch.org/get-started/locally/)),
   then the rest:

   ```bat
   .venv-tts\Scripts\pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
   .venv-tts\Scripts\pip install -r requirements.txt
   ```

4. **The model, through Ollama.** Install [Ollama](https://ollama.com/download)
   and pull Gemma 4 12B (Q4_K_M, about 7.6 GB):

   ```bat
   ollama pull gemma4:12b
   ```

   Rocky uses a variant without the draft model, which does not fit in
   VRAM next to Whisper and XTTS. Find the model's blob paths with
   `ollama show --modelfile gemma4:12b`, put them on the two `FROM` lines of
   `brain\Modelfile.gemma4-nodraft` (they hold a placeholder for your
   Ollama models folder), then:

   ```bat
   ollama create gemma4-12b-nodraft -f Modelfile.gemma4-nodraft
   ```

5. **llama.cpp** serves the model by default (faster replies, see
   `brain/llm.py`); it reads the model file already downloaded by Ollama.
   From the [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases),
   download the Windows CUDA 13 build (`llama-*-bin-win-cuda-13.x-x64.zip`)
   and the matching `cudart-*.zip`, and unzip both together into
   `tools\llama.cpp\` at the **repo root** (next to `brain\`), so that
   `tools\llama.cpp\llama-server.exe` exists. Rocky starts and stops the
   server himself, and falls back to Ollama if it does not start.
6. **Settings:**

   ```bat
   copy settings.example.conf settings.conf
   notepad settings.conf
   ```

   - `ROBOT_HOST`: the Pi's IP or host name (default `raspberrypi.local`).
   - `VIDEOS_DIR`: where photos go (default `<your home>\Videos\Rocky`).
7. **Optional recognition models** (CPU, small):

   ```bat
   .venv-tts\Scripts\python faces.py --fetch
   .venv-tts\Scripts\python faces.py enroll Fabien photo1.jpg video.mp4
   .venv-tts\Scripts\python voice_id.py --fetch
   .venv-tts\Scripts\python voice_id.py enroll Fabien my_voice.wav
   ```

   Use your own name. Embeddings stay in `brain\memory\` (ignored by git).
   Whisper, XTTS-v2 and the music model download themselves on first use;
   XTTS-v2 is under the Coqui Public Model License (non-commercial).
8. **Find your microphone:**

   ```bat
   .venv-tts\Scripts\python rocky_voice.py --list-devices
   ```

   Then pass a part of its name with `--mic` (for example
   `Rocky.bat --mic Wireless`).
9. **Preflight check.** Robot on, `main_serial.py` running, PC on the same
   network. Close GPU-hungry programs (browsers, video editors, slicers...).

   ```bat
   Rocky.bat --check
   ```

   It checks the LLM, VRAM, RAM, microphone, audio output, camera, robot
   link, ToF and llama.cpp in about 10 s, with no sound or movement. A ToF
   warning is expected: no distance sensor is fitted.
   `OK` is good, `!!` needs an eye, `KO` must be fixed.

## Launchers (`brain\*.bat`)

| Launcher | What |
|---|---|
| `Rocky.bat` | Rocky on the robot, all French. The voice plays on the robot's speaker if the Pi answers on port 8091 (`hexapod-rocky-audio`), otherwise on the PC |
| `Rocky_EN.bat` | Same, all English |
| `Rocky_PC_sound.bat`, `Rocky_EN_PC_sound.bat` | Voice on the PC's audio output (`--voice-out pc`), leaves the Pi's Bluetooth to the gamepad |
| `Rocky_ollama.bat` | LLM served by Ollama instead of llama.cpp |
| `Expressions_demo.bat` | Expressions demo (eyes and body) for filming; Rocky must not run. Options: `--eyes-only`, `--slow 1.5`, `--loop`, `--nose 0.3` |

Extra options go after the launcher name (`Rocky.bat --mic Wireless --no-faces`).
`rocky_voice.py --help` lists them all. The brain has only been run and
tested on Windows. On Linux you would have to write your own launchers
from the command lines in the `.bat` files, and expect to fix a few
things.

## Without the robot

The brain can run alone: without `--robot` its movements are only printed
("dry run", nothing is sent), the camera is webcam 0 and the voice plays on
the PC. Handy to try the conversation first, for example
`.venv-tts\Scripts\python rocky_voice.py --body`. The `.bat` launchers all
pass `--robot`, so start `rocky_voice.py` yourself for this.

## Check it works

- `Rocky.bat --check` ends with no `KO`.
- `Rocky.bat` loads the models, then the robot's eye reacts when you say
  "Rocky" and his voice comes out of the speaker (the robot's, or the PC's with
  `--voice-out pc`).
- The tests pass:

  ```bat
  .venv-tts\Scripts\pip install pytest
  .venv-tts\Scripts\python -m pytest -q -p no:cacheprovider ..\tests
  ```

> **Stuck?** Give this repository's address to your favorite AI assistant and let it guide you: the code and the docs are all in here.
