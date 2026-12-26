<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# 08. Extended simulator

*Robot guide: part 2, the electronics and the robot. No robot needed.*

> This is the **extended** version. The original simulators (web simulator, Emote
> Studio, PyBullet) are unchanged: see [guide 07](07-simulators.md).

Goal: develop and test the remote and the brain with no robot. A virtual Rocky
runs on your computer and answers on the same ports, with the same protocol
([protocol.md](../../protocol.md)), as the real one. A 3D page shows him in a
room, films what he sees, and replaces his gamepad.

It is the real robot program: gait, IK, modes, emotes, autonomy safeguards, web
pages and gamepad mapping are imported from `robot/` unchanged. Only the
hardware is simulated.

## Which simulator?

| You want to | Use | Start |
|---|---|---|
| Tune a pose or a gait | **Extended**, leg and gait studio, or the original web simulator | `python sim/extended/run.py`, page `/sim/studio`, or `python sim/server.py` |
| Create an emote | **Extended**, emote studio, or the original Emote Studio | `python sim/extended/run.py`, page `/sim/emote-studio`, or `python sim/server.py`, page `/emote` |
| Know if a pose holds with real gravity and servos | Original, PyBullet | `python sim/physics/run_pybullet.py` |
| Test the remote, the brain, the camera, autonomy | **Extended** | `python sim/extended/run.py` |

They use different ports and can run at the same time. An emote saved in the
original Emote Studio lands in `robot/emotes/`, where the extended simulator reads it, and the other way round.

## Start it

Python 3.11 or later, on macOS, Linux or Windows. From the repo root:

```bash
python3 -m venv .venv-extended
source .venv-extended/bin/activate          # Windows: .venv-extended\Scripts\activate
pip install -r sim/extended/requirements.txt
python sim/extended/run.py
```

The 3D page opens: <http://localhost:8000/sim>. Press **Enter**: he stands up.

| Option | What |
|---|---|
| `--lan` | Reachable from your phone. Without it, only from this computer. There is no password: use it on a network you trust |
| `--tof` | Fits the optional distance sensor, which stops Rocky's forward walk |
| `--no-sound` | Does not play the voice sent to the robot |
| `--no-browser` | Does not open the 3D page |

The **Language** list switches the pages between French and English.

**Name** gives Rocky another name, `ROCKY_NAME` in `brain/settings.conf`: one word
of 2 to 20 letters, a hyphen or an apostrophe allowed inside. Empty the field to
call him Rocky again. The pages use it at once, the brain the next time it starts.
Two or three distinct syllables are recognized best.

## Drive him

| Keys (positions of a US keyboard) | What |
|---|---|
| W A S D (Z Q S D on a French keyboard) | Left stick: walk |
| Arrows | Right stick: turn |
| Enter | Stand up / lie down |
| K | Hand control over to Rocky (L1 + B), or take it back |
| Space | STOP, while Rocky is in control (A) |
| Esc | Emergency stop, then re-arm |
| U I O P, held | Body height, tilt, rotation, shift, with the stick |

The other keys are written on the buttons. A gamepad plugged into or paired
with the computer works too: press one of its buttons with the page in front.
Buttons are read by position, with the Nintendo names of `pad_mapping.py`.

**Emotes.** Pick one in the list and press **Play**. The list is the content of
`robot/emotes/`: an emote saved in one of the emote studios shows up when you come back
to the page. As on the robot, he must stand still in the neutral pose, and the
emote is played once, starting from the pose he is in.

**The remote.** The robot's own page is at <http://localhost:8000/>. From a
phone, start with `--lan` and open the address printed in the terminal. That
page has no touch joysticks: on a phone, `/sim` held sideways has them.

**The brain.** In `brain/settings.conf`, set `ROBOT_HOST=localhost`, then start
the brain with `--robot`. To leave `settings.conf` alone, start it with
`--robot ws://localhost:8000/ws --camera http://localhost:8080/stream` instead.
Press Enter so that he stands up; when the page says "Brain: ready", press K.

## Leg and gait studio

Page <http://localhost:8000/sim/studio>, link in the status panel of `/sim`. Its
Rocky is a separate model: the simulated robot only changes when you click
**Use it**. All values are in mm and degrees.

**Configurations.** A configuration is the pose Rocky stands in (feet and body
height), the settings of each gait and the gait he starts with. "Default" is
`robot/config.py`: it cannot be changed. **Save as** makes your own, to change,
rename or delete. **Use it**, or the list on `/sim`, gives one to the simulated
robot, now and the next times. He must stand still or lie down; standing, he steps
into the new pose. A pose that he cannot stand in is refused.

They are kept in `sim/extended/configurations.json`, not committed. They only
exist in the extended simulator: the real robot still uses `robot/config.py`. With
one of yours, "High steps" starts off, because it would hide the lift you chose.

**Legs.** Click a leg and pull the arrows at its foot, or use the sliders (the
green part is what the servos can do) or the exact position. Click the body to
raise or lower it: the feet stay where they are. A leg that cannot follow turns
red. Ctrl+Z (Cmd+Z on a Mac) undoes.

**Gait.** The five gaits, wave and ripple included, walking around the feet of the
"Legs" tab. For each one: the longest step and turn, with the stick pushed all the
way, and the lift; green up to the original value. The arrow on the ground can be
pulled too. "Shown here" picks what the model does, and is not saved. Dots show the
path of the feet, one per frame, red where a leg cannot follow; the time line shows
those frames in red too. Space plays or pauses, the left and right arrows go frame
by frame.

**Copy or paste angles.** The 18 angles of the pose displayed, in the format of
the serial line (`S ...`). Paste one line to get a pose, several to play them.

**Balance** is the distance between his center of mass and the edge of the area
between his feet on the ground: at 0 he tips over. The masses are estimates. The
stair step is a visual reference, like in the original simulator.

Two differences with the original: gaits play at the real cadence (it plays them
at half speed), and their swing has the outward excursion that the robot adds
(`GAIT_RADIAL_AMPLITUDE_MM`).

## Emote studio

Page <http://localhost:8000/sim/emote-studio>, link in the status panel of `/sim`.
An emote is a series of poses. The studio shows the exact motion of the robot: it
uses his own player (`emote_core.py`).

**Poses.** The thumbnails at the bottom. **+ Pose** adds one after the selected
one, the same as what you see; **+ Standing** adds the standing pose. Drag a
thumbnail, or use the two arrows, to change the order. When the player is stopped
between two poses, **+ Pose** makes one from there, without changing the timing.
Under the thumbnails, for the selected pose: the time to get there, the time he
holds it, how the move starts and ends, and whether the feet that change place
rise instead of scraping the ground.

**Changing a pose.** Click a leg and pull its arrows, or click the body to move or
tilt it: the feet on the ground stay in place, the raised ones follow the body.
Symmetry copies a leg to the other side, or a whole side, or swaps both. A leg, or
everything, can be taken from another pose. In the 3D view, the pose before shows
in blue and the pose after in orange. Ctrl+Z (Cmd+Z on a Mac) undoes, with Shift
it redoes.

**Try it** plays the emote, even if it is not saved, on the simulated Rocky, and
shows him live. He stands up first if he is lying down.

**Files.** The six original emotes cannot be changed: **Save as** makes a copy.
Yours are in `robot/emotes/`, so the original Emote Studio, the simulation and the
robot can play them (copy the file to the robot). Names have only letters, digits,
`_` and `-`; other characters are replaced.

Good to know:

- The first pose is always the standing pose. The robot shifts every emote so that
  its first pose falls on the pose he is in (`_freeze_static_legs` in
  `robot/main.py`), and the studio shows the result. So `curious_touch`, recorded
  from a raised leg, shows the leg pushing on the ground.
- The body rests on its feet as in the simulation, without inertia. The studio says
  when he tips over, when feet come off the ground by themselves, when an angle is
  beyond the limits, and when a move is faster than the servos (375 degrees/s
  without load, from the data sheet).
- A loop is played once each time, as on the robot.

## What he sees

The 3D page makes the images of the robot's camera (port 8080). **Keep it
open**: without it, clients get a waiting image.

- **Camera: 3D room**: the room, filmed from the camera window of the body.
- **Camera: Webcam**: your webcam instead, to test faces and gestures.
- **In the room**: a figure, or you (your webcam on a panel in the room: he can
  look for you and come to you). Double-click the floor to move the person.

The webcam only works on `localhost`: a browser rule.

The brain may share the GPU with this page, so the page draws only when something
changes: 30 pictures per second at most, 10 for the camera. A webcam shown in the
room, or an open studio, draws all the time: close them to measure the brain.

## What is simulated, and what is not

| Real | Simulated |
|---|---|
| Everything in `robot/` that computes | ESP32: same text frames, same 200 Hz smoothing as the firmware |
| Web server, WebSocket, heartbeat, telemetry | Servos: exact, limited to 375 degrees/s, infinitely strong |
| Eye skins (`robot/display/`) | Round screen, camera, speaker, distance sensor, gamepad |

- **It is not a physics engine.** The body rests on the feet that carry it and
  tips over when it is out of balance, but there is no inertia and no servo
  torque: a pose that holds here can be too heavy for the real servos. Use
  `sim/physics/run_pybullet.py` for that ([guide 07](07-simulators.md)).
- "Foot slip" shows how much the feet on the ground slide. A few mm/s is normal.
- Walls, furniture and the person stop the body, not the legs.
- The lens has the brain's field of view (113 degrees) but no distortion.
- "Shut down the Pi" is ignored: it would turn your computer off.
- An emote saved from the pose builder goes to `robot/emotes/`, as on the robot.

## If something is wrong

- **Port not available**: another program uses 8000, 8080 or 8091. The message
  gives the command that finds it. `--port`, `--camera-port` and `--audio-port`
  change them, but the remote and the brain expect the standard ones.
- **The phone does not connect**: use `--lan`, the same wifi, and allow Python
  to accept incoming connections when macOS asks.
- **The page is black or slow**: it needs WebGL 2 (hardware acceleration on).

Tests: `python -m pytest tests/test_sim_extended.py tests/test_sim_studio.py tests/test_sim_configurations.py tests/test_sim_emotes.py tests/test_sim_pages.py`.
