<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# 02. Electronics

*Robot guide: part 2, the electronics and the robot. It works on its own, no PC needed.*

Goal: everything wired, power checked **before** any servo or board is
connected. Full pin tables and diagrams: [wiring.md](../../wiring.md).

## Steps

1. **Set the buck converter first.** Connect the XL4016 to the battery
   with nothing on its output, and adjust it to **6 V** with a multimeter.
2. **Power.** Wire battery (XT60), switch and buck converter (servo
   rail). **Add a fuse on the battery lead**: the author's robot has none,
   which you should not copy. The Pi is not wired to the battery: it runs on
   its own small USB power bank (plugged into its USB power input). Join
   every ground of the robot side (battery, buck, PCA9685, ESP32). Insulate
   everything that carries battery voltage. A LiPo voltage alarm (BX100)
   on the balance connector is recommended.
3. **PCA9685 boards.** Bridge **A0** on the second board (address 0x41).
   Connect both boards to the ESP32: SDA to GPIO21, SCL to GPIO22, VCC to
   3.3 V, GND to GND. Bring the 6 V servo rail to the `V+` terminal blocks: split the buck
   output in two, one feed to each board.
4. **Servos.** Use good ones (DS3218MG, as in the
   [hardware list](../../hardware.md)). MG996R and other budget servos jitter,
   are imprecise and burn out: they will not hold the calibration or the gait
   and you would pay twice. Plug them in following the channel map:
   left legs on 0x40, right legs on 0x41, channels 0-2 (leg 1), 4-6
   (leg 2), 8-10 (leg 3), in the order coxa, femur, tibia. Mind the
   connector orientation (ground wire to the GND row).
5. **ESP32 to Pi:** one USB cable.
6. **Screen (GC9A01):** SCLK GPIO11, MOSI GPIO10, CS GPIO8, DC GPIO25,
   RST GPIO27, BL GPIO18, 3.3 V and GND (the screen runs on 3.3 V).
7. **Camera:** ribbon cable into the CSI port (Pi powered off).
8. Optional: a push button between GPIO3 (pin 5) and GND for a clean
   shutdown ([wiring.md](../../wiring.md#optional-shutdown-button)).

> **Safety.** Servos at 6 V on a 3S LiPo can pinch hard and draw high
> currents. Keep the robot on a stand (legs in the air) for every first
> power-up, and keep a hand near the switch.

## Check it works

- Buck output reads 6 V under no load, and the servo rail does not drop
  below it when a few servos move (check again after
  [guide 03](03-esp32-firmware.md)).
- With the power bank plugged in, the Pi boots and powers the ESP32 by USB.
  With the battery connected and the switch on, the PCA9685 boards are
  powered. No component gets warm at rest.
- Ground continuity between battery minus, buck, ESP32 and both PCA9685
  (the Pi shares it through the ESP32 USB cable).

> **Stuck?** Give this repository's address to your favorite AI assistant and let it guide you: the code and the docs are all in here.
