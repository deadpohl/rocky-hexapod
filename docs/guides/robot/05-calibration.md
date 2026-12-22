<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# 05. Calibration

*Robot guide: part 2, the electronics and the robot. It works on its own, no PC needed.*

Goal: every joint of your robot matches the model in `robot/config.py`, so
the six legs move the same way and the robot stands level.

`robot/config.py` ships with neutral values: every trim at 0, the same joint
limits on the six legs, and the directions of a robot assembled like the
author's. The horns never land exactly on the center, so **do every step** on
your robot.

All angles start from one **reference pose**, the one you mount the horns in:
coxa in line with its hip, femur horizontal, tibia blade square to the femur.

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

1. **Check every servo, horns not fixed.** One servo at a time makes +10 then
   -10 degrees; Enter for the next one, `n` if it does not answer or if
   another one moves (fix the wiring, or `PCA[]`/`CH[]` in the firmware):

   ```bash
   venv/bin/python calibration/bringup.py check
   ```

2. **Angle scale (only with other servos than the DS3218MG).** Measure it on
   one servo, then update `CMIN`/`CMAX` in the firmware, reflash
   ([guide 03](03-esp32-firmware.md)), and copy the same scale into
   `_FW_SCALE_PER_90DEG` in `robot/config.py` (the two files must agree):

   ```bash
   venv/bin/python diagnostics/diag_measure_scale.py L1 tibia
   ```

3. **Mount the horns at the electrical center.** The servos hold their center
   while you fit the horns, as close to the reference pose as the splines
   allow, and screw them:

   ```bash
   venv/bin/python calibration/bringup.py center --joint coxa    # then femur, then tibia
   ```

4. **Directions.** Each joint moves by +10 degrees and the script says what
   you should see (coxa: left legs toward the rear, right legs toward the
   front; femur: the knee goes up; tibia: the foot comes closer to the body).
   Wrong ones are fixed in `SERVO_DIR` if you agree:

   ```bash
   venv/bin/python calibration/bringup.py directions
   ```

5. **Per-servo trim.** `calibration/trim_servo.py` removes the small offset
   left by the horn splines (`SERVO_TRIM_DEG`), joint by joint, the leg being
   held in the reference pose. A square and a level help a lot.
6. **Joint limits.** Each joint goes slowly toward its limits; Enter while it
   moves = stop and go back. One leg is enough, the parts are the same. If
   nothing touched, the limits of the six legs are written with your trims
   (`SERVO_LIMITS_DEG`):

   ```bash
   venv/bin/python calibration/bringup.py limits
   venv/bin/python calibration/bringup.py limits --joint femur --manual   # you choose the limit
   ```

   Measure with the final build (foot caps, cables).
7. **Stand up.** Slowly, one step per Enter: first on the stand, then on the
   ground. Ctrl+C releases everything (on the ground, the body drops):

   ```bash
   venv/bin/python calibration/bringup.py stand
   ```

8. **Leg height against the ground (only if a foot floats).** Robot
   **suspended**, feet just above a flat surface:
   `calibration/calibrate_ground_level.py`.
9. **Body level.** Robot **standing on the ground**, a bubble level on the
   body: `calibration/calibrate_body_level.py` sets
   `BODY_ROLL_TRIM_DEG` / `BODY_PITCH_TRIM_DEG`.

There is no rest pose to set: it is computed from the leg lengths,
`BODY_HEIGHT_DEFAULT` and `REST_REACH` (how far the feet stand from the hips).

Try `bringup.py --mock <command>` first if you want to see what a step asks
without moving anything. The other scripts of `calibration/` are older tools:
`center_*.py`, `measure_joint_limits.py` and `calibrate_pwm_range.py` still run
but you do not need them, `set_rest_offset.py` and `calibrate_servo.py` are
obsolete.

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
