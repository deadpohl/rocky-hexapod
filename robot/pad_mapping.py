# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
pad_mapping.py -- the WHOLE gamepad mapping, in one place.

gamepad_bridge.py runs it and the /mapping web page shows it: nothing to keep
up to date elsewhere. Three rules:

1. a button alone  = drive the robot;
2. L1 + a button   = start Rocky (the AI brain) or a special mode;
3. "-"             = stop whatever is going on.

To change a button, edit MAPPING below and restart main_serial.py. No
dependency (no evdev, no robot): this file can be imported and tested on a PC.
"""

# evdev codes of the 8BitDo Ultimate 2C in Switch ("Pro Controller") mode, all
# confirmed on the real pad. Traps: X = 307 and Y = 308, not the expected
# BTN_WEST/BTN_NORTH; the L4 paddle sends the D-pad and R4 sends nothing.
# Another gamepad: press a button, its code is printed in the console if it is
# not listed here.
BUTTONS = {"A": 305, "B": 304, "X": 307, "Y": 308, "+": 315, "-": 314, "square": 309,
           "L1": 310, "R1": 311, "L2": 312, "R2": 313, "L3": 317, "R3": 318,
           "left": 546, "right": 547, "up": 544, "down": 545}   # D-pad as buttons (some pads)
NAMES = {code: name for name, code in BUTTONS.items()}
EV_KEY, EV_ABS = 1, 3
AXES = {0: "lx", 1: "ly", 3: "rx", 4: "ry"}
HATS = {16: ("left", "right"), 17: ("up", "down")}               # D-pad as axes (the 8BitDo)

SHIFT = "L1"      # the only combo key
STOP = "-"
# Triggers: body posture while held, with the stick on the same side. Fixed.
POSTURES = {"L1": ("left", "2", "body height (left stick)"),
            "L2": ("left", "1", "body tilt (left stick)"),
            "R1": ("right", "2", "body rotation, feet planted (right stick)"),
            "R2": ("right", "1", "body translation (right stick)")}

# Possible actions. "emote:<name>" plays emotes/<name>.json.
ACTIONS = {
    "stop": "Stop whatever is going on, take control back from Rocky",
    "stand": "Stand up / lie down",
    "screen": "Eye screen on / off",
    "skin": "Next eye skin",
    "pose_reset": "Reset the body pose",
    "crossing": "Obstacle crossing, while held: slower, body and feet higher",
    "curious": "Curious gesture, while held",
    "turbo": "Turbo (tripod), while held: short bursts only",
    "gait:tripod": "Tripod gait",
    "gait:tetrapod": "Tetrapod gait",
    "gait:metachronal": "Metachronal gait",
    "high_step": "High steps for rough ground, on / off",
    "rocky": "Hand control over to Rocky",
    "rocky_fresh": "Hand control over to Rocky, who starts a fresh session",
    "describe": "Rocky describes what he sees",
}
HOLD_ACTIONS = ("crossing", "curious", "turbo")    # active while the button is held
ROCKY_ACTIONS = ("describe",)                      # only with "Rocky+...", he keeps control

MAPPING = {
    "A": "emote:defensive_aggressive",
    "B": "emote:foot_stomp",
    "X": "crossing",
    "Y": "curious",
    "+": "pose_reset",
    "-": "stop",
    "square": "screen",
    "L3": "stand",
    "R3": "turbo",
    "left": "gait:tripod",
    "up": "gait:tetrapod",
    "right": "gait:metachronal",

    "L1+B": "rocky",
    "L1+Y": "rocky_fresh",
    "L1+down": "high_step",

    "Rocky+X": "describe",       # while Rocky is in control
}

# Temporary buttons (a demo, a video...): take priority over MAPPING.
SHOOT = {
}


def label(action):
    if action.startswith("emote:"):
        return "Emote " + action[6:].replace("_", " ")
    return ACTIONS[action]


def check(mapping):
    """Raises ValueError on a button or an action that does not exist."""
    for combo, action in mapping.items():
        prefix, button = "", combo
        for p in (SHIFT + "+", "Rocky+"):
            if combo.startswith(p):
                prefix, button = p, combo[len(p):]
        if button not in BUTTONS or (button in POSTURES and prefix != "Rocky+") \
                or (combo == STOP and action != "stop") or combo in ("Rocky+A", "Rocky+" + STOP):
            raise ValueError(f"gamepad mapping: this button cannot be assigned: {combo!r}")
        if action not in ACTIONS and not action.startswith("emote:"):
            raise ValueError(f"gamepad mapping: unknown action: {action!r} ({combo})")
        if (action in ROCKY_ACTIONS) != (prefix == "Rocky+"):
            raise ValueError(f"gamepad mapping: {action!r} does not go on {combo!r}")


def active(shoot=None):
    """MAPPING with SHOOT on top. A wrong SHOOT is ignored: it must not leave you without a gamepad."""
    shoot = SHOOT if shoot is None else shoot
    try:
        check(shoot)
    except (ValueError, AttributeError) as e:
        print(f"[GAMEPAD] SHOOT ignored: {e}")
        return dict(MAPPING)
    return {**MAPPING, **shoot}


def rows():
    """For the /mapping page: {title: [(combo, text, temporary?)]}."""
    m = active()

    def shown(prefix):
        return [(c.replace(prefix, prefix[:-1] + " + ", 1) if prefix else c, label(a), m[c] != MAPPING.get(c))
                for c, a in m.items()
                if (c.startswith(prefix) if prefix else not c.startswith((SHIFT + "+", "Rocky+")))]

    return {
        "Button alone: drive": shown(""),
        "Sticks": [("left", "Walk: forward, back, sideways", False), ("right", "Turn", False)],
        "Triggers, held: pose the body": [(b, text, False) for b, (_, _, text) in POSTURES.items()],
        "L1 + button: start": shown(SHIFT + "+"),
        "While Rocky is in control": [("A", "STOP: he stops but keeps control", False)] + shown("Rocky+")
        + [("any other button", "Take control back", False), ("sticks", "Move him, he keeps control", False)],
    }


check(MAPPING)
