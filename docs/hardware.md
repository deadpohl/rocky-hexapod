<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# Hardware

Bill of materials of the author's robot. No prices and no shop links on
purpose: buy wherever suits you.

Three parts: "Part 1" is the 3D-printed body, "Part 2" the electronics that
make it a robot (which works on its own), and "Part 3" is only needed for the
optional AI brain.

## Part 1: the 3D body

You also need a 3D printer: PLA for the body, TPU for the foot caps. The
standard one-piece base needs a bed of about 271 x 291 mm; the 3-part base
fits 254 x 254 mm (see the [README](../README.md#work-in-progress-part-1) for
what is tested).

| Part | Qty | Role | Notes |
|---|---|---|---|
| Printed body | 1 set | Base (one piece, or 3 parts + 2 splice plates), shell, 2 clips, 6 legs (coxa, femur, tibia: 3 left, 3 right mirrored) | Rocky's own body, see [body/](../body/README.md) and [robot guide 01](guides/robot/01-print-and-assemble.md). PLA |
| TPU foot caps | 6 | Feet | Printed in TPU, from the same `body/stl/` folder |
| DS3218MG servo | 18 | Hips (6, in the base), knees (6, in the coxas) and ankles (6, in the femurs) | One model everywhere: easy to find, one angle scale (195.9 counts per 90 deg, measured). Take the coxas made for it, see [robot guide 01](guides/robot/01-print-and-assemble.md) |
| 695ZZ bearing (5 x 13 x 4) | 18 | One per joint, on the side opposite the horn | |
| M5 x 12 screw | 18 | Hip, knee and ankle pivots | Tapped into the plastic (4.2 mm pilot hole). No washer: a printed shim on the part bears on the bearing's inner race. Not longer: the servo case is 14.5 mm under the head. Too long? Add washers under the head, or cut them |
| M3 or self-tapping screws | 4 per servo | Servo tabs | 2.5 mm pilot holes |
| M3 x 10 screw | 6 | Foot caps (side screw) | |
| Thick CA glue or epoxy | | 3-part base only | |
| Servo extension cable, 15 cm | 6 | One per tibia | |

> **About the servos: do not cheap out.** Avoid MG996R servos (and similar
> budget ones). The author started with them: jitter, poor positioning
> precision, burnt-out servos, nothing but problems. Trying to save money here
> means paying twice, so buy the good servos from the start.
>
> The author's own robot still has an older model on its knees (DFRobot
> SER0066, harder to find) with a matching coxa. The DS3218MG is proven on the
> hips and ankles; on the knees it is the recommended choice, but it has not
> been tested on the robot yet.

## Part 2: the electronics and the robot

The printed body and the 18 servos from part 1 (good ones: no MG996R or other
budget servos, they jitter, lack precision and burn out, see the note above),
plus:

| Part | Qty | Role | Notes |
|---|---|---|---|
| Raspberry Pi 3B+ | 1 | Body computer: gait, IK, web UI, gamepad, screen, camera | Raspberry Pi OS Lite |
| microSD card | 1 | Raspberry Pi OS | 32 GB or more (the author's is about 64 GB) |
| Small USB power bank | 1 | Powers the Pi (USB input) | Not from the LiPo. Works, but not ideal, see the [roadmap](../ROADMAP.md) |
| ESP32 DevKit (ESP32-WROOM-32) | 1 | Real-time servo controller | Generic board with USB. Connected to the Pi by USB (serial) |
| PCA9685 16-channel PWM board | 2 | Servo PWM | Addresses 0x40 (left legs) and 0x41 (right legs) |
| 3S LiPo battery, 2200 mAh, XT60 | 1 | Main power | A discharge rating of 20C or more is plenty: the XL4016 caps the servo rail at 12 A, which is about 7 A drawn from the battery |
| LiPo voltage alarm (BX100) | 1 | Low battery beep | Used and recommended. The code does not monitor the battery |
| XL4016 buck converter, 12 A module | 1 | Servo rail, set to 6 V | The only regulator of the servo rail |
| Power switch | 1 | Main switch | SPST 20 mm snap-in, 12 V 20 A (YJ-SW019 type) with 4.8 mm faston terminals |
| Fuse (recommended) | 1 | Battery protection | **Not fitted on the author's robot.** Add one on the battery lead, rated for the battery current |
| GC9A01 round display, 240x240, SPI | 1 | Rocky's eye | |
| Waveshare IMX219-120 camera | 1 | Camera (120 deg wide angle), CSI port | |
| Bluetooth speaker | 1 | Rocky's voice (optional) | JBL Go 3, through bluez-alsa on the Pi. The voice can also play on the PC (`--voice-out pc`), and the speaker is now usually paired with the PC |
| Bluetooth gamepad | 1 | Driving | 8BitDo Ultimate 2C in Switch mode ("Pro Controller") |
| Shutdown push button (optional) | 1 | Clean shutdown (GPIO3 to GND) | Not fitted on the author's robot. `setup.sh` enables the matching `dtoverlay=gpio-shutdown` |
| Wires, connectors, heat shrink | | | |

No distance sensor, foot pressure sensor or IMU is fitted. They are
future plans, see the [roadmap](../ROADMAP.md).

## Part 3: the AI brain (PC)

| Part | Role | Notes |
|---|---|---|
| PC with Windows 11 | Runs the brain | The launchers are Windows `.bat` files |
| NVIDIA GPU, about 12 GB VRAM | LLM, Whisper and XTTS together | Developed on an RTX 3060 12 GB; `brain/preflight.py` expects about 10.3 GB free |
| RAM | | `brain/preflight.py` wants about 8 GB free |
| Microphone | You talk to Rocky through the PC | Any wireless or USB microphone the PC sees; pick it with `--mic` |
| Wifi network | PC and Pi on the same network | |
| Phone | Web UI and camera view | Any recent browser |

### Software and models (downloaded separately)

All of these belong to part 3.

| Item | Where it is used | License |
|---|---|---|
| Gemma 4 12B, Q4_K_M (about 7.6 GB) | LLM | Gemma Terms of Use |
| llama.cpp (Windows CUDA 13 build) | Serves the LLM | MIT |
| Ollama | Downloads the model, fallback server | MIT |
| faster-whisper `small` | Speech to text | MIT |
| Coqui XTTS-v2 (coqui-tts 0.27.5) | Voice, built-in studio speaker | Coqui Public Model License (non-commercial) |
| OpenCV Zoo YuNet and SFace | Face detection and recognition | See opencv_zoo |
| WeSpeaker ResNet34 (ONNX) | Voice recognition | See the model page |
| MIT AST AudioSet | Music detection | See the model page |
