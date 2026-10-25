#!/bin/bash
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# wifi_restore_if_missing.sh -- Restores the NetworkManager wifi profile(s)
# from a local backup if they are missing, BEFORE NetworkManager starts.
#
# Why: a sudden power cut while NetworkManager was rewriting the home wifi
# profile (internal update, e.g. last connection timestamp) made the file
# disappear entirely (not corrupted: gone), the rest of the system being
# intact. wifi_fallback.sh then never found a known wifi and always fell back
# to the HexapodAP hotspot, which needed a manual recovery (SSH through the
# hotspot, nmcli reconnection).
#
# This script runs BEFORE NetworkManager (hexapod-wifi-restore.service,
# Before=NetworkManager.service): if no "real" profile is present (HexapodAP
# excluded: it is never rewritten in normal use), it copies them back from
# BACKUP_DIR before the first connection attempt. No automatic sync the other
# way (live -> backup): that would carry a future corruption into the backup.
# The backup is only updated by hand (see setup.sh) when the wifi changes.
#
# BACKUP_DIR is NOT in git (it holds the wifi password in plain text): it
# only lives on the Pi, see .gitignore.

set -u

LIVE_DIR=/etc/NetworkManager/system-connections
BACKUP_DIR=/home/pi/hexapod/wifi_backup

if [ ! -d "$BACKUP_DIR" ]; then
    logger "wifi_restore: no backup folder ($BACKUP_DIR) -- nothing to do"
    exit 0
fi

n_real=$(find "$LIVE_DIR" -maxdepth 1 -name '*.nmconnection' ! -name 'HexapodAP.nmconnection' 2>/dev/null | wc -l)

if [ "$n_real" -gt 0 ]; then
    logger "wifi_restore: wifi profile present ($n_real), nothing to restore"
    exit 0
fi

n_backup=$(find "$BACKUP_DIR" -maxdepth 1 -name '*.nmconnection' 2>/dev/null | wc -l)
if [ "$n_backup" -eq 0 ]; then
    logger "wifi_restore: profile missing but no backup available -- nothing to restore"
    exit 0
fi

logger "wifi_restore: wifi profile missing, restoring from $BACKUP_DIR ($n_backup file(s))"
cp "$BACKUP_DIR"/*.nmconnection "$LIVE_DIR"/
chown root:root "$LIVE_DIR"/*.nmconnection
chmod 600 "$LIVE_DIR"/*.nmconnection
logger "wifi_restore: restore done"
