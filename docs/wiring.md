<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# Wiring

Pin numbers below come from the code (`firmware/esp32_hexapod/esp32_hexapod.ino`,
`robot/display/gc9a01.py`, `robot/setup.sh`). "Pin" means the physical pin
of the Raspberry Pi 40-pin header, "GPIO" the BCM number. Check every module
against its own silkscreen: pin order differs between boards.

Everything on this page belongs to **part 2, the electronics and the robot**. Part 3, the AI brain,
has no wiring: the PC talks to the robot over wifi ([protocol.md](protocol.md)).

## Overview

```mermaid
flowchart LR
    BAT[3S LiPo] --> SW[Main switch]
    SW --> BUCK[XL4016 buck<br/>6 V]
    BUCK -- "V+ servo rail, one feed each" --> PCA0[PCA9685 0x40<br/>L1 L2 L3]
    BUCK -- "V+ servo rail, one feed each" --> PCA1[PCA9685 0x41<br/>R1 R2 R3]
    BANK[USB power bank] -- "USB 5 V" --> PI[Raspberry Pi 3B+]
    PI -- USB --> ESP[ESP32]
    ESP -- "I2C SDA 21 / SCL 22" --> PCA0
    ESP -- "I2C" --> PCA1
    PCA0 --> S0[9 servos, left]
    PCA1 --> S1[9 servos, right]
    PI -- SPI0 --> EYE[GC9A01 screen]
    PI -- CSI --> CAM[IMX219 camera]
    PI -. Bluetooth .-> PAD[Gamepad]
    PI -. Bluetooth .-> SPK[Speaker]
```

## Power

> **Warning.** 18 high-torque servos draw a lot of current, especially when
> they stall. Keep the servo rail **separate** from the logic supplies:
> servos on the 6 V buck converter, the Pi on its own USB power bank. All
> grounds (battery, buck, Pi, ESP32, PCA9685) must be **common**, or the PWM
> signals have no reference. Use wire gauges and a switch rated for the
> servo current, and never leave a LiPo charging unattended. **Put a fuse on
> the battery lead.** The author's robot has none, which is a risk you
> should not copy.

| From | To | Notes |
|---|---|---|
| 3S LiPo (XT60) | Main switch | Add a fuse here (recommended, not fitted on the author's robot) |
| Switch | XL4016 input | The XL4016 (12 A module) is the only regulator of the servo rail |
| XL4016 output (6 V) | PCA9685 `V+` terminal blocks | Servo power only. The output is split in two: one feed to each PCA9685 |
| Small USB power bank | Pi USB power input | The Pi is not powered from the LiPo (not ideal, see the [roadmap](../ROADMAP.md)) |
| Pi USB | ESP32 USB | Powers the ESP32 and carries the serial link |
| ESP32 3.3 V and GND | PCA9685 `VCC` and `GND` (logic) | The PCA9685 logic runs on the ESP32 3.3 V |

Undervoltage on the Pi makes the ESP32 USB port disappear (the code
reconnects, but the robot stops meanwhile). In the author's tests, the buck
voltage collapsed when the servos were driven near stall (see the comment on
`GAIT_FREQUENCIES` in `robot/config.py`).

## Servos via PCA9685

The ESP32 is the only I2C master of the PCA9685 boards (I2C at 400 kHz,
default ESP32 pins).

| ESP32 | PCA9685 (both boards) |
|---|---|
| GPIO21 (SDA) | SDA |
| GPIO22 (SCL) | SCL |
| 3.3 V | VCC |
| GND | GND |

Address: board 1 at 0x40 (no address jumper), board 2 at 0x41 (A0 bridged).

Channel map (`PCA[]` and `CH[]` in the firmware; `SERVO_MAP` in
`robot/config.py` is a copy used only by legacy scripts):

| Leg | Board | Coxa | Femur | Tibia |
|---|---|---|---|---|
| L1 (front left) | 0x40 | CH 0 | CH 1 | CH 2 |
| L2 (middle left) | 0x40 | CH 4 | CH 5 | CH 6 |
| L3 (rear left) | 0x40 | CH 8 | CH 9 | CH 10 |
| R1 (front right) | 0x41 | CH 0 | CH 1 | CH 2 |
| R2 (middle right) | 0x41 | CH 4 | CH 5 | CH 6 |
| R3 (rear right) | 0x41 | CH 8 | CH 9 | CH 10 |

Channels 3, 7, 11 to 15 stay free. If your wiring differs, edit `PCA[]` and
`CH[]` in the firmware and reflash; `robot/diagnostics/channel_id.py` shows
which joint really moves for each index.

## ESP32 to Pi

One USB cable. The Pi sees the ESP32 as `/dev/ttyUSB*` or `/dev/ttyACM*`
(500000 baud). The RTS line is used to reset the ESP32 when it does not
answer. No GPIO used on the Pi side.

## GC9A01 screen

4-wire SPI on SPI0 (enabled by `setup.sh`), write only.

| GC9A01 | Pi GPIO | Pi pin |
|---|---|---|
| VCC | 3.3 V | 1 or 17 |
| GND | GND | any GND |
| SCL / SCLK | GPIO11 (SCLK) | 23 |
| SDA / MOSI | GPIO10 (MOSI) | 19 |
| CS | GPIO8 (CE0) | 24 |
| DC | GPIO25 | 22 |
| RST | GPIO27 | 13 |
| BL (backlight) | GPIO18 | 12 |

The screen is powered from 3.3 V (check that your module accepts it).

## Camera

Waveshare IMX219-120 on the CSI port (ribbon cable). No GPIO used. The
author's camera is not auto-detected; in `/boot/firmware/config.txt`:

```
camera_auto_detect=0
dtoverlay=imx219
```

With an official camera, keep `camera_auto_detect=1` and drop the overlay.

## Raspberry Pi header summary

Only the screen uses the header (plus the optional shutdown button). Pins
not listed in use are free.

| Pin | Function | Use | Pin | Function | Use |
|---|---|---|---|---|---|
| 1 | 3.3 V | screen VCC | 2 | 5 V | free |
| 3 | GPIO2 SDA | free | 4 | 5 V | free |
| 5 | GPIO3 SCL | optional shutdown button (to GND) | 6 | GND | free |
| 7 | GPIO4 | free | 8 | GPIO14 | free |
| 9 | GND | screen GND | 10 | GPIO15 | free |
| 11 | GPIO17 | free | 12 | GPIO18 | screen backlight |
| 13 | GPIO27 | screen reset | 14 | GND | free |
| 15 | GPIO22 | free | 16 | GPIO23 | free |
| 17 | 3.3 V | free (alternate screen VCC) | 18 | GPIO24 | free |
| 19 | GPIO10 MOSI | screen | 20 | GND | free |
| 21 | GPIO9 MISO | free | 22 | GPIO25 | screen DC |
| 23 | GPIO11 SCLK | screen | 24 | GPIO8 CE0 | screen CS |
| 25 | GND | free | 26 | GPIO7 | free |
| 27 | ID_SD | reserved | 28 | ID_SC | reserved |

## Optional shutdown button

`setup.sh` enables `dtoverlay=gpio-shutdown`: a push button between GPIO3
(pin 5) and GND (pin 6) then shuts the Pi down cleanly, and wakes it from
the halted state. **No button is fitted on the author's robot**; the web
page and `sudo shutdown -h now` do the same job. GPIO3 is also the I2C
clock, so do not share it with an I2C device.

## Bluetooth gamepad and speaker

No wires, but a hardware limit: the Pi 3B+ Bluetooth chip crashed after a
few minutes of continuous audio to the speaker with the gamepad connected.
So:

- The **gamepad** uses the Pi's onboard Bluetooth chip.
- The **speaker** is usually paired with the PC instead
  (`--voice-out pc`, see [brain guide 02](guides/brain/02-talking-with-rocky.md)).
  If you want the voice on the robot, pair the speaker with the Pi and
  expect the instabilities described in the README; `robot/bt_watchdog.py`
  recovers the chip when it crashes.

Pairing is manual with `bluetoothctl` (see
[robot guide 04](guides/robot/04-raspberry-pi.md)). Put the addresses in
`robot/settings.conf` (`GAMEPAD_MAC`, `SPEAKER_MAC`).
