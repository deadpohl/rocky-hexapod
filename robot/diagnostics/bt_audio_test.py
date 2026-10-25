# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
bt_audio_test.py -- Tests the Pi's Bluetooth audio, to find out why the
Bluetooth chips crash as soon as the JBL receives an A2DP stream.

Finding: the gamepad alone holds up fine on the Pi's own chip and on the
TP-Link UB500 dongle; as soon as Rocky's voice goes out to the JBL (SBC 48
kHz stereo, bitpool 51, ~345 kbit/s continuous), the chip carrying the JBL
crashes ("hci0: hardware error" on the Pi's chip, "RTL: hw err" on the
dongle), anywhere from 15s to 8 min in. This script replays that A2DP
stream silently (aplay from /dev/zero to the default output, BlueALSA ->
JBL: nothing is audible), reconnects it whenever the JBL drops, and logs
every chip error with the Pi's temperature and throttling state, to
compare: robot off / servos powered / robot moving, dongle in the shell /
on an extension cable.

Usage (on the Pi, with the JBL connected):
    python3 diagnostics/bt_audio_test.py --minutes 10 --label "robot off"
Log: /tmp/bt_audio_test.log (one line per event, summary at the end).
"""
import argparse
import re
import subprocess
import threading
import time

ERROR_RE = re.compile(r"hci\d: (RTL: hw err|hardware error|Frame reassembly failed|Opcode 0x\w+ failed|"
                      r"command 0x\w+ tx timeout)")
APLAY = ["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", "48000", "-c", "2", "/dev/zero"]
LOG = "/tmp/bt_audio_test.log"


def sh(*cmd, timeout=5):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def page_jbl():
    """Reconnects the JBL after a drop (like rocky_audio_sink, via D-Bus:
    on the controller it is paired with)."""
    out = sh("busctl", "tree", "--list", "org.bluez")
    for path in (p.strip() for p in out.splitlines()):
        if path.endswith("/dev_40_C1_F6_4C_1E_A0"):
            sh("busctl", "--timeout=10", "call", "org.bluez", path, "org.bluez.Device1", "Connect", timeout=12)
            return


def temp_c():
    m = re.search(r"([\d.]+)", sh("vcgencmd", "measure_temp"))
    return float(m.group(1)) if m else None


def throttled():
    return sh("vcgencmd", "get_throttled").replace("throttled=", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=10.0)
    ap.add_argument("--label", default="", help="test conditions (robot off, extension cable...)")
    args = ap.parse_args()
    t0 = time.time()
    log_f = open(LOG, "a")

    def log(msg):
        line = f"{time.strftime('%H:%M:%S')} +{time.time() - t0:5.0f}s  {msg}"
        print(line, flush=True)
        log_f.write(line + "\n")
        log_f.flush()

    errors, drops = [], [0]

    def follow_kernel():
        p = subprocess.Popen(["journalctl", "-k", "-f", "-n", "0", "-o", "cat"], stdout=subprocess.PIPE, text=True)
        for line in p.stdout:
            if ERROR_RE.search(line):
                errors.append((time.time() - t0, temp_c(), throttled(), line.strip()))
                log(f"CHIP ERROR: {line.strip()}  (Pi {temp_c()} C, throttling {throttled()})")

    threading.Thread(target=follow_kernel, daemon=True).start()
    log(f"=== start: {args.label or 'no label'}, {args.minutes:g} min, Pi {temp_c()} C, throttling {throttled()}")
    log(f"    connected devices: {sh('bluetoothctl', 'devices', 'Connected') or '(none on the default controller)'}")
    end = t0 + args.minutes * 60
    player, last_temp, started, playing_s = None, 0.0, 0.0, 0.0
    while time.time() < end:
        if player is None or player.poll() is not None:
            if player is not None:
                if time.time() - started > 5.0:   # (a restart that fails immediately is not counted as a drop)
                    drops[0] += 1
                    playing_s += time.time() - started
                    log(f"stream cut after {time.time() - started:.0f} s (the JBL dropped), reconnecting it")
                time.sleep(2.0)
                page_jbl()
                time.sleep(2.0)
            player, started = subprocess.Popen(APLAY, stderr=subprocess.DEVNULL), time.time()
            time.sleep(1.0)
            if player.poll() is None:
                log("A2DP stream (silent) running")
        if time.time() - last_temp >= 60:
            last_temp = time.time()
            log(f"Pi {temp_c()} C, throttling {throttled()}")
        time.sleep(0.5)
    if player is not None and player.poll() is None:
        playing_s += time.time() - started
        player.terminate()
    mins = (time.time() - t0) / 60
    log(f"=== end ({args.label}): {len(errors)} chip error(s) in {mins:.1f} min (of which {playing_s / 60:.1f} min "
        f"streaming), {drops[0]} stream drop(s), Pi {temp_c()} C, throttling {throttled()}")
    for t, temp, thr, line in errors:
        log(f"    at +{t:.0f} s ({temp} C, {thr}): {line}")


if __name__ == "__main__":
    main()
