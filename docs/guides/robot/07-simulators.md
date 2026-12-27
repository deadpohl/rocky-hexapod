<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# 07. Simulators

*Robot guide: part 2, the electronics and the robot. It works on its own, no PC needed.*

> These are the original simulators. To test the remote and the brain on a virtual
> robot, see [guide 08, extended simulator](08-extended-simulator.md).

Goal: try gaits, poses and emotes without the robot. Both simulators reuse
the real robot code (`robot/config.py`, `ik.py`, `gait.py`, `fk.py`), so a
change in `config.py` shows up in the simulation.

They run on any PC with Python 3 (no GPU needed). Use a separate venv from
the brain if you like.

## 3D web simulator and emote editor

1. Install the dependencies of the robot code that the simulator imports:

   ```bash
   pip install numpy
   ```

2. From the **repo root**:

   ```bash
   python sim/server.py
   ```

3. Open `http://localhost:8127` (or `http://<pc_ip>:8127` from a phone):
   the robot in 3D, gait, IK, body pose and joint limits. The browser only
   draws, every computation runs in Python.
4. Open `http://localhost:8127/emote` for the **Emote Studio**: build an
   emote keyframe by keyframe (18 angles, duration, hold, easing), preview
   it, mirror it left/right, and save it to `robot/emotes/<name>.json`.
   Copy the file to the Pi (`~/hexapod/emotes/`) to play it on the robot.

Optional, Windows only: the "play on robot" button sends the emote to the
Pi and plays it with PuTTY (`plink`/`pscp` in `C:\Program Files\PuTTY\`).
Set `HEXAPOD_SSH_PASS` (Pi password), and optionally `HEXAPOD_HOST` and
`HEXAPOD_HOSTKEY`, in the environment before starting the server. The robot
must be standing, and the gamepad service stopped (both would use the
serial port).

## Physics simulation (PyBullet)

Gravity, contacts and servo torque (the servos saturate at about 1.75 N.m in
the model). Useful to see whether a pose or a gait is stable.

1. Install [PyBullet](https://pybullet.org/) (and numpy):

   ```bash
   pip install pybullet numpy
   ```

2. Regenerate the robot model after editing `robot/config.py`:

   ```bash
   python sim/physics/urdf_gen.py
   ```

3. Run it from the repo root:

   ```bash
   python sim/physics/run_pybullet.py                       # holds the rest pose
   python sim/physics/run_pybullet.py --gait tripod --step 40 --speed 1
   python sim/physics/run_pybullet.py --pose "<18 wire angles>"
   python sim/physics/run_pybullet.py --test                # smoke test, no window
   ```

   The web simulator can also open the PyBullet window on the current pose
   or emote.

The model uses the real parts of the body (`sim/physics/meshes/`). If you
change the body, run `sim/physics/import_cad.py` after a full build of the
generator, then `urdf_gen.py`. Its masses are estimates; weigh your robot and
update them in `import_cad.py` for better results.

`sim/physics/walk_audit.py` needs no physics engine: it plays gamepad
scenarios on the real walking code and reports any foot that slides. `sim/physics/model_package/` holds a standalone model of the **previous
body** for [MuJoCo](https://mujoco.readthedocs.io/) (see its README).

## Check it works

- `http://localhost:8127` shows the robot; changing the gait animates the
  legs.
- `python sim/physics/run_pybullet.py --test` ends without error.
- The robot stands in the PyBullet window with the rest pose.

> **Stuck?** Give this repository's address to your favorite AI assistant and let it guide you: the code and the docs are all in here.
