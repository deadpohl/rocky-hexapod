#!/bin/bash
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# setup.sh -- provisions a freshly flashed Raspberry Pi for the hexapod.
#
# Before running this script:
#   1. Flash Raspberry Pi OS with Raspberry Pi Imager (advanced settings:
#      wifi + SSH + hostname preconfigured, so no screen is needed).
#   2. Copy the robot/ folder of this repo to /home/pi/hexapod/ on the Pi
#      (scp, or pscp from Windows).
#   3. Optional: copy settings.example.conf to settings.conf and fill it in
#      (speaker, gamepad, rescue hotspot).
#   4. Run this script FROM /home/pi/hexapod/: ./setup.sh
#
# Idempotent: safe to run again if a step failed or after a partial update.
# Does not reboot by itself (SPI + gpio-shutdown are only active after a
# manual reboot, shown at the end of the script).
#
# Not covered here (done separately, from the PC): flashing the ESP32
# firmware (firmware/esp32_hexapod/, with the Arduino IDE or arduino-cli).

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR"
SPEAKER_MAC=""
HOTSPOT_SSID="Hexapod-Atelier"
HOTSPOT_PASSWORD=""
[ -f "$REPO_DIR/settings.conf" ] && . "$REPO_DIR/settings.conf"
export DEBIAN_FRONTEND=noninteractive

# Keeps sudo authenticated for the whole script (one password to type, no
# NOPASSWD configured on the Pi).
sudo -v

echo "== [1/9] apt packages =="
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
    python3 python3-venv python3-pip python3-dev git \
    python3-spidev python3-lgpio python3-numpy python3-pil python3-picamera2 \
    bluez-alsa-utils ffmpeg

echo "== [2/9] User pi groups (spi, gpio) =="
sudo usermod -aG spi,gpio pi

echo "== [3/9] venv + Python dependencies (servo/gait/web control) =="
# Deliberately WITHOUT --system-site-packages: the venv is for the
# servo/gait/web code. The GC9A01 screen runs separately with the system
# python3 (its libraries lack the headers pip would need).
[ -d venv ] || python3 -m venv venv
venv/bin/pip install --upgrade pip
venv/bin/pip install -r requirements.txt

echo "== [4/9] SPI (GC9A01 screen) + shutdown button GPIO3->GND =="
CONFIG_TXT=/boot/firmware/config.txt
sudo sed -i 's/^#dtparam=spi=on/dtparam=spi=on/' "$CONFIG_TXT"
grep -qxF 'dtparam=spi=on' "$CONFIG_TXT" || echo 'dtparam=spi=on' | sudo tee -a "$CONFIG_TXT" > /dev/null
grep -qxF 'dtoverlay=gpio-shutdown' "$CONFIG_TXT" || echo 'dtoverlay=gpio-shutdown' | sudo tee -a "$CONFIG_TXT" > /dev/null

echo "== [5/9] spidev buffer size (persistent) =="
echo 'options spidev bufsiz=65536' | sudo tee /etc/modprobe.d/spidev.conf > /dev/null

echo "== [6/9] Bluetooth gamepad (kernel modules + HID pairing fix) =="
sudo apt-get install -y --no-install-recommends rfkill
sudo rfkill unblock bluetooth   # soft-blocked by default on a fresh image
printf 'hid_nintendo\njoydev\nhidp\n' | sudo tee /etc/modules-load.d/hexapod-controller.conf > /dev/null
sudo modprobe hid_nintendo; sudo modprobe joydev; sudo modprobe hidp
BT_CONF=/etc/bluetooth/input.conf
if grep -q '^ClassicBondedOnly=false' "$BT_CONF" 2>/dev/null; then
    echo "  (ClassicBondedOnly already false)"
else
    sudo sed -i 's/^#\?ClassicBondedOnly=.*/ClassicBondedOnly=false/' "$BT_CONF"
    grep -q '^ClassicBondedOnly=false' "$BT_CONF" || echo 'ClassicBondedOnly=false' | sudo tee -a "$BT_CONF" > /dev/null
    sudo systemctl restart bluetooth
fi
# Otherwise bluez rejects the HID ("Rejected connection from !bonded device"):
# Paired but not Bonded. Without this fix, the 8BitDo gamepad (Switch/Pro
# Controller mode) never creates its input event. The pairing itself
# (bluetoothctl scan/pair/trust/connect) stays manual.

echo "== [7/9] Bluetooth sound (bluez-alsa to the JBL Go 3 speaker) =="
# bluez-alsa-utils is installed at step [1/9]; here only the default ALSA
# routing to bluealsa. NOT PipeWire (on purpose, lighter for this headless Pi
# dedicated to the robot).
ASOUND_CONF=/etc/asound.conf
if [ -z "$SPEAKER_MAC" ]; then
    echo "  (SPEAKER_MAC not set in settings.conf, skipped)"
elif [ -f "$ASOUND_CONF" ] && grep -q 'bluealsa' "$ASOUND_CONF"; then
    echo "  ($ASOUND_CONF already routed to bluealsa, skipped)"
else
    cat <<EOF | sudo tee "$ASOUND_CONF" > /dev/null
pcm.!default {
    type plug
    slave.pcm {
        type bluealsa
        device "$SPEAKER_MAC"
        profile "a2dp"
    }
}
ctl.!default {
    type bluealsa
}
EOF
fi
# Pairing the speaker itself (bluetoothctl scan/pair/trust) stays MANUAL,
# like the gamepad above: the speaker's Bluetooth button has to be pressed at
# the right time. Once paired and trusted, hexapod-jbl-reconnect.timer
# (installed below) reconnects it at every boot of the Pi and whenever the
# link drops, EXCEPT when the speaker turns itself off after inactivity: then
# its physical button must be pressed again (see jbl_reconnect.sh).

echo "== [8/9] systemd services (eye display, camera, gamepad control at boot, wifi fallback, speaker reconnect, Rocky audio, Bluetooth watchdog) =="
chmod +x "$REPO_DIR/wifi_fallback.sh" "$REPO_DIR/wifi_restore_if_missing.sh" "$REPO_DIR/jbl_reconnect.sh"
sudo cp "$REPO_DIR/systemd/hexapod-display.service" /etc/systemd/system/
sudo cp "$REPO_DIR/systemd/hexapod-controller.service" /etc/systemd/system/
sudo cp "$REPO_DIR/systemd/wifi-fallback.service" /etc/systemd/system/
sudo cp "$REPO_DIR/systemd/hexapod-camera.service" /etc/systemd/system/
sudo cp "$REPO_DIR/systemd/hexapod-wifi-restore.service" /etc/systemd/system/
sudo cp "$REPO_DIR/systemd/hexapod-jbl-reconnect.service" /etc/systemd/system/
sudo cp "$REPO_DIR/systemd/hexapod-jbl-reconnect.timer" /etc/systemd/system/
sudo cp "$REPO_DIR/systemd/hexapod-rocky-audio.service" /etc/systemd/system/
sudo cp "$REPO_DIR/systemd/hexapod-bt-watchdog.service" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable hexapod-display.service hexapod-controller.service wifi-fallback.service hexapod-camera.service hexapod-wifi-restore.service hexapod-jbl-reconnect.timer hexapod-rocky-audio.service hexapod-bt-watchdog.service
# hexapod-wifi-restore.service restores the home wifi profile from
# $REPO_DIR/wifi_backup/ if it disappeared (see wifi_restore_if_missing.sh).
# THIS FOLDER IS NOT IN GIT (plain text password). After a reflash, create it
# by hand: mkdir -p wifi_backup && cp
# /etc/NetworkManager/system-connections/<YourWifi>.nmconnection wifi_backup/

# Scoped sudoers rule (clean shutdown from the web interface, "shutdown_pi"),
# validated BEFORE installing: a syntax error in /etc/sudoers.d can break sudo
# for the whole system.
sudo visudo -c -f "$REPO_DIR/systemd/hexapod-shutdown.sudoers"
sudo install -o root -g root -m 0440 "$REPO_DIR/systemd/hexapod-shutdown.sudoers" /etc/sudoers.d/hexapod-shutdown

echo "== [9/9] HexapodAP NetworkManager profile (rescue hotspot) =="
if [ -z "$HOTSPOT_PASSWORD" ]; then
    echo "  (HOTSPOT_PASSWORD not set in settings.conf, no hotspot)"
elif ! nmcli -t -f NAME connection show | grep -qx HexapodAP; then
    sudo nmcli connection add type wifi ifname wlan0 con-name HexapodAP autoconnect no ssid "$HOTSPOT_SSID"
    sudo nmcli connection modify HexapodAP 802-11-wireless.mode ap 802-11-wireless.band bg ipv4.method shared
    sudo nmcli connection modify HexapodAP wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$HOTSPOT_PASSWORD"
else
    echo "  (HexapodAP already present, skipped)"
fi

echo
echo "Done. Reboot needed to enable SPI + gpio-shutdown: sudo reboot"
