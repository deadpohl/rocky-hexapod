<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# Hexapod model (MuJoCo)

> **This is the previous body of the robot** (shorter, straight legs). It was not
> regenerated for the current one: use `sim/physics/hexapod.urdf` for that.

Full geometric/physical model of the robot, self-contained (no external
dependency besides the 2 `.obj` files in this folder). Generated from the
real robot's actual measurements/limits (`config.py`/`urdf_gen.py` in the
main repo, not needed to load this model).

## Loading the model

```python
import mujoco
model = mujoco.MjModel.from_xml_path("hexapod_mjx.urdf")
data = mujoco.MjData(model)
```

Also works directly in the standard MuJoCo viewer:

```
python -m mujoco.viewer --mjcf=hexapod_mjx.urdf
```

## Contents

- `hexapod_mjx.urdf`: the model (18 joints + free-floating base + ground plane).
- `body.obj`, `tibia.obj`: visual/collision meshes referenced by the URDF
  (coxa/femur use primitive shapes, no dedicated mesh).

## Conventions

- **Units**: meters, radians, kilograms (standard URDF/MuJoCo).
- **Joints**: 18 total, named `<LEG>_<JOINT>` with
  `LEG ∈ {L1,L2,L3,R1,R2,R3}` (L/R = left/right, 1/2/3 = front/middle/rear)
  and `JOINT ∈ {coxa,femur,tibia}`.
- **Base**: `base_floating`, a `floating` joint (6 free DoF): the robot is
  NOT fixed to the world, adjust the initial pose as needed.
- **Ground**: a flat plane is included in the model. Ground friction is NOT
  settable in plain URDF, set it in Python after loading
  (`model.geom_friction`, `model.geom_contype`/`conaffinity`) if MuJoCo's
  default behavior doesn't suit your needs. On the real robot, a very grippy
  floor was deliberately used during RL training to stop a policy from
  learning to "skate" without ever lifting its feet: not a universal
  choice, adapt it to your use case.
- **Joint limits** (`<limit lower=".." upper=".." effort=".."
  velocity="..">`): measured on the real robot,
  not generic catalog values. `effort` (1.1 N·m) and `velocity` (7.5 rad/s)
  are rough approximations of the servos, not exact specs.
- **Masses/inertias**: measured/estimated per part on the real robot
  (3D-printed parts + electronics), not default placeholder values.

## What's NOT included

No RL environment code, no trained policy, no walking pipeline (IK/gait) --
just the robot's physical description. Free to build your own
environment/reward/algorithm on top of it.
