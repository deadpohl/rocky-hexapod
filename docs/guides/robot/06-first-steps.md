<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# 06. First steps

*Robot guide: part 2, the electronics and the robot. It works on its own, no PC needed.*

Goal: stand the robot up, walk it with the gamepad and the web page, play
emotes and build your own poses.

Start `main_serial.py` on the Pi (the `hexapod` alias of
[guide 04](04-raspberry-pi.md)). For
the very first walk, keep the robot on a stand, then on a flat floor with
space around it.

## Gamepad (8BitDo Ultimate 2C, Switch mode)

The whole mapping is one table, `robot/pad_mapping.py`. A button alone drives
the robot, **L1 + a button** starts something, **-** stops whatever is going
on. Another gamepad? The console prints the code of every unknown button.

| Control | Action |
|---|---|
| Left stick click | Stand up / lie down |
| Left stick | Walk: forward/back and strafe (speed follows the stick) |
| Right stick | Turn |
| Right stick click, held | Turbo (tripod gait), for a few steps only |
| D-pad left / up / right | Gait: tripod / tetrapod / metachronal |
| L1 held | Left stick sets the body height |
| L2 held | Left stick tilts the body (roll, pitch) |
| R1 held | Right stick turns the body on its feet (yaw) |
| R2 held | Right stick moves the body (translation) |
| X held | Obstacle crossing: slower, body higher, feet lifted much higher |
| Y held | "Curious" gesture: a front leg raised while held |
| A | Emote `defensive_aggressive` |
| B | Emote `foot_stomp` |
| + | Reset the body pose |
| Square button | Eye screen on / off |
| - | Stop whatever is going on, take control back from Rocky |
| L1 + D-pad down | High steps for rough ground, on / off |
| L1 + B | Hand control to Rocky (autonomy, needs the optional brain: [brain guide 02](../brain/02-talking-with-rocky.md)) |
| L1 + Y | Same, Rocky starts a fresh session |

While Rocky is in control: **A** stops him but he keeps control, **X** makes
him describe what he sees, the sticks move him, any other button takes control
back.

The step height and the turbo are tuned for a flat floor. Keep the turbo
short: it heats the servos.

Gamepad lost while Rocky drives: the robot stops and lies down.

The page `http://<pi>:8000/mapping` shows the mapping that is really running.

## Web pages (port 8000)

| Page | What |
|---|---|
| `/` | Driving page for a phone in landscape: two virtual joysticks, camera in the background, stand, emergency stop (ESTOP) and re-arm (ARM), mode, pose reset, gaits, speed and height sliders, next eye skin, video recording, theatrical wake-up and shutdown, Pi shutdown |
| `/classic` | Older UI with sliders and telemetry |
| `/climb` | Pose builder (below) |
| `/skin` | Custom eye: a solid color or your own image (resized to 240x240) |
| `/status` | Robot state as JSON |

The camera alone: `http://<pi>:8080/`.

**ESTOP** relaxes every servo at once: the robot falls on its belly. Press
**ARM**, then stand up again.

## Emotes

Emotes are JSON keyframe files in `robot/emotes/`: `wave`,
`foot_stomp`, `defensive_aggressive`, `aggressive_stance`, `pee`,
`curious_touch`. They only play when the robot is standing still in its
neutral pose.

- From the gamepad: A, B (table above). To put another one on a button, add a
  line such as `"L1+A": "emote:wave"` in `robot/pad_mapping.py`.
- From the command line (main program stopped):

  ```bash
  venv/bin/python emote_player.py emotes/wave.json
  venv/bin/python emote_player.py emotes/wave.json --mock   # timing only
  ```

- Create or edit them in the browser editor with a 3D preview
  ([guide 07](07-simulators.md)). Every frame is clamped to the joint
  limits before it reaches the servos.

## Pose builder

`http://<pi>:8000/climb` moves the real robot joint by joint, foot by foot,
or the whole body with the feet fixed, to build a sequence by hand (for
example a climbing move).

1. Robot standing. Open `/climb` and enter the pose builder.
2. Nudge the body, a joint or a foot until the pose looks right.
3. Capture a keyframe (duration, hold, easing, foot lift). Repeat.
4. Export with a name: it is saved as `robot/emotes/<name>.json`, playable
   like any emote.

Closing the page exits the pose builder.

## Check it works

- Left stick click: the robot stands up in stages (about 2 s) and holds.
- Pushing the left stick walks it; releasing it stops within half a second.
- Each D-pad direction changes the gait (shown on the driving page).
- B plays the foot stomp, then the robot goes back to rest.
- ESTOP on the web page relaxes it; ARM and stand up bring it back.

> **Stuck?** Give this repository's address to your favorite AI assistant and let it guide you: the code and the docs are all in here.
