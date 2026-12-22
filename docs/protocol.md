<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# Protocols

This page is the **boundary between parts 2 and 3** of the project: the robot
(part 2: Pi and ESP32) and the AI brain (part 3: the PC). The robot serves the
WebSocket/HTTP API, the camera stream and the audio port described here; the
brain is one client among others (the web UI is another). Anything that speaks
this protocol can drive the robot, with or without the brain.

Two links matter: the serial link between the Pi and the ESP32, and the
WebSocket/HTTP link between clients (web UI, PC brain) and the Pi. The code
is the reference: `firmware/esp32_hexapod/esp32_hexapod.ino`,
`robot/serial_driver.py`, `robot/server.py`, `brain/hexapod_link.py`.

## Pi to ESP32 (serial)

- USB serial, **500000 baud**, ASCII lines ending with `\n`.
- The Pi picks the first `/dev/ttyUSB*` then `/dev/ttyACM*` (override with
  `main_serial.py --port`).
- One `S` frame per control tick (50 Hz). The ESP32 runs its own 200 Hz loop
  and smooths toward the last target.

### Angle order

18 angles, in degrees, relative to the servo's electrical center ("wire
degrees", after the rest pose, trims and servo directions (`SERVO_DIR`)
computed on the Pi):

| Index | 0-2 | 3-5 | 6-8 | 9-11 | 12-14 | 15-17 |
|---|---|---|---|---|---|---|
| Leg | L1 | L2 | L3 | R1 | R2 | R3 |

Inside each leg: coxa, femur, tibia. L = left, R = right; 1 = front,
2 = middle, 3 = rear.

### Commands

| Command | Meaning |
|---|---|
| `S a0 a1 ... a17` | 18 target angles. Exponential smoothing on the ESP32 (`ALPHA`, 0.35 by default). The value `999` on a channel relaxes that channel only (no torque). |
| `D duration_ms a0 ... a17` | Same targets, but reached by linear interpolation over `duration_ms` (minimum 1 ms). Receiving `S` or `D` switches the mode. |
| `C` | Center: every angle to 0. |
| `R` | Relax every channel (same as `S` with 18x `999`). |
| `K i cmin cmid cmax` | Live PWM calibration of channel `i` (RAM only, lost at power off). Replies `DBG:K_OK ...` or `DBG:K_ERR`. |
| `A alpha` | Live smoothing factor, 0..1 (RAM only). Replies `DBG:ALPHA_OK` or `DBG:ALPHA_ERR`. |

### Replies

The ESP32 only prints debug lines starting with `DBG:`:

- `DBG:SETUP_OK` at boot.
- `DBG:tick_overflow=<n>` every 5 s (ticks that went over the 5 ms budget).
- Replies to `K` and `A`.

The Pi uses `A 2` as a ping: the value is out of range, so the firmware
always answers `DBG:ALPHA_ERR` without changing anything. No answer means the
ESP32 is stuck in its bootloader, and the Pi resets it with the RTS line.

### Angle to pulse

```
count = CMID + (angle / 90) * (CMAX - CMID)   for angle >= 0
count = CMID + (angle / 90) * (CMID - CMIN)   for angle < 0
```

Counts are 12-bit PCA9685 values at 50 Hz, clamped to 100..650. `CMIN`,
`CMID`, `CMAX` are per channel in the firmware and uniform per servo model
(see [robot guide 05](guides/robot/05-calibration.md)).

## Clients to Pi (WebSocket and HTTP)

The Flask server listens on port **8000** (`WEBSOCKET_PORT` in
`robot/config.py`).

### HTTP routes

| Route | What |
|---|---|
| `/` | Driving page (two virtual joysticks, modes, camera, shutdown) |
| `/classic` | Older tabbed UI (sliders, telemetry) |
| `/mapping` | Gamepad mapping, generated from `robot/pad_mapping.py` |
| `/climb` | Pose builder |
| `/skin` | Custom eye skin (color or image) |
| `/status` | Robot state as JSON (`standing`, `armed`, `mode`, `sticks`, ...) |
| `/rocky/heartbeat` | Heartbeat for the brain, returns the same JSON as below |

The camera is a separate server on port **8080**: `/` (viewer page) and
`/stream` (MJPEG, optional `?fps=N`).

### WebSocket `/ws`

Every message is a JSON object with a `cmd` field. The server pushes
telemetry to every client 10 times per second (`{"type": "telemetry", ...}`:
walking, gait, angles, feet, standing, mode, armed, pose...).

**Driving (web UI and gamepad)**

| `cmd` | Fields | Effect |
|---|---|---|
| `sticks` | `lx`, `ly`, `rx`, `ry` (-1..1) | Continuous stick stream. Interpreted by the current mode. Stops after 0.8 s without a frame. |
| `set_mode` | `mode`: `marche`, `posture`, `posture2` | Stick mode (walk, posture 1, posture 2) |
| `mode_next` | | Next mode |
| `pose_reset` | | Body pose back to zero |
| `set_gait` | `gait`: `tripod`, `tetrapod`, `metachronal`, `wave`, `ripple` | Gait |
| `toggle_stand` | | Stand up or lie down (staged, about 2 s) |
| `stand_up_theatrical`, `sit_down_theatrical` | | Slow wake-up / shutdown for videos |
| `emergency_stop` | | Disarm and relax every servo |
| `arm` | | Re-arm after an emergency stop |
| `toggle_idle_anim` | | Idle animation on or off |
| `next_skin` | | Next eye skin |
| `shutdown_pi` | | `sudo /sbin/shutdown -h now` |

**Older UI and diagnostics:** `start`, `stop`, `move` (`x`, `z`,
`rotation`), `set_speed`, `set_height`, `set_step_length`,
`set_step_height`, `set_alpha` (relays `A` to the ESP32),
`set_interp_mode` (switches to `D` frames).

**Pose builder:** `pb_enter`, `pb_exit`, `pb_nudge_pose`, `pb_nudge_joint`,
`pb_nudge_foot`, `pb_capture`, `pb_delete_keyframe`, `pb_clear_keyframes`,
`pb_export` (`name`, `loop`). See [robot guide 06](guides/robot/06-first-steps.md).

**Eye skin:** `skin_set_color` (`r`, `g`, `b`), `skin_clear_image`.

**Rocky (PC brain)**

Any command whose name starts with `rocky_` also counts as a heartbeat.
Commands marked "autonomy" are ignored unless autonomy mode is active (and
the robot allowed to move: standing, not halted).

| `cmd` | Fields | Effect |
|---|---|---|
| `rocky_heartbeat` | `id` | Heartbeat. The server replies on the same socket with `{"type": "heartbeat", "id": ..., ...status}` |
| `rocky_sticks` | `lx`, `ly`, `rx`, `ry` | Walk (autonomy, capped at 60%, walking in bursts) |
| `rocky_emote` | `name` | Emote from the whitelist `wave`, `foot_stomp`, `defensive_aggressive`, `aggressive_stance` (autonomy) |
| `curious_hold` | `pressed`, `direction` (`left`/`right`), `amount` (coxa degrees), `leg` (`R1`/`L1`), `elevation` | Raise a front leg to point (autonomy to raise, release always accepted, auto release after 10 s) |
| `rocky_look` | `tilt`, `yaw`, `roll`, `back`, `height`, `nose` | Body posture toward what Rocky looks at, feet fixed (autonomy) |
| `rocky_dance` | `style` (`hula`, `sway`, `nod`, or missing to stop), `period`, `amp` | Dance (autonomy to start, stop always accepted) |
| `rocky_tap` | `period` and `count`, or `intervals` (list of seconds) | Leg taps on a tempo or a free rhythm (autonomy) |
| `rocky_inhale` | `rise`, `fall`, `amp` | One breath before speaking (autonomy) |
| `rocky_laugh` | | Small bounces (autonomy) |
| `rocky_face` | `state`, `level`, `look`, `expr`, `beat`, `blink` | Eye state on the screen (always accepted, cosmetic) |
| `rocky_breathe` | `on` | Allow breathing at rest |

### Heartbeat

The brain sends `{"cmd": "rocky_heartbeat"}` every 0.5 s
(`HEARTBEAT_PERIOD_S` in `brain/hexapod_link.py`). The reply tells it:

| Field | Meaning |
|---|---|
| `autonomous` | Rocky has control (autonomy mode on) |
| `standing`, `mode`, `armed` | Robot state |
| `halt_seq` | Changes on every STOP (A button): Rocky drops what he was doing |
| `pad_lost_seq` | Changes when the gamepad is lost |
| `fresh_seq` | L1 + Y: start a fresh session |
| `bt_ok` | Bluetooth chip healthy (otherwise Rocky speaks through the PC) |
| `cpu_temp` | Pi CPU temperature |
| ToF fields | Status of the optional distance sensor from `tof.py` (`tof_ok`, `tof_mm`, `obstacle`); `tof_ok` is false when no sensor is fitted |

Without a heartbeat or another `rocky_*` command for 8 s, the Pi ends
autonomy mode and stops the robot.

## PC to Pi (voice)

TCP port **8091**, raw signed 16-bit mono PCM at 24 kHz, sent continuously
(silence as zeros) while Rocky runs. One connection at a time. See
`robot/rocky_audio_sink.py` and `RobotPlayer` in `brain/voice_core.py`.
