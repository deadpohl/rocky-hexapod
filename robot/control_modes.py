# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
control_modes.py -- Shared "drive mode" layer for the 8BitDo gamepad and the web UI.

A single stick -> command mapping, regardless of the sender: the evdev bridge
(Bluetooth gamepad on the Pi) and the web UI send the SAME raw sticks (lx, ly,
rx, ry in -1..+1, x+=right, y+=up) and the same events (next mode, pose reset,
arm, estop). The server is the single source of truth for the current mode
(clients display it from telemetry).

Modes (MODE button cycles 1->2->3->1):
  1. "marche" (walk): left = forward/back + strafe (speed proportional to
     stick deflection), right X = rotation (in place if left is released).
     Deadman: sticks released for WALK_DEADMAN_S -> stop.
  2. "posture": left = tilt (X: right=lean right, Y: up=nose up), right =
     body translation (X lateral, Y forward/back).
  3. "posture2": left Y = body height, right X = yaw (clockwise=right).

Pose behavior:
  - in a posture mode, the stick is ABSOLUTE: released -> the axis returns to
    0 ("ephemeral positions");
  - on mode CHANGE, the current pose is FROZEN and KEPT, including while
    walking (checked in sim: the body holds its attitude while walking). To
    keep a tilt: tilt, then press MODE while holding the stick.
  - "pose_reset" (dedicated button) brings all axes back to 0 (slewed, not a
    jump).

Safety:
  - bounded pose slew (POSE_SLEW_MM_S / POSE_SLEW_DEG_S);
  - sticks watchdog: no frame for STICKS_TIMEOUT_S -> sticks to 0 (the robot
    stops if wifi/BT drops). "Legacy" commands from the old UI (/classic,
    event-based) are marked sticky: no timeout, as before;
  - estop: disarms (no frame emitted until "arm") + pose reset to 0.
"""

import time
from math import cos, exp, hypot, pi, radians, sin

from config import (
    LEG_MOUNTS,
    WALK_SPEED_MAX_MMS, WALK_OMEGA_MAX_RADS,
    WALK_STEP_PREF_MM, WALK_STEP_MAX_MM, GAIT_STEP_MAX_MM,
    WALK_ROT_MAX_DEG, GAIT_ROT_MAX_DEG, POSE_FILTER_TAU_S,
    WALK_CADENCE_MIN_HZ, WALK_CADENCE_MAX_HZ,
    WALK_DEADMAN_S, STICKS_TIMEOUT_S,
    POSE_DX_MAX_MM, POSE_DY_UP_MM, POSE_DY_DOWN_MM, POSE_DZ_MAX_MM,
    POSE_ROLL_MAX_DEG, POSE_PITCH_MAX_DEG, POSE_YAW_MAX_DEG,
    POSE_SLEW_MM_S, POSE_SLEW_DEG_S, BODY_ROLL_TRIM_DEG, BODY_PITCH_TRIM_DEG,
    COMMAND_DEADZONE, GAIT_SWING_RATIOS, GAIT_STEP_HEIGHT_MM, STEP_HEIGHT_DEFAULT,
    CROSSING_MIN_SWING_DURATION_S, GAIT_RADIAL_AMPLITUDE_MM, TURBO_GAITS,
)
from command_filter import CommandFilter

MODES = ("marche", "posture", "posture2")

# ── Anti-slip cadence/speed law, shared with the sim's gait module so that
# the web drive (which used to be tripod-only in practice, the naive formula
# never depended on gait) and the gamepad both get the same fix: without it,
# wiring the gamepad into this module would bring back the metachronal slip
# already fixed elsewhere.
MIN_SWING_DURATION_S = 0.20

# Per-gait MINIMUM swing duration (default = MIN_SWING_DURATION_S above).
# The normal cadence ceiling (derived from sr/MIN_SWING_DURATION_S) lets the
# swing window shrink to 0.20s at max speed, which can be too short for
# smooth motion on this hardware (the PCA9685 has a 12-bit PWM resolution,
# much coarser than an RP2040's PIO -- a plausible but unconfirmed factor).
# Giving metachronal a longer minimum swing duration also slows its speed
# cap (gait_speed_cap derives from it), trading top speed for smoothness.
GAIT_MIN_SWING_DURATION_S = {
    # Tuned on real hardware in lock-step with GAIT_STEP_MAX_MM["metachronal"]
    # (config.py): each step up in step amplitude kept the ratio
    # step_max/min_swing_duration (hence gait_speed_cap) roughly constant,
    # until a later pass confirmed real headroom once the gait's shape felt
    # "organic" (high amplitude + low lift height) and raised speed on
    # purpose. Final value confirmed smooth (no jerk) after the swing
    # trajectory fix (Hermite blend, see compute_foot_position_velocity in
    # gait.py) removed slip that had forced this floor tighter than needed.
    "metachronal": 0.34,
    # tetrapod: without an entry here it inherited the generic floor
    # (0.20s), which with swing_ratio=1/3 lets the real swing window shrink
    # to 0.20s at max speed -- the same value that made metachronal jerky
    # before its floor was raised (see above). 0.35 is a conservative
    # starting point (cadence ceiling (1/3)/0.35 ~= 0.95Hz), not yet tuned
    # against real-hardware feedback the way metachronal was.
    "tetrapod": 0.35,
}


def min_swing_duration(gait):
    return GAIT_MIN_SWING_DURATION_S.get(gait, MIN_SWING_DURATION_S)


FREQ_LOW_FRACTION = 0.15   # starting cadence (near-zero stick), as a
# fraction of the gait's ceiling -- see cadence_hz for the reasoning. A
# higher fraction (2/3) was tried first: it kept tripod cadence well under
# its ceiling for most of the stick range, giving a lower felt speed and
# ~2x more simulated slip (lower cadence at a given speed means a bigger
# step, which degrades real servo tracking). Lowered to 0.15 after real
# feedback that walking slowly looked like marching in place (tripod/
# tetrapod, the only gaits affected by the progressive law below --
# metachronal etc. already keep an almost constant step shape by
# construction). At near-zero stick, cadence now drops toward
# WALK_CADENCE_MIN_HZ instead of ~2/3 of the ceiling: since
# step_length = vx*(1-swing_ratio)/freq (see gait.py), a lower cadence at a
# given vx mechanically means a bigger stride for the same net speed,
# instead of the old small fast step. Confirmed on real hardware: removes
# the marching-in-place look, no slip issue seen in testing so far, but
# worth watching on less favorable terrain.


def cadence_hz(vx, vz, omega, gait):
    """Cadence law, split per gait depending on whether it has step-amplitude
    budget beyond WALK_STEP_PREF_MM.

    Background: a single progressive cadence law (frequency rising with the
    command, see FREQ_LOW_FRACTION) was first applied to all gaits, to fix
    tripod where amplitude was capping at 54mm out of 100mm possible -- a
    real waste of budget. But metachronal never had that problem: its
    step_max (60mm) already equals WALK_STEP_PREF_MM, so the old formula
    wasted no budget there. Applying the progressive law to metachronal too
    broke its look: before, metachronal already reached its MAX amplitude
    (step_max) at ~20% of stick travel, and ONLY cadence varied with speed --
    a CONSTANT step shape (always the same big arc), just faster or slower.
    That constant shape is what gives metachronal its smooth "continuous
    wave" look; forcing it through the progressive law broke that.

    Fix: branch on whether the gait has amplitude budget beyond
    WALK_STEP_PREF_MM. If not (metachronal) -> historical formula unchanged
    (cadence carries all the speed variation, step shape stays constant). If
    yes (tripod) -> progressive law (frequency rising with the command from
    freq_low to ceiling, see FREQ_LOW_FRACTION), to use the amplitude budget
    without wasting it while keeping a perceptible cadence change."""
    v_leg_max = 0.0
    for mx, mz, *_ in LEG_MOUNTS:
        v_leg_max = max(v_leg_max, hypot(vx + omega * mz, vz - omega * mx))
    sr = GAIT_SWING_RATIOS.get(gait, 0.5)
    max_freq_for_swing = sr / min_swing_duration(gait)
    ceiling = min(WALK_CADENCE_MAX_HZ, max_freq_for_swing)
    step_max = gait_step_max_cap(gait)

    # Rotational counterpart of freq_noslip (below): without it, this module
    # raised cadence so that TRANSLATION amplitude fits step_max, but had no
    # equivalent to keep the ANGULAR sweep within rot_max. The angular budget
    # was then enforced downstream, in gait.py, by cutting omega -- a
    # rotation silently slower than commanded instead of an adapted cadence.
    # Measured impact on tripod once FREQ_LOW_FRACTION was lowered (longer
    # stance, bigger sweep): 27.0deg -> 41.7deg swept for a 22deg budget, so
    # effective omega dropped to 0.65x commanded (down to 0.58x at mid
    # stick) -- the cause of "rotation is much slower than before" seen in
    # testing.
    # Derivation, same as freq_noslip: sweep = omega*t_stance =
    # omega*(1-sr)/freq, and we want sweep <= rot_max, so
    # freq >= omega*(1-sr)/rot_max (in radians).
    rot_max_rad = radians(gait_rot_max_cap(gait))
    freq_rot = (abs(omega) * (1.0 - sr) / rot_max_rad) if rot_max_rad > 1e-9 else 0.0

    if step_max <= WALK_STEP_PREF_MM * 1.05:
        # No amplitude budget wasted by the historical formula -- ORIGINAL
        # behavior, unchanged. Cadence carries all the speed variation, step
        # shape stays almost constant (metachronal's "wave" look depends
        # directly on this).
        base = v_leg_max / WALK_STEP_PREF_MM
        scaled = base * (sr / 0.5)
        freq_noslip = v_leg_max * (1.0 - sr) / WALK_STEP_PREF_MM
        return max(WALK_CADENCE_MIN_HZ,
                   min(ceiling, max(scaled, freq_noslip, freq_rot)))

    # Real amplitude budget (step_max) > historical comfort reference
    # (WALK_STEP_PREF_MM) -- the historical formula would waste the
    # difference (tripod: 54mm capped out of 100mm possible). Progressive
    # frequency: freq_low (near-zero stick) -> ceiling (max speed), so
    # cadence AND amplitude grow together with the command.
    v_cap = gait_speed_cap(gait)
    scale = min(1.0, v_leg_max / v_cap) if v_cap > 1e-6 else 0.0
    freq_low = ceiling * FREQ_LOW_FRACTION
    freq_natural = freq_low + (ceiling - freq_low) * scale
    freq_noslip = v_leg_max * (1.0 - sr) / step_max if step_max else 0.0
    # Final floor = min(WALK_CADENCE_MIN_HZ, freq_low), not
    # WALK_CADENCE_MIN_HZ alone. Reason: metachronal is in this progressive
    # branch (step_max=130mm > WALK_STEP_PREF_MM*1.05), so its own freq_low
    # (~0.073Hz) is already sized for its cadence ceiling (~0.49Hz, well
    # below tripod's ~1.2Hz) -- but the ABSOLUTE floor WALK_CADENCE_MIN_HZ
    # (0.15Hz), set without accounting for low-ceiling gaits, was clamping
    # freq to 0.15Hz over the whole 0-15% stick range, so step_length
    # (proportional to vx/freq) grew linearly with vx in that range: the
    # robot marched in place with a growing stride instead of a normal
    # small step. Tripod, whose freq_low (~0.18Hz) already exceeds
    # WALK_CADENCE_MIN_HZ, is unaffected by this fix -- it can only lower
    # the floor for a gait whose freq_low is already under 0.15Hz, never
    # raise it elsewhere.
    return max(min(WALK_CADENCE_MIN_HZ, freq_low),
               min(ceiling, max(freq_natural, freq_noslip, freq_rot)))


def gait_step_max_cap(gait):
    """Step amplitude cap (mm) per gait -- see config.py::GAIT_STEP_MAX_MM
    for the full reasoning (L2/R2 slip in metachronal). Gaits absent from
    the dict use WALK_STEP_MAX_MM."""
    return GAIT_STEP_MAX_MM.get(gait, WALK_STEP_MAX_MM)


def gait_rot_max_cap(gait):
    """ANGULAR amplitude cap (degrees swept by the body during one stance
    phase) per gait -- a budget SEPARATE from the step's, see config.py::
    GAIT_ROT_MAX_DEG."""
    return GAIT_ROT_MAX_DEG.get(gait, WALK_ROT_MAX_DEG)


def gait_omega_cap(gait):
    """Rotation speed cap (rad/s) to stay within the gait's angular budget --
    counterpart of gait_speed_cap() for translation. Bounds omega UPSTREAM
    (at the source, in update()) instead of letting gait.py catch it after
    the fact -- that used to be the whole cause of "walking forward turns
    into spinning in place" (a commanded omega far beyond what's achievable
    crushed forward speed through the shared correction factor). Derived
    from the gait's cadence ceiling, like gait_speed_cap."""
    sr = GAIT_SWING_RATIOS.get(gait, 0.5)
    ceiling = min(WALK_CADENCE_MAX_HZ, sr / min_swing_duration(gait))
    t_stance = (1.0 - sr) / ceiling if ceiling else 0.0
    if t_stance <= 0:
        return WALK_OMEGA_MAX_RADS
    omega_env = radians(gait_rot_max_cap(gait)) / t_stance
    return min(WALK_OMEGA_MAX_RADS, omega_env)


def gait_speed_cap(gait):
    """Linear speed cap (mm/s) to stay within the slip-free envelope. Derives
    from gait_step_max_cap(gait), not a global WALK_STEP_MAX_MM: a gait whose
    amplitude is capped must see its speed drop accordingly, otherwise the
    feet travel less distance than the body and slip becomes unavoidable
    (see config.py::GAIT_STEP_MAX_MM)."""
    sr = GAIT_SWING_RATIOS.get(gait, 0.5)
    ceiling = min(WALK_CADENCE_MAX_HZ, sr / min_swing_duration(gait))
    v_env = gait_step_max_cap(gait) * ceiling / (1.0 - sr)
    return min(WALK_SPEED_MAX_MMS, v_env)


def turbo_params(gait, tb):
    """Turbo (config.TURBO_GAITS), blend tb 0..1: (speed factor, cadence
    factor, step cap in mm, lift in mm), or None if there is nothing to do."""
    t = TURBO_GAITS.get(gait)
    if not t or tb <= 0.0:
        return None
    tb = min(1.0, tb)
    sr = GAIT_SWING_RATIOS.get(gait, 0.5)
    f_norm = min(WALK_CADENCE_MAX_HZ, sr / min_swing_duration(gait))
    v_norm = gait_speed_cap(gait)
    v_turbo = t["step_mm"] * t["freq_hz"] / (1.0 - sr)
    k_v = 1.0 + tb * (v_turbo / v_norm - 1.0)
    k_f = 1.0 + tb * (t["freq_hz"] / f_norm - 1.0)
    return k_v, k_f, gait_step_max_cap(gait) * k_v / k_f, t["lift_mm"]


def crossing_freq_cap(gait, cb):
    """Frequency cap (Hz) during crossing mode (cb=blend 0..1, see
    main.py::control_step::_crossing_blend) -- guarantees a real swing time
    long enough for CROSSING_STEP_HEIGHT_MM (which intentionally ignores
    gait_step_height_cap, see config.py), independent of the current gait's
    normal min_swing_duration -- which was never sized for that height
    (tripod for example has no entry in GAIT_MIN_SWING_DURATION_S, unlike
    metachronal). Without this, tripod would try to lift a leg before the
    previous trio had fully landed, causing the body to rock.

    The effective floor is max(the gait's normal floor, CROSSING_MIN_
    SWING_DURATION_S), blended progressively with cb -- so it can NEVER
    reduce a floor already guaranteed by a gait (no regression risk on
    metachronal, which already has 0.50s for other reasons). cb<=0 -> no
    restriction (the gait's normal cap, unchanged outside crossing mode)."""
    if cb <= 0:
        return float("inf")
    sr = GAIT_SWING_RATIOS.get(gait, 0.5)
    normal_dur = min_swing_duration(gait)
    target_dur = max(normal_dur, CROSSING_MIN_SWING_DURATION_S)
    eff_dur = normal_dur + cb * (target_dur - normal_dur)
    if eff_dur <= 0:
        return float("inf")
    return sr / eff_dur


def gait_step_height_cap(gait):
    """Lift height cap (mm) per gait -- see config.py::GAIT_STEP_HEIGHT_MM
    for the full reasoning. Gaits absent from the dict (tripod, ripple) have
    no reduced cap: STEP_HEIGHT_DEFAULT stays the only bound (via the web
    slider, see set_step_height, already clamped to that same default)."""
    return GAIT_STEP_HEIGHT_MM.get(gait, STEP_HEIGHT_DEFAULT)


def gait_radial_amplitude(gait):
    """Radial excursion during swing (mm) per gait -- see config.py::
    GAIT_RADIAL_AMPLITUDE_MM for the full reasoning (moved from a single
    constant to a per-gait dict after a real regression on tetrapod/
    metachronal, which had never been tuned for this term). Default is 0.0,
    not a WALK_*-like fallback: a gait absent from the dict was never
    validated with this term, so the historical behavior stays unchanged by
    default -- explicit opt-in required, unlike the other gait_*_cap
    functions which fall back to a non-zero global value."""
    return GAIT_RADIAL_AMPLITUDE_MM.get(gait, 0.0)

# ── "Hula hoop": circular body oscillation, ON TOP of the current pose
# (whichever mode is active). Translation = body tracing a horizontal
# circle; tilt = body tilting in a circle (roll/pitch 90deg out of phase,
# "cone" effect). Works at a standstill AND while walking (adds to self.pose,
# does not replace it).
HULA_TRANS_RADIUS_MM = 20.0
HULA_TRANS_PERIOD_S = 3.0
HULA_TILT_DEG = 8.0
HULA_TILT_PERIOD_S = 3.0
# Entry/exit ramp: toggling hula used to apply the full oscillation at once,
# at WHATEVER phase of the cycle (not necessarily 0), causing up to 20mm of
# position jump and 8deg of angle jump (measured). self._hula_blend (0..1
# per trans/tilt axis) follows the ON/OFF state with this ramp; the
# oscillation amplitude is multiplied by it.
HULA_BLEND_TAU_S = 0.35

# ── Left/right sway (roll only), for dancing to music (see set_dance): same
# entry/exit ramp as hula, adjustable period (matched to the PC's tempo),
# continuous phase (a tempo change does not make the body jump).
SWAY_ROLL_DEG = 8.0
SWAY_PITCH_DEG = 6.0      # forward/back "nod"
SWAY_PERIOD_MIN_S = 0.8
SWAY_PERIOD_MAX_S = 3.0

# ── "Alive" idle animation -- autonomous micro-sway while the robot is
# standing, armed, and has been still for a while (no walking, no stick), to
# give an impression of presence rather than a robot frozen between actions.
# Stops as soon as a real command arrives (never conflicts with driving),
# does not stack with hula (already a motion effect). Amplitudes are
# deliberately subtle -- a "breathing" look, not an eye-catching movement.
IDLE_THRESHOLD_S = 4.0    # seconds without stick activity before it starts
IDLE_ROLL_DEG = 1.0
IDLE_PITCH_DEG = 0.8
IDLE_DY_MM = 2.5
IDLE_PERIOD_S = 4.0

# ── Rocky's breathing -- autonomous mode only (see autonomy.enter,
# self.breathe), at rest (same condition as the idle animation above). Half
# the amplitude and slower than it, and with an entry/exit fade
# (BREATHE_BLEND_TAU_S): the idle animation above, found a bit jarring,
# started and stopped abruptly. The body rises and falls, the nose follows a
# little, and a slower roll avoids a metronome-like feel.
BREATHE_DY_MM = 1.5
BREATHE_PITCH_DEG = 0.4
BREATHE_ROLL_DEG = 0.4
BREATHE_PERIOD_S = 5.0
BREATHE_BLEND_TAU_S = 1.0

# ── Rocky expressiveness overlays (see set_lean and inhale) -- autonomous
# mode only, slewed like the look overlay (never a jump):
# - inhale before speaking: the body rises a little, the nose follows, then
#   settles back down during the first words;
# - lean back when the camera gets close (personal space): body back, nose
#   slightly up; or forward, to look at what's being shown;
# - lateral tilt (mirrors a tilted head);
# - attention startle when called: a short, sharp inhale;
# - laugh: a few small body bounces that decay.
INHALE_DY_MM = 4.0
INHALE_PITCH_DEG = 1.2
INHALE_RISE_S = 0.5
INHALE_FALL_S = 0.9
INHALE_MIN_S = 0.15     # ramp bounds requested by the PC side
INHALE_MAX_AMP = 1.5
LEAN_ROLL_MAX_DEG = 8.0
LEAN_BACK_MM = 20.0     # backward (back 1) same magnitude as forward (back -1)
LEAN_BACK_PITCH_DEG = 4.0   # backward only
# Emotion posture: body higher or lower, nose up or down (sad: slumped, nose
# down; amazed: nose up...).
LEAN_HEIGHT_MM = 8.0
LEAN_NOSE_DEG = 5.0
# Rocky can request up to this fraction (emotions made 1.5x more
# pronounced): 12deg, 32mm, 13mm, 8deg at most, well under the manual pose
# bounds (POSE_*_MAX, final clamp).
LEAN_MAX_FRAC = 1.6
LAUGH_DY_MM = 3.0
LAUGH_PITCH_DEG = 0.6
LAUGH_PERIOD_S = 0.28
LAUGH_COUNT = 4

# Legend shown by clients (the web UI reads it from telemetry to stay in
# sync with the server, the single source of truth).
MODE_LEGENDS = {
    "marche":   {"left": "avance/recule + strafe", "right": "rotation"},
    "posture":  {"left": "inclinaison (roulis/tangage)", "right": "translation du corps"},
    "posture2": {"left": "hauteur du corps", "right": "lacet (pivot du corps)"},
}

_POSE_KEYS = ("dx", "dy", "dz", "roll", "pitch", "yaw")

# Delay before re-reading the raw stick after releasing a posture trigger
# (L1/L2/R1/R2, see set_posture_hold). Without it: press, move the stick, it
# takes a posture, release the button so it keeps the posture -- but the
# stick is still deflected and the robot moves. Cause: on release, that
# stick instantly switches back to the current mode's mapping (typically
# "marche"), which then reads the still-deflected stick -> unwanted motion.
# During POSTURE_RELEASE_GRACE_S after release, that stick is ignored
# (forced to 0) while the user recenters it -- the already-frozen pose
# (self.pose) is not affected, only the raw stick READING is cut.
POSTURE_RELEASE_GRACE_S = 0.5


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _dz(v):
    """PROGRESSIVE dead zone on a raw stick axis.

    The output now starts at 0.0 AT THE THRESHOLD (then rises to 1.0 at full
    deflection) instead of jumping straight to the raw value. The old hard
    cutoff used to inject COMMAND_DEADZONE (5% of the range) instantly on
    crossing the threshold -- and since step amplitude is proportional to
    commanded speed (see gait.py::step_length), that 5% was already worth
    ~39mm of stride appearing in ONE tick in metachronal (low cadence), so
    the step anchor jumped under feet already planted. Measured: 35mm
    (tripod) to 50mm (metachronal) of forced slip just from crossing the
    threshold.

    Full deflection still maps to 1.0 (no loss of max speed/amplitude), and
    the dead zone still does its anti-drift job at rest -- only the
    DISCONTINUITY at the threshold is gone. Also applies to posture mappings
    (same sticks): same benefit, a pose that starts smoothly instead of
    jumping to 5% of its limit.

    Warning: since the output can now be arbitrarily small just past the
    threshold, any consumer that re-applies a dead zone of the same size
    would undo this fix (and make it worse) -- see ControlModes.__init__,
    which builds its CommandFilter with deadzone=0.0 for this exact
    reason."""
    a = abs(v)
    if a < COMMAND_DEADZONE:
        return 0.0
    scaled = (a - COMMAND_DEADZONE) / (1.0 - COMMAND_DEADZONE)
    return scaled if v > 0 else -scaled


class ControlModes:
    def __init__(self):
        self.mode = "marche"
        self.armed = True
        self.force_walk = False     # compat with the classic UI (explicit start/stop)
        self._sticks = {"lx": 0.0, "ly": 0.0, "rx": 0.0, "ry": 0.0}
        self._sticks_t = 0.0        # timestamp of the last sticks frame (stream)
        self._sticky = False        # True = legacy event-based command (no timeout)
        self._last_walk_input = 0.0
        self.pose = {k: 0.0 for k in _POSE_KEYS}          # current pose (slewed)
        self._pose_target = {k: 0.0 for k in _POSE_KEYS}  # target written by the sticks
        # Postures on trigger hold -- replaces cycling through the MODE
        # button to reach the posture/posture2 mappings:
        # {"left": None|"1"|"2", "right": None|"1"|"2"}. "1" = "posture" mode
        # mapping (roll/pitch on left, dz/dx on right), "2" = "posture2" mode
        # mapping (dy on left, yaw on right) -- applied to the stick
        # concerned INDEPENDENTLY of self.mode, which keeps its normal role
        # on the OTHER stick (e.g. L2 held during "marche" mode -> left
        # stick drives roll/pitch, right stick keeps turning the robot
        # normally). Priority when both buttons on the same side are held
        # together is resolved by the caller (gamepad_bridge.py, last button
        # pressed wins), see set_posture_hold().
        self._posture_hold = {"left": None, "right": None}
        # Monotonic timestamp until which that side's stick must be ignored
        # after a trigger release -- see POSTURE_RELEASE_GRACE_S and
        # set_posture_hold(). 0.0 = no active neutralization.
        self._posture_release_until = {"left": 0.0, "right": 0.0}
        # deadzone=0.0: the input has ALREADY gone through _dz() (progressive
        # dead zone). Letting the filter re-apply its own (COMMAND_DEADZONE
        # by default) would clamp to 0 the whole range just above the
        # threshold -- exactly the discontinuity _dz() just removed, worse
        # (effective threshold nearly doubled).
        self._filter = CommandFilter(deadzone=0.0)        # smoothing of walk speeds
        self.hula = {"trans": False, "tilt": False}
        # Blended hula amplitude (0..1 per axis), see HULA_BLEND_TAU_S.
        self._hula_blend = {"trans": 0.0, "tilt": 0.0}
        # Sway (see SWAY_* and set_dance): active, period, phase, ramp.
        self.sway = False
        self._sway_axis = "roll"    # "roll" (sway) or "pitch" (nod)
        self._sway_period = 2.0
        self._sway_phase = 0.0
        self._sway_blend = 0.0
        self._sway_amp = 1.0
        # Automatic backward tilt during manual look (Rocky's
        # autonomous mode, see set_look) -- "plant yourself and look at
        # someone face to face". Target 0/POSE_PITCH_MAX_DEG, slewed like the
        # rest of the pose (no abrupt jump); overlay on pose_out (like hula)
        # so it does not overwrite self.pose -- on release, the pose resumes
        # exactly where it was.
        self._look_tilt = 0.0
        self._look_tilt_target = 0.0
        # Body yaw driven by the right stick during L2 (replaces the old
        # direct control of the eye by this stick, see set_look()):
        # PROPORTIONAL to rx (not just 0/max like tilt), same mapping as the
        # right stick in posture2 mode (self._pose_target["yaw"] = rx *
        # POSE_YAW_MAX_DEG) but as an overlay (does not overwrite
        # self.pose/self._pose_target, so any mode can be active underneath,
        # including "marche": feet walk normally while the body yaws on top).
        self._look_yaw = 0.0
        self._look_yaw_target = 0.0
        # Current pose rates (unit/tick) -- state of the bounded-acceleration
        # profile, see update().
        self._pose_rate = {k: 0.0 for k in _POSE_KEYS}
        self._look_tilt_rate = 0.0
        self._look_yaw_rate = 0.0
        # Continuous clock shared by hula and the idle animation (advances
        # every tick, walking or not, see update()).
        self._anim_phase = 0.0
        self._last_activity_t = time.monotonic()  # see IDLE_THRESHOLD_S in update()
        # DISABLED by default (found a bit distracting on first real test).
        # Still available via toggle_idle_anim() (dedicated button). Unrelated
        # to the HAL/eye idle behavior (display/behaviors.py::HalBehavior) --
        # a separate state machine, never read or modified here -- which
        # keeps running normally regardless of this state.
        self.idle_anim_enabled = False
        self.breathe = False          # Rocky's breathing (autonomous mode), see BREATHE_*
        # Cut from the PC side (rocky_breathe: each Rocky behavior can be
        # disabled independently); keeps its state across sessions.
        self.breathe_allowed = True
        self._breathe_blend = 0.0
        # Rocky overlays (see set_lean, inhale): targets, positions, rates
        self._lean_target = {"roll": 0.0, "dx": 0.0, "dy": 0.0, "pitch": 0.0}
        self._lean = {"roll": 0.0, "dx": 0.0, "dy": 0.0, "pitch": 0.0}
        self._lean_rate = {"roll": 0.0, "dx": 0.0, "dy": 0.0, "pitch": 0.0}
        self._inhale_t0 = None
        self._inhale_shape = (INHALE_RISE_S, INHALE_FALL_S, 1.0)
        self._laugh_t0 = None
        self.walking = False   # updated by update(), see is_neutral()

    def is_neutral(self, pose_eps=1.0):
        """True if the body is in a neutral position AND still: no walking in
        progress, no 6DOF pose applied (roll/pitch/dx/dy/dz/yaw), no hula, no
        manual look (tilt/yaw overlay). Required before playing an emote (see
        main.py::play_emote): an emote assumes the "grounded" legs are at
        rest_pose(); if the body is in another posture (or walking), that
        assumption is false and switching to the emote would jump violently,
        which is avoided everywhere else (staged stand_up/sit_down, see
        startup.py). Simpler and safer than computing an intermediate
        transition point for a case that does not need one."""
        if self.walking:
            return False
        if self.hula["trans"] or self.hula["tilt"]:
            return False
        if self._sway_blend > 0.01:
            return False
        if abs(self._look_tilt) > 0.5 or abs(self._look_yaw) > 0.5:
            return False
        now = time.monotonic()
        if any(abs(v) > 0.5 for v in self._lean.values()) or self._inhaling(now) or self._laughing(now):
            return False
        return all(abs(v) <= pose_eps for v in self.pose.values())

    # ---- Inputs (called by the web server / the gamepad bridge) --------------
    def set_sticks(self, lx, ly, rx, ry, sticky=False):
        self._sticks = {
            "lx": _clamp(float(lx), -1, 1), "ly": _clamp(float(ly), -1, 1),
            "rx": _clamp(float(rx), -1, 1), "ry": _clamp(float(ry), -1, 1),
        }
        self._sticks_t = time.monotonic()
        self._sticky = sticky

    def get_sticks(self):
        """Current raw sticks (as received by set_sticks, BEFORE the dead
        zone internal to update()) -- used to derive `lr` (left/right
        direction shown by the HAL9000 eye, see robot_activity.py),
        independent of the active mode."""
        return dict(self._sticks)

    def next_mode(self):
        self.mode = MODES[(MODES.index(self.mode) + 1) % len(MODES)]
        # The target pose stays frozen as-is: this is what lets "press MODE
        # while holding the stick" keep a pose across the mode change.
        return self.mode

    def set_mode(self, mode):
        if mode in MODES:
            self.mode = mode

    def pose_reset(self):
        self._pose_target = {k: 0.0 for k in _POSE_KEYS}

    def toggle_hula(self, which):
        """which = 'trans' or 'tilt'. Returns the new state (True=ON)."""
        self.hula[which] = not self.hula[which]
        return self.hula[which]

    def set_look(self, active, rx=0.0, tilt=1.0):
        """"Manual look" (used by Rocky, see autonomy.py):
        active=True always tilts the body backward ("plant yourself and look
        at someone face to face") while the right stick (rx) drives the body
        YAW (like the right stick in posture2 mode, feet fixed) instead of
        the eye's look direction -- the eye becomes autonomous during this
        time (stays nearly straight with small erratic glances, see
        display/behaviors.py, read via eye_look.py, no longer driven directly
        by rx).

        tilt (driven by Rocky via server.py): fraction 0..1 of the tilt
        ("raise the nose a little"). Default 1.0 = original behavior."""
        tilt = _clamp(float(tilt), 0.0, 1.0)
        self._look_tilt_target = POSE_PITCH_MAX_DEG * tilt if active else 0.0
        self._look_yaw_target = (rx * POSE_YAW_MAX_DEG) if active else 0.0

    def set_lean(self, roll=0.0, back=0.0, height=0.0, nose=0.0):
        """Rocky overlay: roll -1..1 of LEAN_ROLL_MAX_DEG (+ = lean left, same
        as the pose), back -1..1 = torso backward (LEAN_BACK_MM, nose up by
        LEAN_BACK_PITCH_DEG) or forward (negative, nose flat), height -1..1
        of LEAN_HEIGHT_MM, nose -1..1 of LEAN_NOSE_DEG (+ = up). Overlay,
        reset to 0 when leaving autonomous mode."""
        roll, back, height, nose = (_clamp(float(v), -LEAN_MAX_FRAC, LEAN_MAX_FRAC) for v in (roll, back, height, nose))
        self._lean_target = {"roll": roll * LEAN_ROLL_MAX_DEG, "dx": -back * LEAN_BACK_MM,
                             "dy": height * LEAN_HEIGHT_MM,
                             "pitch": max(back, 0.0) * LEAN_BACK_PITCH_DEG + nose * LEAN_NOSE_DEG}


    def inhale(self, rise_s=INHALE_RISE_S, fall_s=INHALE_FALL_S, amp=1.0):
        """Rocky is about to speak: an inhale (see INHALE_*). Shorter and
        sharper (rise_s, amp): the attention startle when called."""
        self._inhale_shape = (_clamp(float(rise_s), INHALE_MIN_S, 2.0), _clamp(float(fall_s), INHALE_MIN_S, 3.0),
                              _clamp(float(amp), 0.0, INHALE_MAX_AMP))
        self._inhale_t0 = time.monotonic()

    def laugh(self):
        """Rocky laughs along: LAUGH_COUNT small bounces."""
        self._laugh_t0 = time.monotonic()

    def _inhaling(self, now):
        rise, fall, _ = self._inhale_shape
        return self._inhale_t0 is not None and 0.0 <= now - self._inhale_t0 < rise + fall

    def _laughing(self, now):
        return self._laugh_t0 is not None and 0.0 <= now - self._laugh_t0 < LAUGH_COUNT * LAUGH_PERIOD_S

    def _inhale_env(self, now):
        """0..amp: rises during rise, falls during fall (cos^2)."""
        if not self._inhaling(now):
            return 0.0
        rise, fall, amp = self._inhale_shape
        t = now - self._inhale_t0
        if t < rise:
            return amp * sin(pi / 2 * t / rise) ** 2
        return amp * cos(pi / 2 * (t - rise) / fall) ** 2

    def _laugh_env(self, now):
        """0..1: one bounce per LAUGH_PERIOD_S (sin^2), shrinking each time."""
        if not self._laughing(now):
            return 0.0
        t = now - self._laugh_t0
        return sin(pi * t / LAUGH_PERIOD_S) ** 2 * (1.0 - t / (LAUGH_COUNT * LAUGH_PERIOD_S))

    def set_posture_hold(self, side, which):
        """side in {"left","right"}, which in {None,"1","2"} -- see __init__
        for the semantics. The caller (gamepad_bridge.py) already resolves
        priority between buttons on the same side before calling this (last
        pressed wins); this just applies the state received.

        Transition held->released (which becomes None) starts the
        neutralization of THIS stick for POSTURE_RELEASE_GRACE_S (see its
        docstring), giving the user time to recenter the stick before the
        current mode's mapping reads it again."""
        if self._posture_hold[side] is not None and which is None:
            self._posture_release_until[side] = time.monotonic() + POSTURE_RELEASE_GRACE_S
        self._posture_hold[side] = which

    def toggle_hula_both(self):
        """Toggles trans+tilt TOGETHER, a single button (combining both looks
        better than either alone). If one of the two is already ON
        (possible inconsistent state from an old separate toggle), the press
        resets both to OFF rather than desyncing them further -- otherwise a
        standard toggle (off->on or on->off together)."""
        new_state = not (self.hula["trans"] or self.hula["tilt"])
        self.hula["trans"] = new_state
        self.hula["tilt"] = new_state
        return new_state

    def set_dance(self, style, period_s=2.0, amp=1.0):
        """Rocky's dance: style "hula" (circle, see toggle_hula_both), "sway"
        (left/right), "nod" (forward/back) -- period clamped to
        SWAY_PERIOD_* -- or None (stop, with the usual ramp).

        amp: fraction of the amplitude (0.1..1), for Rocky's small nod while
        talking. A sway that starts (not already running) begins nose down,
        like a "yes"."""
        on_hula = style == "hula"
        self.hula["trans"] = self.hula["tilt"] = on_hula
        self.sway = style in ("sway", "nod")
        if self.sway:
            self._sway_axis = "pitch" if style == "nod" else "roll"
            self._sway_period = _clamp(float(period_s), SWAY_PERIOD_MIN_S, SWAY_PERIOD_MAX_S)
            self._sway_amp = _clamp(float(amp), 0.1, 1.0)
            if self._sway_blend < 0.05:
                self._sway_phase = pi   # sin decreases first: nose goes down

    def toggle_idle_anim(self):
        """Toggles the "alive" idle animation (micro-sway at idle, see IDLE_*
        and the block in update()). Disabled by default (found a bit
        distracting on first real test). Returns the new state (True=ON)."""
        self.idle_anim_enabled = not self.idle_anim_enabled
        return self.idle_anim_enabled

    def arm(self):
        self.armed = True

    def estop(self):
        """Disarms (no more frames emitted) -- the relax is handled by Hexapod."""
        self.armed = False
        self.force_walk = False
        self._sticks = {k: 0.0 for k in self._sticks}
        self._last_walk_input = 0.0   # otherwise a re-arm within the deadman
                                      # window after an estop while walking
                                      # would resume walking immediately
        self._filter.reset()
        self.pose_reset()
        # The CURRENT pose also jumps to 0: on re-arm we restart from a known
        # neutral posture (the firmware handles the staged exit from relax).
        self.pose = {k: 0.0 for k in _POSE_KEYS}
        # Pose rates are also reset to zero, otherwise the bounded-
        # acceleration profile would restart with the momentum from before
        # the estop.
        self._pose_rate = {k: 0.0 for k in _POSE_KEYS}
        self._look_tilt_rate = 0.0
        self._look_yaw_rate = 0.0
        # If L2 (manual look) was held during the estop, re-arming used to
        # restart with up to POSE_PITCH_MAX_DEG/POSE_YAW_MAX_DEG of residual
        # (target AND current position), instead of a neutral posture like
        # the rest of the pose.
        self._look_tilt = self._look_tilt_target = 0.0
        self._look_yaw = self._look_yaw_target = 0.0
        self._lean_target = {k: 0.0 for k in self._lean_target}
        self._lean = {k: 0.0 for k in self._lean}
        self._lean_rate = {k: 0.0 for k in self._lean_rate}
        self._inhale_t0 = self._laugh_t0 = None
        self._posture_hold = {"left": None, "right": None}
        self.hula = {"trans": False, "tilt": False}
        self._hula_blend = {"trans": 0.0, "tilt": 0.0}
        self.sway = False
        self._sway_blend = 0.0

    # ---- Tick (called by Hexapod.control_step) --------------------------------
    def update(self, dt, gait, speed_scale=1.0):
        """Returns this tick's commands: dict armed/walk/vx/vz/omega/freq/pose.

        gait: needed for the anti-slip cadence/speed law (cadence_hz/
        gait_speed_cap, see the module header) -- without it, cadence would
        depend ONLY on commanded speed, never on gait, reproducing the
        metachronal slip already fixed elsewhere."""
        now = time.monotonic()
        self._anim_phase += dt   # advances continuously, walking or not, for a smooth circle

        # Watchdog: link lost -> sticks to 0 (except sticky legacy commands)
        s = self._sticks
        if not self._sticky and now - self._sticks_t > STICKS_TIMEOUT_S:
            s = {k: 0.0 for k in s}

        lx, ly = _dz(s["lx"]), _dz(s["ly"])
        rx, ry = _dz(s["rx"]), _dz(s["ry"])

        # Post-release trigger neutralization (see POSTURE_RELEASE_GRACE_S /
        # set_posture_hold): the stick concerned is ignored until the window
        # elapses, UNLESS it is already at neutral -- a recentered stick is
        # never dangerous to let through, and it lets the user end the
        # window early just by recentering, instead of always waiting the
        # full delay. Only affects the stick READING below; self.pose
        # (already frozen by the release) is untouched. The extra check on
        # _posture_hold[side] is None (besides the time window): if the user
        # releases and immediately presses again (< 0.5s), the trigger
        # becomes active again and must take over right away, not stay
        # neutralized by the previous press's window.
        if self._posture_hold["left"] is None and now < self._posture_release_until["left"]:
            if lx == 0.0 and ly == 0.0:
                self._posture_release_until["left"] = 0.0
            else:
                lx = ly = 0.0
        if self._posture_hold["right"] is None and now < self._posture_release_until["right"]:
            if rx == 0.0 and ry == 0.0:
                self._posture_release_until["right"] = 0.0
            else:
                rx = ry = 0.0

        # Stick activity across all modes -- for the idle animation (see
        # IDLE_THRESHOLD_S below): distinct from _last_walk_input, which only
        # tracks "marche" mode for the deadman.
        if lx or ly or rx or ry:
            self._last_activity_t = now

        # ---- Mapping: PER STICK ----
        # A held trigger (_posture_hold, see set_posture_hold) forces the
        # "posture"/"posture2" mapping on ITS stick, regardless of self.mode
        # -- the OTHER stick keeps the current mode's behavior (e.g. L2 held
        # in "marche" mode -> left drives roll/pitch, right keeps turning
        # the robot). Without a hold, behavior is IDENTICAL to before
        # (dispatch by self.mode, unchanged formulas).
        vx_n = vz_n = om_n = 0.0
        left_hold, right_hold = self._posture_hold["left"], self._posture_hold["right"]
        walk_left = walk_right = False

        if left_hold == "1":
            self._pose_target["roll"]  = -lx * POSE_ROLL_MAX_DEG   # right = lean right (roll+=left)
            # bottom = nose up ("airplane" convention, confirmed on real
            # hardware; a top=nose-up inversion was tried and gave the
            # opposite of the intended result).
            self._pose_target["pitch"] = ly * POSE_PITCH_MAX_DEG   # bottom = nose up
        elif left_hold == "2":
            # Sign and constant pairing confirmed on real hardware: stick
            # down raises the body, stick up lowers it (ly>=0, up, lowering
            # -> POSE_DY_DOWN_MM; ly<0, down, raising -> POSE_DY_UP_MM). A
            # swapped pairing was briefly in place and stayed invisible while
            # UP_MM and DOWN_MM were close (55/80); it became obvious once
            # POSE_DY_DOWN_MM dropped to 30 (descent slip fix), capping the
            # rise to 30mm instead of 80.
            self._pose_target["dy"] = -(ly * (POSE_DY_DOWN_MM if ly >= 0 else POSE_DY_UP_MM))
        elif self.mode == "marche":
            vx_n = -ly          # stick up = forward
            vz_n = -lx          # stick right = strafe right = -Z (Z=left)
            walk_left = bool(lx or ly)
        elif self.mode == "posture":
            self._pose_target["roll"]  = -lx * POSE_ROLL_MAX_DEG
            self._pose_target["pitch"] = ly * POSE_PITCH_MAX_DEG
        elif self.mode == "posture2":
            self._pose_target["dy"] = -(ly * (POSE_DY_DOWN_MM if ly >= 0 else POSE_DY_UP_MM))

        if right_hold == "1":
            self._pose_target["dz"] = -rx * POSE_DZ_MAX_MM      # right = body right (Z=left)
            self._pose_target["dx"] = -ry * POSE_DX_MAX_MM      # up = body forward
        elif right_hold == "2":
            self._pose_target["yaw"] = rx * POSE_YAW_MAX_DEG    # right = clockwise yaw
        elif self.mode == "marche":
            om_n = rx           # stick right = clockwise rotation (omega+)
            walk_right = bool(rx)
        elif self.mode == "posture":
            self._pose_target["dz"] = -rx * POSE_DZ_MAX_MM
            self._pose_target["dx"] = -ry * POSE_DX_MAX_MM
        elif self.mode == "posture2":
            self._pose_target["yaw"] = rx * POSE_YAW_MAX_DEG

        # Only the real-time stream (web drive / gamepad) feeds the deadman,
        # and only the stick(s) that ACTUALLY drive vx_n/om_n this tick (a
        # stick diverted to a posture by a hold must not restart the walk
        # deadman). Sticky legacy commands (classic UI, permanent move_x=1)
        # only start walking via force_walk.
        if (walk_left or walk_right) and not self._sticky:
            self._last_walk_input = now

        # ---- Walking: anti-jerk smoothing + deadman + mix law ----
        f = self._filter.update(vx_n, vz_n, om_n, dt)
        scale = _clamp(speed_scale, 0.0, 1.5)
        # Max speed bounded by the current gait's SLIP-FREE envelope
        # (gait_speed_cap), not a flat WALK_SPEED_MAX_MMS: tripod unchanged,
        # metachronal slower but without slip, see the module header.
        v_cap = gait_speed_cap(gait)
        vx = f["move_x"] * v_cap * scale
        vz = f["move_z"] * v_cap * scale
        # Same idea for omega: gait_omega_cap(gait) is the gait's own ANGULAR
        # budget, independent of the step-amplitude budget (see
        # gait_omega_cap and config.py::GAIT_ROT_MAX_DEG). Bounding omega at
        # the source avoids gait.py catching it after the fact by crushing
        # forward speed too -- the cause of the "spins in place" symptom.
        omega = f["rotation"] * gait_omega_cap(gait) * scale

        walk = self.armed and (
            self.force_walk or
            (self.mode == "marche" and now - self._last_walk_input < WALK_DEADMAN_S)
        )
        self.walking = walk   # read by main.py::play_emote (is_neutral()), see below

        # Cadence (anti-slip mix law, see the module header): bounded by the
        # fastest leg's speed AND scaled by the current gait's swing_ratio
        # (anti-slip floor + ceiling derived from the minimum swing time).
        freq = cadence_hz(vx, vz, omega, gait)

        # ---- Pose: profile with bounded SPEED AND ACCELERATION ----
        # A simple slew bounds SPEED but not ACCELERATION: the pose used to
        # jump instantly to max speed and stop dead, causing a jerk at both
        # the start AND the end of each movement. A simple low-pass on
        # POSITION is not enough either: it softens the arrival but the
        # start stays full speed (the slew bites from the 1st tick while the
        # target is far -- measured 40deg/s on the very first tick). So we
        # smooth the SPEED itself instead:
        #   - desired speed = what it would take to reach the target,
        #     bounded by POSE_SLEW_* (safety guard, unchanged);
        #   - this speed is approached progressively (POSE_FILTER_TAU_S) ->
        #     acceleration is bounded as a result: smooth start and stop;
        #   - anti-overshoot guard: never cross the target (otherwise the
        #     speed filter's inertia would make it oscillate around it).
        max_mm = POSE_SLEW_MM_S * dt
        max_deg = POSE_SLEW_DEG_S * dt
        alpha = 1.0 - exp(-dt / POSE_FILTER_TAU_S) if (POSE_FILTER_TAU_S > 0 and dt > 0) else 1.0

        def _approach(current, target, rate, max_step, k_alpha=alpha):
            """Returns (new_position, new_rate) -- rate in unit/tick, already
            bounded by max_step (= slew * dt)."""
            delta = target - current
            desired = _clamp(delta, -max_step, max_step)   # desired speed, bounded
            rate += k_alpha * (desired - rate)              # bounded acceleration
            if abs(rate) > abs(delta):                     # anti-overshoot
                rate = delta
            return current + rate, rate

        for k in _POSE_KEYS:
            step = max_deg if k in ("roll", "pitch", "yaw") else max_mm
            k_alpha = alpha
            # The acceleration smoothing (POSE_FILTER_TAU_S) was meant for
            # the DESCENT of dy (a gentle, non-urgent motion) but applied
            # uniformly to ALL axes for simplicity, which also slowed the
            # RISE even though dy+ should react immediately to the stick.
            # Made asymmetric on dy only: alpha=1 (no acceleration smoothing,
            # just the POSE_SLEW_MM_S slew as a safety guard) when the target
            # is ABOVE the current position (rising), normal alpha (smoothed)
            # when it is BELOW (descending).
            if k == "dy" and self._pose_target[k] >= self.pose[k]:
                k_alpha = 1.0
            self.pose[k], self._pose_rate[k] = _approach(
                self.pose[k], self._pose_target[k], self._pose_rate[k], step, k_alpha)

        # ---- Auto tilt + "manual look" yaw (same profile as the rest of the
        # pose) -- overlay, see the comment in __init__.
        self._look_tilt, self._look_tilt_rate = _approach(
            self._look_tilt, self._look_tilt_target, self._look_tilt_rate, max_deg)
        self._look_yaw, self._look_yaw_rate = _approach(
            self._look_yaw, self._look_yaw_target, self._look_yaw_rate, max_deg)

        # ---- Permanent chassis compensation (mechanical calibration, see
        # config.py::BODY_ROLL_TRIM_DEG/BODY_PITCH_TRIM_DEG) -- always
        # applied, all modes, BEFORE hula (order does not matter, additive):
        # does NOT replace the posture mode's roll/pitch command, adds to it
        # -- the stick becomes a one-off adjustment on top of this permanent
        # trim.
        pose_out = dict(self.pose)
        pose_out["roll"] += BODY_ROLL_TRIM_DEG
        pose_out["pitch"] += BODY_PITCH_TRIM_DEG
        pose_out["pitch"] += self._look_tilt
        pose_out["yaw"] += self._look_yaw
        # ---- Rocky overlays (see set_lean, inhale), same profile
        for k in self._lean:
            self._lean[k], self._lean_rate[k] = _approach(
                self._lean[k], self._lean_target[k], self._lean_rate[k], max_mm if k in ("dx", "dy") else max_deg)
            pose_out[k] += self._lean[k]
        env = self._inhale_env(now)
        if env > 0.0:
            pose_out["dy"] += env * INHALE_DY_MM
            pose_out["pitch"] += env * INHALE_PITCH_DEG
        env = self._laugh_env(now)
        if env > 0.0:
            pose_out["dy"] += env * LAUGH_DY_MM
            pose_out["pitch"] += env * LAUGH_PITCH_DEG

        # ---- Hula, ON TOP of the slewed pose (does not modify self.pose: on
        # the next toggle OFF the stick pose resumes exactly where it was,
        # with no residue from the oscillation -- see the module header).
        # Amplitude is BLENDED (hula_alpha), not a hard ON/OFF: switching to
        # full oscillation instantly used to inject up to 20mm/8deg at once
        # depending on the phase (see HULA_BLEND_TAU_S). The clock
        # (_anim_phase) keeps running whether hula is active or not, so the
        # phase position at toggle time is arbitrary -- only the AMPLITUDE is
        # now progressive, not the phase itself.
        hula_alpha = (1.0 - exp(-dt / HULA_BLEND_TAU_S)
                     if HULA_BLEND_TAU_S > 0 and dt > 0 else 1.0)
        for axis in ("trans", "tilt"):
            target = 1.0 if self.hula[axis] else 0.0
            self._hula_blend[axis] += hula_alpha * (target - self._hula_blend[axis])

        bt = self._hula_blend["trans"]
        if bt > 1e-4:
            w = 2 * pi / HULA_TRANS_PERIOD_S
            pose_out["dx"] += bt * HULA_TRANS_RADIUS_MM * cos(self._anim_phase * w)
            pose_out["dz"] += bt * HULA_TRANS_RADIUS_MM * sin(self._anim_phase * w)
        bi = self._hula_blend["tilt"]
        if bi > 1e-4:
            w2 = 2 * pi / HULA_TILT_PERIOD_S
            pose_out["roll"]  += bi * HULA_TILT_DEG * cos(self._anim_phase * w2)
            pose_out["pitch"] += bi * HULA_TILT_DEG * sin(self._anim_phase * w2)

        self._sway_blend += hula_alpha * ((1.0 if self.sway else 0.0) - self._sway_blend)
        self._sway_phase += dt * 2 * pi / self._sway_period
        if self._sway_blend > 1e-4:
            amp = (SWAY_PITCH_DEG if self._sway_axis == "pitch" else SWAY_ROLL_DEG) * self._sway_amp
            pose_out[self._sway_axis] += self._sway_blend * amp * sin(self._sway_phase)

        # ---- "Alive" idle animation -- autonomous micro-sway if standing,
        # armed, and still for IDLE_THRESHOLD_S (no walking, no stick) --
        # stops as soon as a real command arrives, does not stack with hula
        # (already a motion in progress). Two sines of different periods
        # (not just one) for a less mechanical/repetitive look.
        hula_on = self.hula["trans"] or self.hula["tilt"]
        if (self.idle_anim_enabled and self.armed and not walk and not hula_on
                and now - self._last_activity_t > IDLE_THRESHOLD_S):
            w1 = 2 * pi / IDLE_PERIOD_S
            w2 = 2 * pi / (IDLE_PERIOD_S * 1.7)
            pose_out["roll"]  += IDLE_ROLL_DEG * sin(self._anim_phase * w1) * 0.5
            pose_out["pitch"] += IDLE_PITCH_DEG * sin(self._anim_phase * w2 + 1.3)
            pose_out["dy"]    += IDLE_DY_MM * sin(self._anim_phase * w1 * 0.6 + 0.7)

        # ---- Rocky's breathing (see BREATHE_*): fades in/out, never a jerk.
        resting = (self.armed and not walk and not hula_on and not self.sway
                   and now - self._last_activity_t > IDLE_THRESHOLD_S)
        b_alpha = 1.0 - exp(-dt / BREATHE_BLEND_TAU_S) if dt > 0 else 0.0
        on = self.breathe and self.breathe_allowed and resting
        self._breathe_blend += b_alpha * ((1.0 if on else 0.0) - self._breathe_blend)
        if self._breathe_blend > 1e-3:
            wb = 2 * pi / BREATHE_PERIOD_S
            b = self._breathe_blend
            pose_out["dy"]    += b * BREATHE_DY_MM * sin(self._anim_phase * wb)
            pose_out["pitch"] += b * BREATHE_PITCH_DEG * sin(self._anim_phase * wb + 0.9)
            pose_out["roll"]  += b * BREATHE_ROLL_DEG * sin(self._anim_phase * wb / 2.3 + 0.4)

        # ---- Final clamp: each overlay above (chassis trim, look, hula,
        # idle) is bounded individually, but their SUM was not -- measured:
        # POSE_PITCH_MAX_DEG=17 -> 27.1deg actually emitted (posture2 + look
        # combined), POSE_YAW_MAX_DEG=15 -> 30.0deg (posture2 + look yaw,
        # same stick feeding both targets). This is what made an
        # out-of-envelope IK reachable in normal use (coxa folding). Bounds
        # the final output only, without touching the internal targets/state
        # (the overshoot stays visible internally for diagnosis, only what
        # goes to the IK is cut).
        pose_out["dx"]    = _clamp(pose_out["dx"],    -POSE_DX_MAX_MM, POSE_DX_MAX_MM)
        pose_out["dy"]    = _clamp(pose_out["dy"],    -POSE_DY_DOWN_MM, POSE_DY_UP_MM)
        pose_out["dz"]    = _clamp(pose_out["dz"],    -POSE_DZ_MAX_MM, POSE_DZ_MAX_MM)
        pose_out["roll"]  = _clamp(pose_out["roll"],  -POSE_ROLL_MAX_DEG, POSE_ROLL_MAX_DEG)
        pose_out["pitch"] = _clamp(pose_out["pitch"], -POSE_PITCH_MAX_DEG, POSE_PITCH_MAX_DEG)
        pose_out["yaw"]   = _clamp(pose_out["yaw"],   -POSE_YAW_MAX_DEG, POSE_YAW_MAX_DEG)

        return {
            "armed": self.armed,
            "walk": walk,
            "vx": vx, "vz": vz, "omega": omega, "freq": freq,
            "pose": pose_out,
        }

    # ---- Telemetry -------------------------------------------------------------
    def get_state(self):
        return {
            "mode": self.mode,
            "armed": self.armed,
            "legend": MODE_LEGENDS[self.mode],
            "pose": {k: round(v, 1) for k, v in self.pose.items()},
            "hula": dict(self.hula),
        }
