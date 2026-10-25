#!/bin/bash
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# jbl_reconnect.sh -- reconnects the Bluetooth speaker (JBL Go 3,
# SPEAKER_MAC in settings.conf) if it is not connected yet. Run every 60 s by
# hexapod-jbl-reconnect.timer. The Pi is the A2DP source, so the Pi must
# start the connection: the speaker does not do it when the Pi boots. Silent
# no-op if already connected, or if the speaker is off or out of range (the
# next timer run tries again).
#
# Known limit, NOT fixed here: if the speaker turns itself off (automatic
# standby after inactivity, normal for a JBL Go), no software can wake it:
# its physical button must be pressed. This script only covers "the Pi
# rebooted / the link dropped while the speaker stayed on".
set -u

SPEAKER_MAC=""
[ -f "$(dirname "$0")/settings.conf" ] && . "$(dirname "$0")/settings.conf"
[ -n "$SPEAKER_MAC" ] || exit 0
JBL_MAC="$SPEAKER_MAC"

if bluetoothctl info "$JBL_MAC" 2>/dev/null | grep -q "Connected: yes"; then
    exit 0
fi
bluetoothctl connect "$JBL_MAC" >/dev/null 2>&1
exit 0
