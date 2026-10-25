<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# 05. Calibration

*Robot guide: part 2, the electronics and the robot. It works on its own, no PC needed.*

Goal: every joint of your robot matches the model in `robot/config.py`, so
the six legs move the same way and the robot stands level.

The values in `robot/config.py` (`SERVO_TRIM_DEG`, `REST_FEMUR_DEG`,
`REST_TIBIA_DEG`, `SERVO_LIMITS_DEG`) are **the author's robot**. Yours will
differ: redo every step.

## Before you start

- Stop the main program and the gamepad service: the tools open the ESP32
  serial port themselves.

  ```bash
  sudo systemctl stop hexapod-controller
  ```

- Work from `~/hexapod` with the venv: `venv/bin/python calibration/<tool>.py`.
- The robot on a stand, **legs in the air**, unless a step says otherwise.
- Ctrl+C in any tool relaxes the servos. Stop at the first sign of
  grinding or forcing.
- Most tools write their result straight into `robot/config.py`. Commit or
  back it up between steps.

## Steps, in order

1. **Check the wiring.** `diagnostics/channel_id.py` wiggles each of the
   18 indexes in turn and asks which joint moved. Fix the wiring or
   `PCA[]`/`CH[]` in the firmware until all 18 match.
2. **Check the angle scale (only with other servo models).** The firmware
   converts degrees to pulses with one scale per servo model (`CMAX - CMID`
   counts per 90 degrees). With servos other than DS3218MG and SER0066,
   measure it on one servo of each model:

   ```bash
   venv/bin/python diagnostics/diag_measure_scale.py L1 tibia
   venv/bin/python diagnostics/diag_measure_scale.py L1 femur
   ```

   then update `CMIN`/`CMAX` in the firmware and reflash
   ([guide 03](03-esp32-firmware.md)), and copy the same scale into
   `_FW_SCALE_PER_90DEG` in `robot/config.py` (the two files must agree).
3. **Mount the horns at the electrical center.** Each script centers one
   joint on all six legs and leaves the others relaxed:

   ```bash
   venv/bin/python calibration/center_coxas.py
   venv/bin/python calibration/center_femurs.py
   venv/bin/python calibration/center_tibias.py
   ```

   Fit the horns and legs as close to the reference position as the splines
   allow, and screw them.
4. **Per-servo trim.** `calibration/trim_servo.py` adjusts, leg by leg, the
   small offset left by the horn splines (`SERVO_TRIM_DEG`). No reflash
   needed.
5. **Rest pose.** `calibration/set_rest_offset.py` sets `REST_FEMUR_DEG`
   and `REST_TIBIA_DEG` (shared by the six legs) so the body sits at
   `BODY_HEIGHT_DEFAULT` with the feet flat. Watch the whole robot; aim for
   a comfortable pose with margin on both sides, not a mechanical stop.
6. **Joint limits.** `calibration/measure_joint_limits.py` pushes each joint
   slowly toward its stop and writes the absolute limits
   (`SERVO_LIMITS_DEG`). For one joint, step by step:

   ```bash
   venv/bin/python diagnostics/diag_find_limit.py <leg> <joint> <direction> [step_deg]
   ```

   Measure with the final build (feet pads, cable sleeves).
7. **Leg height against the ground.** Robot **suspended**, feet just above
   a flat surface: `calibration/calibrate_ground_level.py` corrects the
   leg-to-leg height offsets that the body weight hides once standing.
8. **Body level.** Robot **standing on the ground**, a bubble level on the
   chassis: `calibration/calibrate_body_level.py` sets
   `BODY_ROLL_TRIM_DEG` / `BODY_PITCH_TRIM_DEG`.

`calibration/calibrate_pwm_range.py` (per-servo CMIN/CMAX from the
mechanical stops) is older than the per-model scale of step 2; the firmware
comments explain why per-servo scales made the legs slip.
`calibration/calibrate_servo.py` is obsolete (direct PCA9685 access from
the Pi).

If the robot is slumped after a sudden relax,
`diagnostics/safe_start.py` straightens it gently.

## Check it works

- `python -c "import config"` in `~/hexapod` prints no limit warning
  (`config.py` checks the limits against the firmware pulse range).
- Standing on the floor, the body is level and all six feet touch the
  ground.
- On a stand, a slow tripod walk lifts every foot to the same height.
- The tests still pass on your PC: `python -m pytest -q tests`.

> **Stuck?** Give this repository's address to your favorite AI assistant and let it guide you: the code and the docs are all in here.
