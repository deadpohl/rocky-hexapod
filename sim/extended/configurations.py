# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
configurations.py -- leg and gait configurations made in the studio.

Kept in configurations.json next to this file (not committed: they are yours).
The default one is the original robot/config.py: it is not in the file, and can be
neither changed nor deleted.
"""
import contextlib
import json
import os
import threading
import unicodedata

from . import studio, tuning

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "configurations.json")
RANGES = {"step": (10, 200), "lift": (5, 120), "turn": (2, 45)}
HEIGHT = (60, 220)
MAX = 100
_lock = threading.Lock()


class Refused(ValueError):
    """str() is a key of the texts of the page."""


def _name(value):
    name = " ".join(unicodedata.normalize("NFC", value).split()) if isinstance(value, str) else ""
    if not 1 <= len(name) <= 40 or not name.isprintable():
        raise Refused("config_name")
    return name


def check(c):
    """The configuration with clean numbers. Refused if he could not stand in it."""
    if not isinstance(c, dict) or not isinstance(c.get("feet"), list) or len(c["feet"]) != 6 or not isinstance(c.get("gaits"), dict):
        raise ValueError("not a configuration")
    if c.get("gait") not in tuning.DEFAULT["gaits"]:
        raise ValueError("unknown gait")
    feet = []
    for f in c["feet"]:
        if not isinstance(f, list) or len(f) != 2:
            raise ValueError("feet: 2 numbers each are expected")
        feet.append([round(studio.number(v, -1000, 1000, "foot"), 2) for v in f])
    out = {"feet": feet, "height": round(studio.number(c.get("height"), *HEIGHT, "height"), 2), "gait": c["gait"], "gaits": {}}
    for g in tuning.DEFAULT["gaits"]:
        values = c["gaits"].get(g)
        if not isinstance(values, dict):
            raise ValueError(f"{g}: settings are missing")
        out["gaits"][g] = {k: round(studio.number(values.get(k), *RANGES[k], k), 2) for k in RANGES}
    stands = studio.stance(out["feet"], out["height"])
    if stands["short"]:
        raise Refused("config_reach")
    if stands["margin"] is None or stands["margin"] < 10:
        raise Refused("config_balance")
    return out


def load():
    """{"active": name or None, "list": {name: configuration}}. What is damaged in the file is left out."""
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
        items = data["list"].items()
    except FileNotFoundError:
        return {"active": None, "list": {}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"[SIM] {PATH} cannot be read ({e!r}): default configuration. Kept as configurations.json.damaged.")
        with contextlib.suppress(OSError):
            os.replace(PATH, PATH + ".damaged")
        return {"active": None, "list": {}}
    found = {}
    for name, c in items:
        try:
            found[_name(name)] = check(c)
        except ValueError as e:
            print(f"[SIM] Configuration {name!r} ignored: {e}")
    return {"active": data.get("active") if data.get("active") in found else None, "list": found}


def _save(data):
    with open(PATH + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(PATH + ".tmp", PATH)


def _free(name, data, but=None):
    if any(n.casefold() == name.casefold() and n != but for n in data["list"]):
        raise Refused("config_exists")
    if name.casefold() in ("default", "par défaut"):
        raise Refused("config_exists")


def change(d, apply):
    """op: save (name, configuration, new), rename (name, to), delete (name), use (name or
    None). apply(configuration or None) gives it to the robot, False if he is moving.
    Returns the new list, with "applied": False when he does not use it yet."""
    with _lock:
        data, op, applied = load(), d.get("op"), True
        name = None if d.get("name") is None else _name(d["name"])
        if op == "save":
            c = check(d.get("configuration"))
            if name is None:
                raise Refused("config_locked")
            if d.get("new"):
                _free(name, data)
                if len(data["list"]) >= MAX:
                    raise Refused("config_many")
            elif name not in data["list"]:
                raise Refused("config_gone")
            data["list"][name] = c
            if data["active"] == name:
                applied = apply(c)
        elif op not in ("rename", "delete", "use"):
            raise ValueError("unknown operation")
        elif name is None and op != "use":
            raise Refused("config_locked")
        elif name is not None and name not in data["list"]:
            raise Refused("config_gone")
        elif op == "rename":
            to = _name(d.get("to"))
            _free(to, data, but=name)
            data["list"] = {to if n == name else n: c for n, c in data["list"].items()}
            if data["active"] == name:
                data["active"] = to
        elif op == "delete":
            if data["active"] == name:
                if not apply(None):
                    raise Refused("config_busy")
                data["active"] = None
            del data["list"][name]
        else:
            if not apply(data["list"][name] if name else None):
                raise Refused("config_busy")
            data["active"] = name
        _save(data)
        return {**listing(data), "applied": applied}


def listing(data=None):
    """For the pages: every configuration with the angles of its standing pose."""
    data = data or load()

    def full(c):
        return {**c, "angles": studio.stance(c["feet"], c["height"])["angles"]}
    return {"active": data["active"], "default": full(tuning.DEFAULT),
            "list": [{"name": n, **full(c)} for n, c in sorted(data["list"].items(), key=lambda x: x[0].casefold())]}
