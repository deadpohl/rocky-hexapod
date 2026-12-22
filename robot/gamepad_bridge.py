# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
gamepad_bridge.py -- 8BitDo gamepad bridge (evdev) -> robot. Reads the
Bluetooth gamepad and feeds the same ControlModes as the web control
(server.py).

WHICH BUTTON DOES WHAT: it is all in pad_mapping.py (and shown on the /mapping
page). Here, only the execution.

Worth knowing:
- a held button (crossing, curious, turbo, posture) is always released by its
  own release, even if L1 was pressed or released in between;
- L1 is both a posture and the combo key: the posture is dropped at the moment
  of the combo;
- L1 + a button without a function does NOTHING (not the action of the button
  alone).

Started by main_serial.py (a daemon thread), not a standalone script.
"""
import select
import threading
import time

import pad_mapping as M
from display_state import read_display_on, write_display_on
from eye_look import write_eye_look
from button_activity import write_button_activity
from skin_state import read_skin_name, write_skin_name, next_skin_name
import autonomy


try:
    from evdev import InputDevice, ecodes, list_devices
except ImportError:
    InputDevice = ecodes = list_devices = None   # see start(): degrades cleanly

HEARTBEAT_S = 0.15   # < STICKS_TIMEOUT_S (0.8s, control_modes.py) with margin, see _reader_loop


def find_pad():
    """Finds the GAMEPAD device (ABS_X/ABS_Y stick + buttons), not the IMU
    (0 buttons, "(IMU)")."""
    pads = []
    for path in list_devices():
        d = InputDevice(path)
        caps = d.capabilities()
        abs_codes = [c for c, _ in caps.get(ecodes.EV_ABS, [])]
        n_btn = len(caps.get(ecodes.EV_KEY, []))
        has_stick = ecodes.ABS_X in abs_codes and ecodes.ABS_Y in abs_codes
        if has_stick and n_btn > 0 and "imu" not in d.name.lower():
            pads.append(d)
    if not pads:
        return None
    for d in pads:
        if any(k in d.name.lower() for k in ("8bitdo", "ultimate", "pro controller", "controller")):
            return d
    return pads[0]


def norm(absinfo, value):
    """Normalizes to -1..1, clamped but WITHOUT a deadzone: the deadzone is
    handled once, in control_modes.py::_dz() (COMMAND_DEADZONE), to avoid
    duplicating it here with a potentially different threshold. Same idea
    as the web flow (drive.html sends raw joystick deltas, no deadzone on
    the client side)."""
    mid = (absinfo.max + absinfo.min) / 2.0
    half = (absinfo.max - absinfo.min) / 2.0
    if half == 0:
        return 0.0
    return max(-1.0, min(1.0, (value - mid) / half))


def _toggle_stand(robot):
    if robot.standing:
        robot.sit_down()
    else:
        robot.stand_up()


def _toggle_display():
    on = not read_display_on()
    write_display_on(on)
    print(f"[GAMEPAD] Screen -> {'on' if on else 'off'}")


class _PostureHoldTracker:
    """Resolves the "last button pressed wins" priority when L1+L2 (or
    R1+R2) are held together: a single physical stick can only drive one
    posture at a time. A stack per side: press() pushes/moves to the top,
    release() removes; effective() = the top of the stack, or None if
    empty (no trigger on that side held)."""
    def __init__(self):
        self._stacks = {"left": [], "right": []}

    def press(self, side, which):
        st = self._stacks[side]
        if which in st:
            st.remove(which)
        st.append(which)
        return self._effective(side)

    def release(self, side, which):
        st = self._stacks[side]
        if which in st:
            st.remove(which)
        return self._effective(side)

    def _effective(self, side):
        st = self._stacks[side]
        return st[-1] if st else None

    def is_held(self, side, which):
        """True if this trigger is PHYSICALLY held, whichever one "wins"."""
        return which in self._stacks[side]


def _push_sticks(robot, state):
    """Sends the raw sticks to ControlModes: whether to redirect them to a
    posture (trigger held) is decided in ControlModes.update() via
    _posture_hold (see set_posture_hold), not here."""
    aut = autonomy.of(robot)
    if aut.active and not aut.user_sticks(state["lx"], state["ly"], state["rx"], state["ry"]):
        # Autonomous mode (see autonomy.py), sticks at rest: the gamepad
        # stays quiet, otherwise its zeroed stick heartbeat would override
        # Rocky's own.
        return
    robot.modes.set_sticks(state["lx"], state["ly"], state["rx"], state["ry"])


class PadRouter:
    """One gamepad event -> the action of pad_mapping. No evdev here, so it can be tested."""

    def __init__(self, robot, game=None, clip=None, mapping=None):
        self.robot, self.game, self.clip = robot, game, clip
        self.mapping = M.active() if mapping is None else mapping
        self.state = {"lx": 0.0, "ly": 0.0, "rx": 0.0, "ry": 0.0}
        self.game_axes = {}
        self.postures = _PostureHoldTracker()
        self.holds = {}          # held button -> action to release with it
        self.actions = {
            "stop": self.stop_all,
            "stand": lambda: self._thread(_toggle_stand, robot),
            "screen": _toggle_display,
            "skin": lambda: write_skin_name(next_skin_name(read_skin_name())),
            "pose_reset": robot.modes.pose_reset,
            "high_step": lambda: robot.set_high_step_test(not robot.high_step_test),
            "rocky": lambda: autonomy.of(robot).enter(),
            "rocky_fresh": lambda: autonomy.of(robot).enter(fresh=True),
            "describe": lambda: autonomy.of(robot).describe(),
        }

    # ------------------------------------------------------------- actions

    @staticmethod
    def _thread(fn, *args):
        threading.Thread(target=fn, args=args, daemon=True).start()

    def run(self, action):
        if action.startswith("emote:"):
            self._thread(self.robot.play_emote, action[6:])
        elif action.startswith("gait:"):
            self.robot.set_gait(action[5:])
        else:
            self.actions[action]()

    def _hold(self, action, on):
        {"crossing": self.robot.set_crossing_hold, "curious": self.robot.set_curious_hold,
         "turbo": self.robot.set_turbo_hold}[action](on)

    def release_all(self):
        """Before the gamepad goes to something else (Rocky...): the releases
        will not be read any more, nothing may stay held."""
        for action in self.holds.values():
            self._hold(action, False)
        self.holds.clear()
        for button, (side, which, _) in M.POSTURES.items():
            if self.postures.is_held(side, which):
                self.robot.modes.set_posture_hold(side, self.postures.release(side, which))


    def stop_all(self):
        """"-": stops what is going on."""
        aut = autonomy.of(self.robot)
        if aut.active:
            aut.exit("bouton -")
        print("[GAMEPAD] -: everything stopped")

    # ------------------------------------------------------------- events

    def event(self, etype, code, value, ax_info):
        if etype == M.EV_ABS:
            if code in M.AXES and code in ax_info:
                self._stick(M.AXES[code], norm(ax_info[code], value))
            elif code in M.HATS:
                if value:
                    self._button(M.HATS[code][value > 0], True)
            elif code not in M.AXES:
                print(f"[GAMEPAD] unknown axis: code={code} value={value}")
        elif etype == M.EV_KEY and value in (0, 1):     # 2 = autorepeat, ignored
            name = M.NAMES.get(code)
            if name is None:
                if value:
                    print(f"[GAMEPAD] unknown button: code={code}")
                return
            self._button(name, value == 1)

    def _stick(self, axis, v):
        self.state[axis] = v
        _push_sticks(self.robot, self.state)

    def _button(self, name, pressed):
        if pressed:
            write_button_activity()      # any button wakes the eye up (see button_activity.py)
        aut = autonomy.of(self.robot)
        if aut.active:
            self._button_rocky(aut, name, pressed)
            return
        if name in M.POSTURES:
            self._posture(name, pressed)
            return
        if not pressed:
            action = self.holds.pop(name, None)
            if action:
                self._hold(action, False)
            return

        shift_side, shift_which, _ = M.POSTURES[M.SHIFT]
        shifted = self.postures.is_held(shift_side, shift_which)
        combo = f"{M.SHIFT}+{name}" if shifted else name
        if shifted:
            eff = self.postures.release(shift_side, shift_which)
            self.robot.modes.set_posture_hold(shift_side, eff)
        action = self.mapping.get(combo)
        print(f"[GAMEPAD] {combo} -> {M.label(action) if action else 'nothing'}")
        if action in M.HOLD_ACTIONS:
            self.holds[name] = action
            self._hold(action, True)
        elif action:
            if action.startswith("rocky"):
                self.release_all()
            self.run(action)

    def _posture(self, name, pressed):
        side, which, _ = M.POSTURES[name]
        eff = (self.postures.press if pressed else self.postures.release)(side, which)
        self.robot.modes.set_posture_hold(side, eff)

    def _button_rocky(self, aut, name, pressed):
        """Rocky is in control: A = STOP, the "Rocky+" buttons of the mapping
        leave him in control, any other button takes it back."""
        if not pressed:
            return
        action = self.mapping.get("Rocky+" + name)
        if name == "A":
            aut.halt()
        elif name == M.STOP:
            self.stop_all()
        elif action:
            self.run(action)
        else:
            aut.exit("bouton manette")


def _reader_loop(robot, pad, ax_info, game, clip):
    router = PadRouter(robot, game, clip)
    print(f"[GAMEPAD] Ready -- {pad.name}. Mapping: /mapping page (pad_mapping.py).")
    try:
        while True:
            # select() with a timeout rather than pad.read_loop(): evdev does
            # NOT repeat the events of a stick held still. Without this
            # heartbeat, STICKS_TIMEOUT_S (0.8s, control_modes.py) thinks the
            # gamepad is gone and stops the walk, stick fully pushed.
            r, _, _ = select.select([pad.fd], [], [], HEARTBEAT_S)
            if not r:
                _push_sticks(robot, router.state)
                continue
            for ev in pad.read():
                router.event(ev.type, ev.code, ev.value, ax_info)
    finally:
        router.release_all()      # gamepad lost with a button held: its release will never come


RECONNECT_DELAY_S = 3.0
# Common case: the script starts BEFORE the gamepad is switched on. Running
# the full sequence (fixed 10 s scan + pair/trust, ~20 s) after EVERY failed
# attempt made detection very slow. So: a light attempt (direct connect, no
# scan) every 3 s cycle, almost instant once the gamepad is reachable
# (measured ~0.06 s), and the full sequence only as an occasional fallback
# (pairing lost, very first pairing).
FAST_RETRY_TIMEOUT_S = 3.0
FULL_RESYNC_EVERY = 5   # ~1 full sequence every ~5 failed cycles (~15-20 s)
# Bluetooth link up but the hid-nintendo driver failed ("probe failed
# -110", Pi radio saturated by WiFi) -> no gamepad in /dev/input. Calling
# "connect" every 3 s just looped ("Device or resource busy") without ever
# reading anything. So the driver gets PROBE_GRACE_S, then we disconnect so
# it restarts its initialization.
PROBE_GRACE_S = 15.0


def _connect_and_run(robot):
    """Permanent connection loop: (re)finds the gamepad, reads it while it
    answers, retries after a drop (Bluetooth lost, battery out, manual
    power cycle...). Never dies for good while the process runs (an OSError
    "No such device" mid-session used to kill the thread permanently)."""
    # L2 no longer drives the manual gaze (see docstring), so this bridge
    # never calls write_eye_look(). One clear here so a .eye_look.json left
    # at "active: true" by an older session does not lock the eye in manual
    # gaze forever (display/skins.py reads it every frame, separate process).
    write_eye_look(False)
    game = None
    clip = None
    from bluetooth_pad import fast_connect, ensure_bluetooth_connected, is_connected, disconnect, GAMEPAD_MAC
    fail_count = 0
    linked_since = None   # Bluetooth link up but no gamepad (driver failed?)
    while True:
        pad = find_pad()
        if pad is None and is_connected(GAMEPAD_MAC):
            # monotonic: the Pi clock (no RTC battery) can jump at network sync
            linked_since = linked_since or time.monotonic()
            if time.monotonic() - linked_since < PROBE_GRACE_S:
                time.sleep(1.0)   # driver initializing (~10 s): no connect on top of it
                continue
            print("[BT] Gamepad connected but not recognized by the driver (initialization failed) -- "
                  "disconnecting so it retries. Press HOME if it does not come back.")
            disconnect(GAMEPAD_MAC)
            linked_since = None
            time.sleep(RECONNECT_DELAY_S)
            continue
        linked_since = None
        if pad is None:
            # Light attempt every cycle (direct connect, no scan); the full
            # sequence (10 s scan + pair/trust) only runs as an occasional
            # fallback, see FULL_RESYNC_EVERY above.
            if fail_count > 0 and fail_count % FULL_RESYNC_EVERY == 0:
                ensure_bluetooth_connected(GAMEPAD_MAC)
            else:
                fast_connect(GAMEPAD_MAC, timeout=FAST_RETRY_TIMEOUT_S)
            pad = find_pad()
        if pad is None:
            fail_count += 1
            time.sleep(RECONNECT_DELAY_S)
            continue
        fail_count = 0
        abs_caps = dict(pad.capabilities().get(ecodes.EV_ABS, []))
        if 3 not in abs_caps:
            print(f"[GAMEPAD] ⚠️ right stick (axis 3) missing -- available axes: {list(abs_caps.keys())}")
        try:
            _reader_loop(robot, pad, abs_caps, game, clip)
        except OSError as e:
            print(f"[GAMEPAD] Gamepad disconnected ({e}) -- reconnecting...")
            # Not just a STOP: Rocky loses control and the robot lies down
            autonomy.of(robot).pad_lost()
        except Exception as e:
            print(f"[GAMEPAD] Unexpected error in the gamepad bridge ({e}) -- reconnecting...")
        time.sleep(RECONNECT_DELAY_S)


def start(robot):
    """Start the gamepad bridge in a daemon thread, with automatic
    reconnection (the initial search AND the recovery after a disconnect
    both happen in the thread). Return the started Thread, or None if evdev
    is not installed. NEVER blocks the web server startup (web control must
    work even with no gamepad connected)."""
    if ecodes is None:
        print("[GAMEPAD] evdev not installed -- gamepad bridge disabled (web control only).")

        return None
    t = threading.Thread(target=_connect_and_run, args=(robot,), daemon=True)
    t.start()
    return t
