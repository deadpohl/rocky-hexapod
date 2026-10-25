# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
bt_watchdog.py -- Repairs the Pi's Bluetooth chip when it crashes.

The WiFi/Bluetooth chip of the Pi 3B+ (BCM43455) crashed after 7-8 min of
continuous audio to the JBL speaker with the gamepad connected (seen twice):
the kernel logs "hci0: hardware error", then the Bluetooth controller is gone.
The gamepad disappears (the robot lies down, see autonomy.pad_lost) and the
JBL goes silent.

This watches the kernel log (and the controller, every CHECK_S). On a crash it
power-cycles the chip (unbinding then rebinding the hci_uart_bcm driver cuts
its power and reloads its firmware), then restarts bluetooth, BlueALSA and
Rocky's voice. The gamepad (gamepad_bridge) and the JBL (rocky_audio_sink)
reconnect by themselves. The state is written to STATE_PATH: the heartbeat
passes it to Rocky, who announces it through the PC speakers (the JBL is dead
at that moment).

Reloading the module alone (modprobe) was not enough ("Frame reassembly
failed"). If the chip does not come back after MAX_SOFT_RESETS attempts, the
Pi reboots only if REBOOT_IF_STUCK (that also stops the robot program, which
must then be restarted by hand).

systemd service hexapod-bt-watchdog (runs as root to drive the chip).
"""
import glob
import json
import os
import re
import subprocess
import threading
import time

STATE_PATH = "/dev/shm/hexapod_bt.json" if os.path.isdir("/dev/shm") else "/tmp/hexapod_bt.json"
CRASH_RE = re.compile(r"hci0: (hardware error|Opcode 0x0c03 failed|Frame reassembly failed)")
CHECK_S = 3.0
FAILS_BEFORE_RESET = 2      # controller missing this many checks in a row (with no kernel message)
BOOT_GRACE_S = 60.0         # Bluetooth is slow to come up at boot: no repair before this
RESET_SETTLE_S = 25.0       # time given to the chip to come back after a power cycle
MAX_SOFT_RESETS = 2
REBOOT_IF_STUCK = False     # off by default: a reboot also stops the robot program
SERVICES_AFTER = ("bluealsa", "bluealsa-aplay", "hexapod-rocky-audio")


def log(msg):
    print(f"[bt-watchdog] {msg}", flush=True)


def write_state(ok, resets, note=""):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"ok": ok, "resets": resets, "note": note, "ts": time.time()}, f)
    os.replace(tmp, STATE_PATH)


def read_state():
    """{"ok", "resets", "note", "ts"}; ok is True if the file is missing (no watchdog running)."""
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"ok": True, "resets": 0, "note": "", "ts": 0.0}


def controller_ok():
    try:
        out = subprocess.run(["bluetoothctl", "show"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "Powered: yes" in out


def _run(*cmd):
    subprocess.run(list(cmd), capture_output=True, timeout=30)


def power_cycle():
    """Power-cycles the chip: unbind then rebind the serdev driver (it cuts
    the chip's power pin); otherwise reload the module."""
    links = glob.glob("/sys/bus/serial/drivers/*/serial0-0")
    if links:
        drv = os.path.dirname(links[0])
        log(f"chip power-cycled ({os.path.basename(drv)})")
        with open(os.path.join(drv, "unbind"), "w") as f:
            f.write("serial0-0")
        time.sleep(3)
        with open(os.path.join(drv, "bind"), "w") as f:
            f.write("serial0-0")
    else:
        log("no serdev device: reloading the hci_uart module")
        _run("modprobe", "-r", "hci_uart")
        time.sleep(3)
        _run("modprobe", "hci_uart")
    time.sleep(8)
    _run("systemctl", "restart", "bluetooth")
    time.sleep(3)
    for svc in SERVICES_AFTER:
        _run("systemctl", "try-restart", svc)


def wait_ok(seconds):
    until = time.time() + seconds
    while time.time() < until:
        if controller_ok():
            return True
        time.sleep(1.0)
    return False


def follow_kernel(event):
    """Follows kernel messages live: a crash wakes the main loop."""
    while True:
        try:
            p = subprocess.Popen(["journalctl", "-k", "-f", "-n", "0", "-o", "cat"], stdout=subprocess.PIPE, text=True)
            for line in p.stdout:
                if CRASH_RE.search(line):
                    log(f"kernel: {line.strip()}")
                    event.set()
        except OSError as e:
            log(f"journalctl unavailable ({e})")
        time.sleep(5)


def main():
    t_boot = time.time()
    crash = threading.Event()
    threading.Thread(target=follow_kernel, args=(crash,), daemon=True).start()
    resets, fails, seen_ok = 0, 0, False
    write_state(True, 0)
    while True:
        crashed = crash.wait(CHECK_S)
        crash.clear()
        ok = controller_ok()
        if ok and not crashed:
            if fails or not seen_ok:
                log("Bluetooth running")
            fails, seen_ok = 0, True
            if resets and not read_state()["ok"]:
                write_state(True, resets, "revenu")
            continue
        fails += 1
        if not crashed and (fails < FAILS_BEFORE_RESET or (not seen_ok and time.time() - t_boot < BOOT_GRACE_S)):
            continue
        log("Bluetooth chip crashed" + (" (kernel message)" if crashed else " (controller gone)"))
        write_state(False, resets, "reparation")
        for _ in range(MAX_SOFT_RESETS):
            resets += 1
            power_cycle()
            if wait_ok(RESET_SETTLE_S):
                log(f"Bluetooth back (repair #{resets})")
                write_state(True, resets, "revenu")
                break
        else:
            write_state(False, resets, "bloquee")
            if REBOOT_IF_STUCK:
                log("the chip does not come back: rebooting the Pi")
                _run("systemctl", "reboot")
            else:
                log("the chip does not come back: reboot the Pi by hand")
                time.sleep(60)
        fails = 0
        crash.clear()   # kernel messages during the power cycle are not a new crash


if __name__ == "__main__":
    main()
