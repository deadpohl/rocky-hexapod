# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""pad_inspect.py -- lists the evdev gamepads, their ABS axes and buttons (to calibrate the mapping)."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from evdev import InputDevice, list_devices, ecodes

for path in list_devices():
    d = InputDevice(path)
    caps = d.capabilities()
    abs_list = caps.get(ecodes.EV_ABS, [])
    if not abs_list:
        continue
    print(f"=== {path}  name={d.name!r}")
    for code, info in abs_list:
        try:
            nm = ecodes.ABS[code]
        except Exception:
            nm = code
        print(f"    ABS code={code} {nm}  min={info.min} max={info.max} flat={info.flat}")
    keys = caps.get(ecodes.EV_KEY, [])
    print(f"    EV_KEY buttons: {len(keys)}")
