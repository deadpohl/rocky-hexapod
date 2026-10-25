#!/bin/bash
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# wifi_fallback.sh -- At boot, lets NetworkManager try the known wifi
# networks; if no connection is up after a delay, starts the HexapodAP rescue
# hotspot (NetworkManager profile created by setup.sh from settings.conf).
# Useful when the Pi is out of range of the usual wifi (workshop, garage):
# you then connect directly to its own SSID (HOTSPOT_SSID, Hexapod-Atelier by
# default); the Pi's address on it is 10.42.0.1 (NetworkManager default).

WAIT_S=15

sleep "$WAIT_S"

state="$(nmcli -t -f STATE general status)"
if [ "$state" != "connected" ]; then
    logger "wifi_fallback: no known wifi after ${WAIT_S}s -> starting HexapodAP"
    nmcli connection up HexapodAP
else
    logger "wifi_fallback: known wifi already connected, no hotspot"
fi
