<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# 03. ESP32 firmware

*Robot guide: part 2, the electronics and the robot. It works on its own, no PC needed.*

Goal: the ESP32 runs `firmware/esp32_hexapod/esp32_hexapod.ino` and answers
on its serial port. The protocol is described in
[protocol.md](../../protocol.md).

## Steps

1. Install the Arduino IDE (or arduino-cli) and the ESP32 board support:
   see the [Arduino-ESP32 installation guide](https://docs.espressif.com/projects/arduino-esp32/en/latest/installing.html).
2. Install the library **"Adafruit PWM Servo Driver Library"** from the
   Library Manager.
3. Open `firmware/esp32_hexapod/esp32_hexapod.ino` and check the values at
   the top before flashing:
   - `PCA[]` / `CH[]`: board and channel of each of the 18 servos, in the
     order L1, L2, L3, R1, R2, R3 x coxa, femur, tibia. Change them only if
     your wiring differs from [wiring.md](../../wiring.md#servos-via-pca9685).
   - `CMIN[]` / `CMID[]` / `CMAX[]`: the angle scale of the servos, the same on
     the 18 channels (DS3218MG: 179 / 375 / 571). If you use other servos,
     measure the scale in [guide 05](05-calibration.md) and update these
     values, and `_FW_SCALE_PER_90DEG` in `robot/config.py`.
   - `CINV[]`: `false` everywhere, leave it. The direction of each servo is
     set on the Pi (`SERVO_DIR` in `robot/config.py`), so correcting one needs
     no reflash.
4. Select your ESP32 board and port (board: **ESP32 Dev Module**), then upload.
5. Plug the ESP32 into the Pi by USB.

The firmware leaves every servo **without torque** at power-up: nothing
moves until the Pi sends a command.

## Check it works

From the Arduino serial monitor (500000 baud, newline line ending), or from
the Pi:

- At reset, the ESP32 prints `DBG:SETUP_OK`, then
  `DBG:tick_overflow=0` every 5 s (a non-zero value means the 200 Hz loop is
  late).
- Send `A 2`: the answer is `DBG:ALPHA_ERR` (that is the ping the Pi uses).
- With the robot on a stand, run the bring-up test on the Pi (after
  [guide 04](04-raspberry-pi.md), with the main program stopped):

  ```bash
  cd ~/hexapod
  venv/bin/python diagnostics/serial_test.py
  ```

  It centers all servos, sweeps the L1 coxa by +/-25 degrees, then relaxes.
  Horns not fixed yet, or legs able to hit something? Use
  `calibration/bringup.py check` instead ([guide 05](05-calibration.md)): one
  servo at a time, 10 degrees each way.

> **Stuck?** Give this repository's address to your favorite AI assistant and let it guide you: the code and the docs are all in here.
