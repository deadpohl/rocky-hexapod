<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# 04. Raspberry Pi

*Robot guide: part 2, the electronics and the robot. It works on its own, no PC needed.*

Goal: the Pi runs the robot code from `/home/pi/hexapod`, with the eye
screen, the camera stream and the Bluetooth gamepad (and optionally the
speaker). The
systemd services expect the user `pi` and that folder.

## Steps

1. **Flash Raspberry Pi OS** with Raspberry Pi Imager, on a microSD card
   of 32 GB or more, with wifi, SSH, the user `pi` and a host name
   preconfigured (see the
   [Raspberry Pi getting started guide](https://www.raspberrypi.com/documentation/computers/getting-started.html)).
   The author runs **Raspberry Pi OS Lite (64-bit)** (Debian 13 "trixie",
   Python 3.13) on a Pi 3B+. `setup.sh` expects a recent image
   (`/boot/firmware/config.txt`, NetworkManager).
2. **Get the code** and put the `robot/` folder at `/home/pi/hexapod`:

   ```bash
   git clone https://github.com/deadpohl/rocky-hexapod.git ~/rocky-hexapod
   ln -s ~/rocky-hexapod/robot ~/hexapod
   ```

   (Copying `robot/` there works too; a link lets `git pull` update it.)
3. **Local settings:**

   ```bash
   cd ~/hexapod
   cp settings.example.conf settings.conf
   nano settings.conf
   ```

   - `GAMEPAD_MAC`, `SPEAKER_MAC`: Bluetooth addresses (fill them after
     pairing, step 6). Leave `SPEAKER_MAC` empty if the voice plays on the
     PC.
   - `HOTSPOT_SSID`, `HOTSPOT_PASSWORD`: rescue hotspot started when no
     known wifi is found at boot. No password, no hotspot.

   `settings.conf` is ignored by git.
4. **Run the setup script** from `~/hexapod`:

   ```bash
   ./setup.sh
   sudo reboot
   ```

   It installs the apt packages, creates the Python venv (`venv/`) from
   `requirements.txt`, enables SPI (screen) and the `gpio-shutdown` overlay,
   loads the gamepad kernel modules, routes ALSA to the speaker through
   bluez-alsa, installs and enables the systemd services (listed below) and
   the shutdown sudoers rule, and creates the hotspot profile. It is safe
   to run again.
5. **Camera.** The author's IMX219-120 needs, in
   `/boot/firmware/config.txt`: `camera_auto_detect=0` and
   `dtoverlay=imx219`, then a reboot. Official cameras are auto-detected.
6. **Pair the gamepad** with `bluetoothctl` (`scan on`, `pair`, `trust`,
   `connect`; see the
   [bluetoothctl manual](https://manpages.debian.org/bluetoothctl)). Put the
   gamepad (8BitDo Ultimate 2C) in Switch mode, and write its address in
   `settings.conf`. The speaker is optional: the voice can play on the PC
   (`--voice-out pc`, [brain guide 02](../brain/02-talking-with-rocky.md)). To use a
   speaker on the Pi, pair it the same way, write its address in
   `settings.conf` and run `./setup.sh` again so the ALSA route uses it.
   Expect Bluetooth instabilities when both share the Pi's chip (see the
   README).
7. **The `hexapod` command.** I start the robot program by hand over SSH,
   with a shell alias in `~/.bashrc` (a systemd service would work too,
   but see "The main program" below):

   ```bash
   echo "alias hexapod='cd ~/hexapod && venv/bin/python main_serial.py'" >> ~/.bashrc
   ```

8. **Wifi backup (optional).** `hexapod-wifi-restore.service` restores your
   home wifi profile if it disappears. Create its backup once (it holds the
   wifi password in clear text and is ignored by git):

   ```bash
   mkdir -p ~/hexapod/wifi_backup
   sudo cp /etc/NetworkManager/system-connections/<YourWifi>.nmconnection ~/hexapod/wifi_backup/
   ```

## Services

| Service | What | Python |
|---|---|---|
| `hexapod-display` | Eye screen (`display/display_main.py eye 60`) | system |
| `hexapod-camera` | MJPEG stream on port 8080 | system (picamera2) |
| `hexapod-controller` | Gamepad walking with `controller_walk.py` | venv |
| `hexapod-rocky-audio` | Plays Rocky's voice from the PC on the Pi's speaker (port 8091) | system |
| `hexapod-bt-watchdog` | Power-cycles the Bluetooth chip when it crashes | system, root |
| `hexapod-jbl-reconnect.timer` | Reconnects the speaker every 60 s | |
| `wifi-fallback` | Rescue hotspot when no known wifi | |
| `hexapod-wifi-restore` | Restores the wifi profile from `wifi_backup/` | |

Logs: `journalctl -u <service> -f`.

## The main program

The full robot program is **`main_serial.py`**: gait and IK, web UI on
port 8000, gamepad bridge (postures, emotes, autonomy), Rocky's
commands. The `hexapod-controller` service enabled by `setup.sh` runs
`controller_walk.py`, a simpler gamepad-only script (stand up / sit down and
walk). Both use the ESP32 serial port, so **only one can run at a time**:

```bash
sudo systemctl stop hexapod-controller      # or disable it for good
hexapod                                     # the alias from step 7
```

(or `cd ~/hexapod && venv/bin/python main_serial.py`).
`main_serial.py --mock` runs without the ESP32 (nothing is sent).

Day to day the author starts it by hand over SSH with that alias. If you
prefer a service, copy `systemd/hexapod-controller.service`, point its
`ExecStart` to `main_serial.py` and enable it instead of the original one.

## Check it works

- The eye appears on the round screen a few seconds after boot (even
  without wifi).
- `http://<pi>:8080/` shows the camera.
- With `main_serial.py` running, `http://<pi>:8000/` shows the driving page
  and `http://<pi>:8000/status` returns JSON.
- The console of `main_serial.py` shows `[OK] ESP32 serial link on
  /dev/ttyUSB0 @ 500000` (or ttyACM0) and finds the gamepad.
- `systemctl status hexapod-rocky-audio` shows `waiting for Rocky on port
  8091` in its log.

> **Stuck?** Give this repository's address to your favorite AI assistant and let it guide you: the code and the docs are all in here.
