# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
config_edit.py -- rewrites ONE entry of a dict of config.py, staying INSIDE its block.

The per-servo dicts of config.py all have the same keys ("L1_coxa", ...):
SERVO_MAP, SERVO_DIR, SERVO_CALIBRATION, SERVO_LIMITS_DEG, SERVO_TRIM_DEG. A
regex run on the whole file takes the FIRST match, so often the wrong dict.
Every script that writes to config.py goes through set_entry(), limited to the
block of that dict (it must hold literal entries, one per servo).
"""

import os
import re

CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.py")

NUMBER = r"[-+]?\d+(?:\.\d*)?"
PAIR = rf"\(\s*{NUMBER}\s*,\s*{NUMBER}\s*\)"


def set_entry(block, name, value_pattern, new_value, path=CONFIG_PATH):
    """In the dict `block` of config.py, replaces the value of "name" (which must
    match the regex value_pattern) by the text new_value. Returns True if
    written, False (nothing written, message shown) if the block or the entry
    is missing."""
    with open(path, encoding="utf-8") as f:
        content = f.read()
    head = re.search(rf"^{re.escape(block)} = \{{\n", content, re.MULTILINE)
    if head is None:
        print(f"⚠️  Block {block} (literal entries) not found in config.py, nothing written.")
        return False
    start = head.start()
    end = content.index("\n}", start) + 2
    pat = re.compile(rf'"{re.escape(name)}":(\s*){value_pattern}')
    new_block, n = pat.subn(lambda m: f'"{name}":{m.group(1)}{new_value}', content[start:end], count=1)
    if n == 0:
        print(f"⚠️  Entry \"{name}\" not found in {block}, nothing written.")
        return False
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content[:start] + new_block + content[end:])
    print(f"✅ config.py: {block}[\"{name}\"] = {new_value}")
    return True
