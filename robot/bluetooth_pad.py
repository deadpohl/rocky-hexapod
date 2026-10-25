# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
bluetooth_pad.py -- automatic Bluetooth reconnection for the 8BitDo/Pro
Controller gamepad, used by controller_walk.py at startup if no gamepad is
visible over evdev.

Reproduces the manual bluetoothctl sequence that works reliably
(power on -> default-agent -> scan on -> pair -> trust -> connect), driven
through an stdin pipe to a single bluetoothctl process (same delays as the
sequence tested by hand) rather than successive one-shot calls, since scan
persistence across separate invocations is not guaranteed depending on the
BlueZ version.

Idempotent: if the gamepad is already paired/connected, "pair" fails with
AlreadyExists (harmless, ignored) and "connect" succeeds directly, no harm
if called while everything is already fine.
"""
import subprocess
import time

import robot_settings

GAMEPAD_MAC = robot_settings.get("GAMEPAD_MAC")   # None: no gamepad set in settings.conf
SCAN_SECONDS = 10
FAST_CONNECT_TIMEOUT_S = 8


def fast_connect(mac, timeout=FAST_CONNECT_TIMEOUT_S):
    """Fast attempt: the gamepad is almost always already paired/trusted on
    the Pi side (just powered back on after a power cut/sleep), so a direct
    `connect` is then enough, no need to replay power/scan/pair/trust (~20s,
    including a fixed 10s scan). `bluetoothctl connect <mac>` as a CLI
    argument (not in an interactive session) runs one-shot and exits on its
    own (BlueZ >= 5.48, measured ~0.06s on this Pi when the gamepad is
    reachable). Returns False without raising if the timeout expires
    (gamepad out of range/off), callable in a tight loop by
    gamepad_bridge.py (see _connect_and_run) with a shorter timeout than the
    default, to stay responsive if the gamepad just hasn't answered yet."""
    if not mac:
        return False
    try:
        r = subprocess.run(["bluetoothctl", "connect", mac],
                            capture_output=True, text=True, timeout=timeout)
        out = r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return False
    return "Connection successful" in out or "Connected: yes" in out


def is_connected(mac):
    """Bluetooth link established (even if the driver has not created the
    gamepad device yet)."""
    if not mac:
        return False
    try:
        r = subprocess.run(["bluetoothctl", "info", mac], capture_output=True, text=True, timeout=3)
    except subprocess.TimeoutExpired:
        return False
    return "Connected: yes" in r.stdout


def disconnect(mac):
    if not mac:
        return
    try:
        subprocess.run(["bluetoothctl", "disconnect", mac], capture_output=True, text=True, timeout=5)
    except subprocess.TimeoutExpired:
        pass


def ensure_bluetooth_connected(mac=GAMEPAD_MAC, scan_seconds=SCAN_SECONDS):
    """(Re)connects the gamepad: fast attempt first (see fast_connect, a few
    seconds if already paired), full bluetoothctl sequence only as a
    fallback (power on -> scan -> pair -> trust -> connect, ~20s, needed for
    a first pairing, or if pairing was lost on the Pi side). Expensive, so
    gamepad_bridge.py only calls it as an occasional fallback, not on every
    failed attempt (see FULL_RESYNC_EVERY)."""
    if not mac:
        print("[BT] GAMEPAD_MAC missing from settings.conf: no automatic reconnection.")
        return False
    if fast_connect(mac):
        print(f"[BT] Gamepad reconnected directly ({mac}, already paired).")
        return True
    print(f"[BT] Direct connection failed, running the full Bluetooth reconnection sequence "
          f"({mac})...")
    proc = subprocess.Popen(
        ["bluetoothctl"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)

    def send(cmd):
        proc.stdin.write(cmd + "\n")
        proc.stdin.flush()

    try:
        send("power on")
        time.sleep(1)
        send("default-agent")
        time.sleep(1)
        send("scan on")
        time.sleep(scan_seconds)
        send(f"pair {mac}")
        time.sleep(4)
        send(f"trust {mac}")
        time.sleep(1)
        send(f"connect {mac}")
        time.sleep(4)
        send("quit")
        out, _ = proc.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        out = ""
    connected = "Connection successful" in out or "Connected: yes" in out
    print(f"[BT] {'Connected.' if connected else 'Failed, check that the gamepad is on and in pairing mode.'}")
    return connected


if __name__ == "__main__":
    ensure_bluetooth_connected()
