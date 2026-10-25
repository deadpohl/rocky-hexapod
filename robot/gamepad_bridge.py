# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
gamepad_bridge.py -- 8BitDo gamepad bridge (evdev) -> control_modes.py.

Reads the Bluetooth gamepad and feeds EXACTLY the same `ControlModes` (via
`robot.modes.set_sticks()`) as the web control (`server.py`/
`templates/drive.html`): same 3 modes (walk/posture/posture2), pose slew,
watchdog, and (via `main.py::Hexapod`) the stand/sit guard and the
anti-slip fix carried in `control_modes.py`. This bridge is the only
gamepad input path used day to day. Emotes are not wired for the old
`controller_walk_dynamic.py` script, which stays in the repo only as a
historical reference and is no longer launched (two different button
mappings depending on which script was active caused confusion in real
testing).

Current button mapping:
  - Gaits are on the D-pad: left=tripod, up=tetrapod, right=metachronal
    (down unassigned). The D-pad codes were never confirmed on this pad, so
    both possible evdev conventions are handled defensively (ABS_HAT0X/Y as
    an axis, or BTN_DPAD_* as buttons, depending on the pad's firmware), see
    `_dpad_gait()` below.
  - Y and B are emote triggers: B=foot_stomp (EMOTE_BUTTONS below,
    confirmed working in real testing, including the guessed code
    BTN_SOUTH). Y is the "curious" gesture hold (CURIOUS_HOLD_BUTTON, see
    main.py::Hexapod.set_curious_hold): held while pressed, returns when
    released. This hold mode was implemented with the Pi off and never
    tested on real hardware.
  - Stand/sit is on the left stick click (BTN_THUMBL, code 317). The A
    button (BTN_EAST, same code as the old TRIGGER_BUTTON) triggers the
    defensive_aggressive emote.
  - MODE_BUTTON = "+" button (BTN_START): a LONG press (>= LONG_PRESS_S)
    resets the pose to 0. A SHORT press cycles the screen skin (eye -> hal
    -> scanner -> eye, see `skin_state.py` + `display/display_main.py`);
    this replaced the old walk/posture/posture2 mode cycle, no longer
    needed now that the 4 triggers (POSTURE1/2_LEFT/RIGHT_BUTTON below)
    give direct posture1/2 access just by holding them.
  - DISPLAY_BUTTON = "square" button (code 309): turns the GC9A01 screen on
    or off (useful for footage where the glowing eye shouldn't be in
    frame). Written to display_state.py, read every frame by
    display/skins.py::HalSkin (a separate process). Shown in the web
    telemetry as the "SCREEN" chip on drive.html.
  - CROSSING_HOLD_BUTTON = X (code 307, `BTN_NORTH` on this pad, not
    `BTN_WEST`). This was originally guessed as `BTN_WEST` (=308), which is
    exactly the code of the Y button (then GAIT_BUTTON, now
    EMOTE_Y_BUTTON): every gait change also toggled crossing mode at the
    same time, which was the cause of jitter observed on gait changes via
    Y. Fixed once the real code was confirmed. While held: reduced speed
    (CROSSING_SPEED_SCALE), raised body (CROSSING_BODY_HEIGHT_BOOST_MM),
    and much higher foot lift (CROSSING_STEP_HEIGHT_MM, which deliberately
    ignores the per-gait lift ceiling), for crossing rough terrain.
    Releasing it returns immediately to normal behavior (see
    main.py::Hexapod.set_crossing_hold).
  - POSTURE1_LEFT_BUTTON = L2 (BTN_TL2), POSTURE2_LEFT_BUTTON = L1
    (BTN_TL), POSTURE1_RIGHT_BUTTON = R2 (BTN_TR2), POSTURE2_RIGHT_BUTTON =
    R1 (BTN_TR): while a trigger is held, its stick (left for L1/L2, right
    for R1/R2) applies the "posture" (1) or "posture2" (2) mapping (see
    control_modes.py::set_posture_hold), independently of self.mode; the
    other stick keeps the current mode's behavior (typically "walk"). If
    both triggers on the same side are held together, the one pressed LAST
    wins (see _PostureHoldTracker below). This freed up L1 (hula) and L2
    (manual look/yaw, set_look()): that code is still in control_modes.py
    (hula still togglable by code, set_look() still callable), just no
    longer bound to a button here. R1 was already free.

Started by `main_serial.py` (a daemon thread), not a standalone script: it
imports `ecodes`/`InputDevice`/`list_devices` but has no useful
`if __name__ == "__main__"` on its own (it needs an already-built `Hexapod`
instance).
"""
import select
import threading
import time

from display_state import read_display_on, write_display_on
from eye_look import write_eye_look
from button_activity import write_button_activity
from skin_state import read_skin_name, write_skin_name, next_skin_name
import autonomy


try:
    from evdev import InputDevice, ecodes, list_devices
except ImportError:
    InputDevice = ecodes = list_devices = None   # see start(): degrades cleanly

STAND_BUTTON = ecodes.BTN_THUMBL if ecodes else None        # left stick click, code 317
# Right stick click, symmetric with STAND_BUTTON. L4/R4 turned out to be
# unusable: L4 (code 17) is actually AXIS_HAT0Y (the D-pad axis itself, see
# below), not a separate button, which is why it triggers the same as
# dpad-up. R4 produces no event at all.
EMOTE_R_THUMB_BUTTON = ecodes.BTN_THUMBR if ecodes else None  # pee -- never confirmed on the real pad
EMOTE_A_BUTTON = ecodes.BTN_EAST if ecodes else None         # "A" button (code unchanged from the old TRIGGER_BUTTON)
EMOTE_Y_BUTTON = 308                                         # "Y" button (code unchanged from the old GAIT_BUTTON)
EMOTE_B_BUTTON = ecodes.BTN_SOUTH if ecodes else None        # "B" button, confirmed in real testing
MODE_BUTTON = ecodes.BTN_START if ecodes else None          # "+" button
DISPLAY_BUTTON = 309                                          # "square" button; rare function, deliberately unobtrusive
# Postures on hold: left side = L1/L2, right side = R1/R2 (see docstring).
# Confirmed working on real hardware with these codes.
POSTURE1_LEFT_BUTTON  = ecodes.BTN_TL2 if ecodes else None   # L2
POSTURE2_LEFT_BUTTON  = ecodes.BTN_TL  if ecodes else None   # L1
POSTURE1_RIGHT_BUTTON = ecodes.BTN_TR2 if ecodes else None   # R2
POSTURE2_RIGHT_BUTTON = ecodes.BTN_TR  if ecodes else None   # R1
# Crossing mode (held) is on X. This code was originally guessed as
# BTN_WEST (=308), which is exactly the Y button's code (then GAIT_BUTTON,
# now EMOTE_Y_BUTTON): every Y press also toggled crossing mode at the same
# time, the likely cause of jitter observed on gait changes. The real code
# for X is 307 (BTN_NORTH on this pad, not BTN_WEST, consistent with the
# already non-standard mapping: A=BTN_EAST, Y=308).
CROSSING_HOLD_BUTTON = 307 if ecodes else None   # X (NOT BTN_WEST)
LONG_PRESS_S = 0.5
HEARTBEAT_S = 0.15   # < STICKS_TIMEOUT_S (0.8s, control_modes.py) with margin, see _reader_loop

AXIS_LX = ecodes.ABS_X if ecodes else None
AXIS_LY = ecodes.ABS_Y if ecodes else None
AXIS_RX = ecodes.ABS_RX if ecodes else None
AXIS_RY = ecodes.ABS_RY if ecodes else None

# D-pad -> gait. Two possible evdev conventions for a D-pad, both handled
# since which one this pad really uses was never confirmed:
#   1. axis (most common for an HID-style D-pad): AXIS_HAT0X/Y, value
#      -1/0/+1, a single event on press AND on release (0).
#   2. button (some generic pads): BTN_DPAD_LEFT/RIGHT/UP/DOWN, value
#      1=pressed/0=released, like any other button.
# "down" is deliberately unassigned (only 3 gaits for now).
AXIS_HAT0X = ecodes.ABS_HAT0X if ecodes else None
AXIS_HAT0Y = ecodes.ABS_HAT0Y if ecodes else None
BTN_DPAD_LEFT  = getattr(ecodes, "BTN_DPAD_LEFT",  None) if ecodes else None
BTN_DPAD_RIGHT = getattr(ecodes, "BTN_DPAD_RIGHT", None) if ecodes else None
BTN_DPAD_UP    = getattr(ecodes, "BTN_DPAD_UP",    None) if ecodes else None
BTN_DPAD_DOWN  = getattr(ecodes, "BTN_DPAD_DOWN",  None) if ecodes else None
DPAD_GAITS = {"left": "tripod", "up": "tetrapod", "right": "metachronal"}

# Gamepad-triggered emotes: a single press, not a hold (unlike the
# postures/crossing mode above): plays once then hands control back to
# walking (see main.py::Hexapod.play_emote, ramp_to=rest_pose()). Any other
# button stays inert; add an entry here to wire up a new one.
# Y is NOT in this dict: it is a hold instead (see CURIOUS_HOLD_BUTTON
# below), per explicit request ("as long as I keep it pressed... as soon as
# I release, it goes back"). curious_touch.json is still playable as a
# one-shot emote elsewhere (via the editor/CLI), just not wired to a
# gamepad button alongside the hold.
EMOTE_BUTTONS = {
    EMOTE_A_BUTTON: "defensive_aggressive",
    EMOTE_B_BUTTON: "foot_stomp",
    EMOTE_R_THUMB_BUTTON: "pee",
}
# "Curious" gesture hold (see main.py::Hexapod.set_curious_hold): reuses
# the Y button code (308). Implemented with the Pi off and never tested on
# real hardware.
CURIOUS_HOLD_BUTTON = EMOTE_Y_BUTTON

# Autonomous mode (see autonomy.py): L1 held + B. L1 here is only a
# MODIFIER (same idea as the L2+"-" combo for the video clip): its posture
# hold is released at the moment of the combo, and B does not play its
# emote.
AUTONOMY_MODIFIER_HELD = ("left", "2")   # L1, in _PostureHoldTracker terms
AUTONOMY_BUTTON = EMOTE_B_BUTTON
# L1 held + Y does the same thing, but Rocky starts fresh (forgets the
# conversation and memories) for a new take (see autonomy.enter).
AUTONOMY_FRESH_BUTTON = EMOTE_Y_BUTTON
# In autonomous mode, A = STOP (Rocky stops but keeps control, see
# autonomy.halt); any other button hands control back as before.
AUTONOMY_STOP_BUTTON = EMOTE_A_BUTTON
# In autonomous mode, X = "describe what you see right now" (Rocky keeps
# control, see autonomy.describe). In manual mode X is still the crossing hold.
DESCRIBE_BUTTON = CROSSING_HOLD_BUTTON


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


def _dpad_gait(robot, direction):
    gait = DPAD_GAITS.get(direction)
    if gait is not None:
        robot.set_gait(gait)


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
        """Queries without mutating: used by the L2+'-' combo (see
        VIDEOGAME_TOGGLE_BUTTON) to know if L2 is PHYSICALLY held at the
        moment '-' is pressed, independently of which one "wins" (the
        L1/L2 priority is already handled by press()/release() for the
        posture itself)."""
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


def _track_stick(state, ev, ax_info):
    """Updates the stick state WITHOUT pushing it to the robot (autonomous
    mode: _push_sticks decides afterward whether the gamepad drives).
    Returns True if the event concerned a stick."""
    for code, key in ((AXIS_LX, "lx"), (AXIS_LY, "ly"), (AXIS_RX, "rx"), (AXIS_RY, "ry")):
        if ev.code == code and code in ax_info:
            state[key] = norm(ax_info[code], ev.value)
            return True
    return False


def _reader_loop(robot, pad, ax_info, game, clip):
    state = {"lx": 0.0, "ly": 0.0, "rx": 0.0, "ry": 0.0}
    hold_tracker = _PostureHoldTracker()
    press_t = {}
    print(f"[GAMEPAD] Ready -- {pad.name}. Current mode: {robot.modes.mode}. "
          f"Button pressed -> code shown here to fix STAND_BUTTON/"
          f"EMOTE_B_BUTTON/MODE_BUTTON/DISPLAY_BUTTON at the top of this file if needed "
          f"(raw axis events are also shown for the D-pad, see AXIS_HAT0X/Y).")
    while True:
        # select() with a timeout rather than pad.read_loop() (pure
        # blocking): evdev does NOT repeat an ABS event for a stick held
        # still. Without this heartbeat, control_modes.py::STICKS_TIMEOUT_S
        # (0.8s watchdog for a "dead" stream) eventually thinks the gamepad
        # disconnected and re-centers walking even with the stick held at
        # full deflection. The web client doesn't have this problem (it
        # sends sticks continuously at 20Hz, changed or not).
        r, _, _ = select.select([pad.fd], [], [], HEARTBEAT_S)
        if not r:
            _push_sticks(robot, state)
            continue
        for ev in pad.read():


          # ---- Autonomous mode (see autonomy.py) --------------------------
          aut = autonomy.of(robot)
          if aut.active:
              # Rocky drives. The sticks move him without leaving the mode
              # (see autonomy.user_sticks); any button (D-pad included) ->
              # back to manual, except A = STOP (Rocky stops and keeps
              # control) and X = describe. The press has no other effect (no
              # surprise emote).
              if ev.type == ecodes.EV_ABS:
                  if _track_stick(state, ev, ax_info):
                      _push_sticks(robot, state)
                  elif ev.code in (AXIS_HAT0X, AXIS_HAT0Y) and ev.value != 0:
                      write_button_activity()
                      aut.exit("croix manette")
              elif ev.type == ecodes.EV_KEY and ev.value == 1:
                  write_button_activity()
                  if ev.code == AUTONOMY_STOP_BUTTON:
                      aut.halt()
                  elif ev.code == DESCRIBE_BUTTON:
                      aut.describe()   # X: Rocky describes what he sees (he keeps control)
                  else:
                      aut.exit("bouton manette")
              continue
          if (ev.type == ecodes.EV_KEY and ev.code in (AUTONOMY_BUTTON, AUTONOMY_FRESH_BUTTON) and ev.value == 1
                  and hold_tracker.is_held(*AUTONOMY_MODIFIER_HELD)):
              write_button_activity()
              eff = hold_tracker.release(*AUTONOMY_MODIFIER_HELD)
              robot.modes.set_posture_hold(AUTONOMY_MODIFIER_HELD[0], eff)
              aut.enter(fresh=ev.code == AUTONOMY_FRESH_BUTTON)
              continue

          if ev.type == ecodes.EV_ABS:
            moved = False
            if ev.code == AXIS_LX and AXIS_LX in ax_info:
                state["lx"] = norm(ax_info[AXIS_LX], ev.value); moved = True
            elif ev.code == AXIS_LY and AXIS_LY in ax_info:
                state["ly"] = norm(ax_info[AXIS_LY], ev.value); moved = True
            elif ev.code == AXIS_RX and AXIS_RX in ax_info:
                state["rx"] = norm(ax_info[AXIS_RX], ev.value); moved = True
            elif ev.code == AXIS_RY and AXIS_RY in ax_info:
                state["ry"] = norm(ax_info[AXIS_RY], ev.value); moved = True
            elif ev.code == AXIS_HAT0X and ev.value != 0:
                print(f"[GAMEPAD] hat pressed: code={ev.code} value={ev.value}")
                _dpad_gait(robot, "left" if ev.value < 0 else "right")
            elif ev.code == AXIS_HAT0Y and ev.value != 0:
                print(f"[GAMEPAD] hat pressed: code={ev.code} value={ev.value}")
                if ev.value < 0:
                    _dpad_gait(robot, "up")
                else:
                    # D-pad down: toggle "high step for rough terrain"
                    # (set_high_step_test()). A real toggle, not a hold: the
                    # next press turns it off. (The constant-stride-at-low-
                    # speed behavior, control_modes.py::FREQ_LOW_FRACTION, is
                    # now the default and needs no button.)
                    robot.set_high_step_test(not robot.high_step_test)
            elif ev.code not in (AXIS_LX, AXIS_LY, AXIS_RX, AXIS_RY):
                # Safety net: if the D-pad uses an axis code we did not guess
                # (AXIS_HAT0X/Y), it would be silently ignored here (unlike
                # EV_KEY buttons, ALWAYS printed below whatever the code).
                # Print every unknown ABS event.
                print(f"[GAMEPAD] unknown axis: code={ev.code} value={ev.value}")
            if moved:
                _push_sticks(robot, state)
          elif ev.type == ecodes.EV_KEY:
            # Postures while held, like CROSSING_HOLD_BUTTON below: a HELD
            # button, not a toggle (2=autorepeat ignored, otherwise a long
            # hold would flip the state over and over).
            if ev.code in (POSTURE1_LEFT_BUTTON, POSTURE2_LEFT_BUTTON,
                           POSTURE1_RIGHT_BUTTON, POSTURE2_RIGHT_BUTTON) and ev.value in (0, 1):
                side = "left" if ev.code in (POSTURE1_LEFT_BUTTON, POSTURE2_LEFT_BUTTON) else "right"
                which = "1" if ev.code in (POSTURE1_LEFT_BUTTON, POSTURE1_RIGHT_BUTTON) else "2"
                eff = (hold_tracker.press(side, which) if ev.value == 1
                       else hold_tracker.release(side, which))
                robot.modes.set_posture_hold(side, eff)
                print(f"[GAMEPAD] Posture hold {side} -> {eff}")
            # Obstacle crossing while HELD (X): held button, same principle.
            if ev.code == CROSSING_HOLD_BUTTON and ev.value in (0, 1):
                robot.set_crossing_hold(ev.value == 1)
            # "Curious" gesture while HELD (Y), same principle, non-blocking:
            # set_curious_hold() starts its own internal thread on the first
            # press, so no threading.Thread here (unlike EMOTE_BUTTONS below,
            # which stay one-shot presses).
            if ev.code == CURIOUS_HOLD_BUTTON and ev.value in (0, 1):
                robot.set_curious_hold(ev.value == 1)
            if ev.value == 1:   # press
                print(f"[GAMEPAD] button pressed: code={ev.code}")
                # ANY button wakes the eye from idle (see button_activity.py):
                # just a timestamp, no robot action, so done before even
                # knowing which button it is.
                write_button_activity()
                press_t[ev.code] = time.monotonic()
                if ev.code == STAND_BUTTON:
                    threading.Thread(target=_toggle_stand, args=(robot,), daemon=True).start()
                elif ev.code == DISPLAY_BUTTON:
                    _toggle_display()
                elif ev.code in EMOTE_BUTTONS:
                    threading.Thread(target=robot.play_emote, args=(EMOTE_BUTTONS[ev.code],), daemon=True).start()
                elif ev.code == BTN_DPAD_LEFT:
                    _dpad_gait(robot, "left")
                elif ev.code == BTN_DPAD_RIGHT:
                    _dpad_gait(robot, "right")
                elif ev.code == BTN_DPAD_UP:
                    _dpad_gait(robot, "up")
                elif ev.code == BTN_DPAD_DOWN:
                    # Same toggle as the AXIS_HAT0Y convention above, for
                    # pads that expose the D-pad as buttons (see the
                    # AXIS_HAT0X/Y docstring at the top of the file).
                    robot.set_high_step_test(not robot.high_step_test)
            elif ev.value == 0:   # released
                t0 = press_t.pop(ev.code, None)
                if ev.code == MODE_BUTTON and t0 is not None:
                    if time.monotonic() - t0 >= LONG_PRESS_S:
                        robot.modes.pose_reset()
                        print("[GAMEPAD] MODE (long press) -> pose reset to 0")
                    else:
                        # Short press: next screen skin (eye -> hal ->
                        # scanner). Postures 1/2 are reached directly by
                        # holding L1/L2/R1/R2 (see docstring).
                        s = next_skin_name(read_skin_name())
                        write_skin_name(s)
                        print(f"[GAMEPAD] MODE (short press) -> skin '{s}'")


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
        if AXIS_RX not in abs_caps:
            print(f"[GAMEPAD] ⚠️ AXIS_RX (code {AXIS_RX}) missing -- available axes: {list(abs_caps.keys())}")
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
