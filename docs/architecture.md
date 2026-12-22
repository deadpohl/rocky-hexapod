<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# Architecture

The project is two independent parts. The boundary between them is
[protocol.md](protocol.md): the brain only talks to the robot through the
WebSocket and the camera stream described there.

| Part | Hardware | Job | Code |
|---|---|---|---|
| **1. The robot** | | Solid. Works on its own, no PC needed. | |
| Real-time servo controller | ESP32 | Receives 18 target angles, smooths them and writes the PWM to 2x PCA9685 in a fixed 200 Hz loop. Makes no decision of its own. | `firmware/esp32_hexapod/esp32_hexapod.ino` |
| Body | Raspberry Pi 3B+ | Gait, inverse kinematics, control modes and postures, web UI, gamepad, eye screen, camera stream, autonomy safeguards. | `robot/` |
| **2. The AI brain** | | Experimental and optional. Connects to the robot over wifi. | |
| Brain | Windows PC with an NVIDIA GPU | Wake word, speech to text, LLM with vision, voice synthesis, face and voice recognition, music detection, body moves. | `brain/` |

What each part needs from the other:

- **The robot needs nothing from the brain.** `robot/main_serial.py` drives
  the servos from the gamepad or the web page with no PC on the network. The
  PC heartbeat only matters in autonomy mode, which you enter on purpose
  (L1 + B).
- **The brain needs a robot only for the body.** Without `--robot`,
  `brain/rocky_voice.py` runs as a dry run: movements are printed, nothing
  is sent, the camera is the PC's webcam and the voice plays on the PC. With
  `--robot` it uses the Pi's WebSocket, camera stream and (optionally) audio
  port.

## Overview

```mermaid
flowchart LR
    subgraph PC["PC brain (Windows, GPU)"]
        MIC[Microphone] --> STT[faster-whisper<br/>wake word + STT]
        STT --> LLM[Gemma 4 12B<br/>llama.cpp / Ollama]
        LLM --> TTS[XTTS-v2 voice]
        LLM --> MOVES[rocky_body / rocky_moves]
        VISION[Vision: faces, gaze,<br/>scene change] --> LLM
    end

    subgraph PI["Raspberry Pi 3B+ (body)"]
        SRV[Flask server :8000<br/>HTTP + WebSocket /ws]
        MAIN[main_serial.py<br/>gait + IK, 50 Hz]
        PAD[gamepad_bridge]
        CAM[camera_stream.py :8080<br/>MJPEG]
        SINK[rocky_audio_sink.py :8091]
        DISP[display_main.py<br/>GC9A01 eye]
        SRV --> MAIN
        PAD --> MAIN
        MAIN -. state files in /dev/shm .-> DISP
    end

    subgraph ESP["ESP32 (real time)"]
        FW[esp32_hexapod.ino<br/>200 Hz loop]
    end

    GP[Bluetooth gamepad] --> PAD
    PHONE[Phone / browser] --> SRV
    PHONE --> CAM
    MOVES -- "WebSocket ws://pi:8000/ws<br/>commands + heartbeat" --> SRV
    CAM -- "MJPEG http://pi:8080/stream" --> VISION
    TTS -- "TCP :8091, PCM 24 kHz" --> SINK
    SINK -- "Bluetooth A2DP" --> SPK[Bluetooth speaker]
    MAIN -- "USB serial 500000 baud<br/>ASCII frames" --> FW
    FW -- "I2C 400 kHz" --> PCA[2x PCA9685] --> SERVOS[18 servos]
```


In the diagram, the PC subgraph is part 3 and the Pi and the ESP32 are
part 2 (part 1 is the printed body, which has no software to draw).
Everything crossing from the PC to the Pi (the WebSocket, MJPEG and
TCP arrows) is defined in [protocol.md](protocol.md).

## Part 2: the electronics and the robot

### Links inside the robot

- **Pi to ESP32:** USB serial at 500000 baud, one ASCII line per control tick
  (`S` followed by 18 angles in degrees). See [protocol.md](protocol.md).
- **Between processes on the Pi:** the screen and the gait program are
  separate processes. They share small JSON state files (most in
  `/dev/shm`): robot standing or not, eye skin, Rocky's face state, current
  emote, ambient light, Bluetooth health.

### The body (Pi)

The main program is `robot/main_serial.py`. It builds a `SerialHexapod`
(`robot/main.py`), starts the 50 Hz control loop (`CONTROL_LOOP_HZ` in
`robot/config.py`), the gamepad bridge, the autonomy module and the Flask
web server on port 8000.

Each control tick:

1. `control_modes.py` turns sticks (gamepad or web) into a walk command or a
   body pose, with a low-pass filter, a deadzone and slew limits.
2. `gait.py` computes the six foot positions for the current gait (tripod,
   tetrapod, metachronal), cadence and step length.
3. `ik.py` solves each leg, adds the rest offsets and per-servo trims, and
   clamps every joint to its measured limits (`SERVO_LIMITS_DEG`).
4. `serial_driver.py` applies the direction of each servo (`SERVO_DIR`) and
   sends one frame of 18 angles to the ESP32.

Other services on the Pi run separately: `display/display_main.py` (eye
screen, system Python), `camera_stream.py` (system Python, picamera2),
`rocky_audio_sink.py`, `bt_watchdog.py`, the speaker reconnect timer and the
wifi fallback. See [robot guide 04](guides/robot/04-raspberry-pi.md).

### Safety mechanisms

These are the safeguards found in the code. None of them replaces a hand on
the power switch.

**On the ESP32**
- At power-up every channel stays without torque until the first command
  from the Pi (no automatic move).
- A channel coming out of relax is ramped by the normal smoothing, never
  jumped to its target.
- Pulse widths are clamped to 100..650 counts (`PWM_ABS_MIN` /
  `PWM_ABS_MAX`).
- There is no serial timeout in the firmware: if the Pi stops sending, the
  servos hold their last target.

**On the Pi**
- **Joint limits:** every angle is clamped to `SERVO_LIMITS_DEG` in
  `robot/config.py` (absolute limits measured on the real robot), also in
  emotes (`emote_core.clamp_to_limits()`). `config.py` warns at import if a
  limit asks for a pulse outside the firmware range.
- **Emergency stop:** the `emergency_stop` command (web UI) disarms the
  control modes and relaxes every servo. No frame is sent until `arm`.
- **Standing checks:** nothing is sent to the servos until the robot has
  stood up through its staged startup sequence (`startup.py`). Emotes, the
  curious gesture and autonomy are refused when the robot is not
  standing (and emotes also when it is walking or not in a neutral pose).
- **Stick watchdogs:** no stick frame for 0.8 s sets the sticks to zero
  (`STICKS_TIMEOUT_S`); sticks released for 0.5 s stop the walk
  (`WALK_DEADMAN_S`). The gamepad bridge sends a keepalive every 0.15 s.
- **Gamepad lost:** in autonomy mode, the robot stops, Rocky loses control
  and the robot lies down (`autonomy.pad_lost()`).
- **Curious gesture failsafe:** a raised leg commanded over WebSocket is
  released after 10 s if no release arrives.
- **Serial link recovery:** if the ESP32 does not answer a ping at startup,
  the Pi resets it through the USB RTS line; a lost serial port (brownout,
  USB unplugged) is reopened automatically.

**On the Pi system**
- `bt_watchdog.py` power-cycles the Bluetooth chip when it crashes.
- The web shutdown button uses a sudoers rule limited to
  `/sbin/shutdown -h now`.
- `wifi-fallback.service` starts a rescue hotspot when no known wifi is
  found (if a hotspot password is set).

## Part 3: the AI brain

### Links to the robot

These are the only places where the brain touches the robot (details in
[protocol.md](protocol.md)):

- **PC to Pi:** JSON commands over the WebSocket `ws://<pi>:8000/ws` (the
  same endpoint the web UI uses), plus a heartbeat twice a second. HTTP
  `GET /status` and `GET /rocky/heartbeat` also exist.
- **Camera:** the Pi serves an MJPEG stream on port 8080 (`/stream`, with an
  optional `?fps=N` per client). The brain reads it at 10 images per second;
  a phone can watch it at the same time.
- **Voice:** the PC streams Rocky's voice as raw 16-bit mono PCM at 24 kHz
  over TCP port 8091. The Pi plays it on its default ALSA output, which
  `setup.sh` routes to the Bluetooth speaker through bluez-alsa. With
  `--voice-out pc`, the voice plays on the PC instead.

### The brain (PC)

Entry point: `brain/rocky_voice.py`, started by `brain/Rocky.bat` and its
variants.

- **Listening:** faster-whisper (`small` model) on the GPU. No separate wake
  word engine: in standby, every utterance is transcribed and searched for
  "Rocky" and its usual misspellings (`brain/wake.py`).
- **Thinking:** Gemma 4 12B with vision, served by llama.cpp
  (`brain/llm.py`), with Ollama as fallback. The system prompt is in
  `brain/system_prompt.txt` and `brain/system_prompt_body.txt`.
- **Speaking:** Coqui XTTS-v2 with a built-in studio voice, rewritten into
  Rocky's speech style by `brain/rocky_speak.py`.
- **Seeing:** the robot's camera stream; face recognition (OpenCV YuNet and
  SFace, `brain/faces.py`), gaze and head tilt (`brain/gaze.py`), scene
  change detection.
- **Hearing more:** voice recognition (WeSpeaker ONNX, `brain/voice_id.py`),
  music detection (Audio Spectrogram Transformer, `brain/music.py`), sudden
  noises (`brain/startle.py`), tapped rhythms (`brain/rhythm.py`).
- **Moving:** the LLM writes short tags in its reply (`[point: left]`,
  `[look: right]`...). `brain/rocky_body.py` and `brain/rocky_moves.py` turn
  them into robot commands, sent by `brain/hexapod_link.py`.
- **Behaviors** can be switched on and off in `brain/features.txt`.

### Safety of autonomy mode

These safeguards run on the robot, so a PC that crashes or goes silent cannot
leave it driving.

- Rocky can only move the robot after you hand over control on the gamepad
  (hold L1 and press B), with the robot standing and the PC heartbeat alive.
- Heartbeat: the PC sends one every 0.5 s. Without heartbeat or other Rocky
  command for 8 s (`ROCKY_TIMEOUT_S`), the robot goes back to manual control.
- Rocky's walk is capped at 60% stick, 4 s of continuous translation then a
  forced 1 s pause.
- **A** on the gamepad is STOP: the robot stops dead and Rocky cannot move
  for 3 s, but keeps talking. Any other button takes control back. Pushing a
  stick overrides Rocky.
- Experimental, not fitted on the author's robot and never tested on it:
  if a VL53L1X distance sensor is present (`robot/tof.py`), it blocks
  Rocky's forward walk when an obstacle is closer than `TOF_OBSTACLE_MM`
  (turning and backing up stay allowed).
- Rocky can only trigger emotes from a whitelist (`ROCKY_EMOTES`).
