# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
display_main.py -- Runner for the GC9A01 screen: picks a skin and animates it.

Usage: python3 display_main.py [skin] [fps]
  e.g.: python3 display_main.py eye 60
Available skins: see skins.SKINS (default "eye").

Runs with the SYSTEM python3 (spidev/lgpio/numpy via apt).

Skin can be swapped LIVE (MODE button, short press, see gamepad_bridge.py)
via skin_state.py (same JSON file approach as display_state.py) -- this
process (independent from servo control) rereads the wanted state on every
frame and replaces the skin object without restarting.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gc9a01 import GC9A01
from skins import make_skin, SKINS
from skin_state import read_skin_name


def main():
    cli_name = sys.argv[1] if len(sys.argv) > 1 else None
    fps = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
    # Persistent state (skin_state.py) takes priority over the CLI argument
    # if both are given -- consistent with display_state.py (the state
    # wanted by the gamepad must survive a plain restart with no argument).
    name = read_skin_name() if cli_name is None else cli_name
    if name not in SKINS:
        print(f"unknown skin '{name}'. Available: {list(SKINS)}")
        return

    dev = GC9A01()
    skin = make_skin(name, dev)
    print(f">>> Displaying skin '{name}' ({fps:g} fps). Ctrl+C to turn off.")

    dt_target = 1.0 / fps
    t0 = time.monotonic()
    prev = t0
    nd = t0 + dt_target
    try:
        while True:
            now = time.monotonic()
            dt = now - prev
            prev = now


            wanted = read_skin_name()
            if wanted != name and wanted in SKINS:
                skin.close()
                name = wanted
                skin = make_skin(name, dev)
                print(f"[SKIN] -> '{name}'")

            skin.frame(dt, now - t0)
            now2 = time.monotonic()
            if nd - now2 > 0:
                time.sleep(nd - now2)
            nd += dt_target
    except KeyboardInterrupt:
        pass
    finally:
        if skin is not None:
            skin.close()
        print("\nScreen off.")


if __name__ == "__main__":
    main()
