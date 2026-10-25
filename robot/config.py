# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
config.py -- central configuration of the hexapod

Every robot constant lives here. To adapt the code to another chassis
(segment lengths, calibration, behavior), edit only this file.

Lengths are in millimeters, angles in degrees unless stated otherwise.
The geometry below was measured on the author's robot.
"""

# ============================================================
# LEG SEGMENT LENGTHS (millimeters)
# Measure from one joint rotation axis to the next one.
# ============================================================
COXA_LENGTH  = 38.0    # coxa: coxa axis to femur axis (CAD values, more precise than a ruler)
FEMUR_LENGTH = 86.25   # femur: femur axis to tibia axis (CAD)
TIBIA_LENGTH = 160.5   # tibia: tibia axis to foot tip (CAD)

# ============================================================
# BODY GEOMETRY (measured on the real chassis)
# ============================================================
# Distances between the coxa rotation axes of the legs:
#   BODY_W_MID   : middle left to middle right leg (L2-R2) = 211.5mm
#   BODY_W_FRONT : front left to front right leg (L1-R1)   = 114.0mm
#   BODY_LENGTH  : front to rear leg on the same side      = 201.75mm
#
# The leg mount points below are computed from these 3 distances.
# NOTE: they give 60.53 deg between the front/rear and middle legs,
# while ~57 deg was measured on the 3D model (3D Builder). 57 is used.

BODY_W_MID   = 211.5
BODY_W_FRONT = 114.0
BODY_LENGTH  = 201.75

# Half dimensions (internal use)
_HW  = BODY_W_MID   / 2   # 105.75: middle half width
_HF  = BODY_W_FRONT / 2   #  57.00: front/rear half width
_HL  = BODY_LENGTH   / 2  # 100.875: half length

# Kept for older code that uses BODY_RADIUS (approximate body radius)
BODY_RADIUS = _HW    # 105.75mm


# ============================================================
# DEFAULT BEHAVIOR
# ============================================================
BODY_HEIGHT_DEFAULT = 124    # Body height at rest (mm)
                            # ~50% of (FEMUR+TIBIA), half folded legs
# This is THE fixed height reference used everywhere (gait, IK, startup):
# changing it changes the default walking height, not just one pose.
# Raised from 104 to 124 because R1/L1_tibia hit their flexion limit when the
# radial term (RADIAL_AMPLITUDE_MM) is active: a higher body geometrically
# opens the tibia flexion margin (R1 margin before clamp: 3.3 -> 13.6 deg).
# Validated offline (tests/test_invariants.py, clamp audit on 6 legs and
# 2 gaits, POSE_DY_UP_MM/POSE_DY_DOWN_MM rechecked below).
STEP_LENGTH_DEFAULT = 40    # Step length (mm)
STEP_HEIGHT_DEFAULT = 50    # How high the foot lifts during a step (mm). 35 was too low: feet caught the ground (tested on the robot)
SPEED_DEFAULT       = 1.0   # Default speed (~1 s cycle in tripod gait, smooth regime)

# Forward direction (positive X axis)
HEAD_DIRECTION = (1, 0, 0)


# ============================================================
# LEG MOUNT POINTS ON THE BODY
# ============================================================
# Format: (x, z, baseAng in degrees, tripod group, label)
# World frame: X = forward, Y = up, Z = left
#
# Positions computed from the measured chassis distances above.
# baseAng = direction in which the coxa leaves the body
#           (angle in the XZ plane, measured from the +X axis)

import math as _math

_ANG_OFFSET = 57.0   # angle between the middle legs and the front/rear legs (measured on the 3D model)

LEG_MOUNTS = [
    # x,      z,     baseAng (degrees),     group, label
    # middle legs at 90 deg, front/rear legs offset by +-57 deg
    ( _HL,   _HF,   90 - _ANG_OFFSET,       'A', 'L1'),  # front left   : 33 deg
    (  0.0,  _HW,   90.0,                   'B', 'L2'),  # middle left  : 90 deg
    (-_HL,   _HF,   90 + _ANG_OFFSET,       'A', 'L3'),  # rear left    : 147 deg
    ( _HL,  -_HF, -(90 - _ANG_OFFSET),      'B', 'R1'),  # front right  : -33 deg
    (  0.0, -_HW,  -90.0,                   'A', 'R2'),  # middle right : -90 deg
    (-_HL,  -_HF, -(90 + _ANG_OFFSET),      'B', 'R3'),  # rear right   : -147 deg
]

# Label -> index
LEG_INDEX = {mount[4]: i for i, mount in enumerate(LEG_MOUNTS)}


# ============================================================
# SERVO -> PCA9685 MAPPING
# ============================================================
# For each named servo: (pca_number, channel)
# pca_number: 0 for PCA9685 #1 (0x40)
#             1 for PCA9685 #2 (0x41)
# WARNING: NOT USED by the current runtime path (SerialServoDriver + ESP32,
# see serial_driver.py): the real channel<->leg routing lives only in
# esp32_hexapod.ino (PCA[18]/CH[18]). Only the LEGACY scripts that drive the
# PCA9685 directly from the Pi (channel_id.py, calibrate_servo.py,
# trim_servo.py, measure_joint_limits.py, servo_driver.py) read SERVO_MAP.
# Editing this dict has NO EFFECT on the real robot until
# esp32_hexapod.ino::PCA[]/CH[] is updated to match and reflashed.
#
# Clean left/right split: PCA 0x40 = L1,L2,L3 (whole left side),
# PCA 0x41 = R1,R2,R3 (whole right side). An older split that mixed sides
# across both boards was the suspect for a slight parasitic pivot during
# pure strafing (the PyBullet simulation showed no bias in gait.py).
SERVO_MAP = {
    # PCA #1 (0x40): L1, L2, L3 (whole left side)
    "L1_coxa":  (0, 0),  "L1_femur": (0, 1),  "L1_tibia": (0,  2),
    "L2_coxa":  (0, 4),  "L2_femur": (0, 5),  "L2_tibia": (0,  6),
    "L3_coxa":  (0, 8),  "L3_femur": (0, 9),  "L3_tibia": (0, 10),

    # PCA #2 (0x41): R1, R2, R3 (whole right side)
    "R1_coxa":  (1, 0),  "R1_femur": (1, 1),  "R1_tibia": (1,  2),
    "R2_coxa":  (1, 4),  "R2_femur": (1, 5),  "R2_tibia": (1,  6),
    "R3_coxa":  (1, 8),  "R3_femur": (1, 9),  "R3_tibia": (1, 10),
}


# ============================================================
# SERVO CALIBRATION (LEGACY)
# ============================================================
# PCA9685 PWM counts (12-bit, 0-4095) for each servo, written by
# calibration/calibrate_servo.py. Only the legacy direct-PCA9685 scripts use
# them: on the current ESP32 path the firmware holds its own CMID/CMIN/CMAX.
#
# Typical values for an MG996R at 50Hz:
#   min ~ 150-180  (0 deg)
#   mid ~ 370-400  (90 deg)
#   max ~ 600-630  (180 deg)

SERVO_CALIBRATION = {
    "L1_coxa":  {"min": 250, "mid": 375, "max": 570, "inverted": True},
    "L1_femur": {"min": 145, "mid": 375, "max": 580, "inverted": False},
    "L1_tibia": {"min": 100, "mid": 375, "max": 495, "inverted": False},
    "L2_coxa":  {"min": 150, "mid": 375, "max": 600, "inverted": False},
    "L2_femur": {"min": 150, "mid": 375, "max": 600, "inverted": False},
    "L2_tibia": {"min": 150, "mid": 375, "max": 600, "inverted": False},
    "L3_coxa":  {"min": 150, "mid": 375, "max": 600, "inverted": False},
    "L3_femur": {"min": 150, "mid": 375, "max": 600, "inverted": False},
    "L3_tibia": {"min": 150, "mid": 375, "max": 600, "inverted": False},
    "R1_coxa":  {"min": 150, "mid": 375, "max": 600, "inverted": True},
    "R1_femur": {"min": 150, "mid": 375, "max": 600, "inverted": False},
    "R1_tibia": {"min": 150, "mid": 375, "max": 600, "inverted": False},
    "R2_coxa":  {"min": 150, "mid": 375, "max": 600, "inverted": True},
    "R2_femur": {"min": 150, "mid": 375, "max": 600, "inverted": False},
    "R2_tibia": {"min": 150, "mid": 375, "max": 600, "inverted": False},
    "R3_coxa":  {"min": 150, "mid": 375, "max": 600, "inverted": True},
    "R3_femur": {"min": 150, "mid": 375, "max": 600, "inverted": False},
    "R3_tibia": {"min": 150, "mid": 375, "max": 600, "inverted": False},
}


# ============================================================
# JOINT LIMITS (ABSOLUTE wire degrees: the final angle sent to the servo)
# ============================================================
# (lo, hi) per servo, in degrees from the servo center, applied in ik.py
# AFTER the rest offsets (REST_*_DEG) and trims (SERVO_TRIM_DEG) are added.
# They are absolute on purpose: limits relative to the rest pose went stale
# whenever REST_*_DEG or a trim changed, and the pipeline could then ask for
# 134 deg while only 82 deg had ever been tested. Absolute limits stay valid
# whatever the rest offsets and trims become.
#
# How to measure: calibration/measure_joint_limits.py (coxa, femur, tibia),
# or diagnostics/diag_find_limit.py to step one joint slowly until it
# touches. Measure with the final build (anti-slip pads, cable sleeves).
#
# Servo models on this robot: coxa and tibia = DS3218MG, femur = SER0066
# (360 deg servo, different degree->signal scale, see _FW_SCALE_PER_90DEG).
# The values are expressed in the corrected degree->signal scale of
# esp32_hexapod.ino: if the firmware scale changes, convert them with the
# same rule of three as SERVO_TRIM_DEG (the physical stops do not move).
SERVO_LIMITS_DEG = {
    # L1_tibia high limit: the real stop is the tibia touching the femur (not a
    # servo limit). Coxa/tibia were measured after switching from MG996R to
    # DS3218MG, then converted (x90/77) to the DS3218MG scale measured with
    # diag_measure_scale.py.
    "L1_coxa": (-112.55, 71.46), "L1_femur": (-114.02, 118.00), "L1_tibia": (-107.53, 37.04),
    "L2_coxa": (-104.74, 63.83), "L2_femur": (-124.58, 118.00), "L2_tibia": (-125.49, 40.77),
    "L3_coxa": (-116.37, 62.52), "L3_femur": (-125.75, 118.00), "L3_tibia": (-92.34, 47.92),
    "R1_coxa": (-125.77, 69.67), "R1_femur": (-112.38, 118.00), "R1_tibia": (-113.54, 42.38),
    "R2_coxa": (-113.56, 73.96), "R2_femur": (-130.61, 118.00), "R2_tibia": (-116.91, 45.35),
    "R3_coxa": (-118.52, 81.28), "R3_femur": (-109.35, 118.00), "R3_tibia": (-118.13, 43.13),
    # Tibia high limits (L1, L2, R1, R2, R3) were re-measured with
    # diag_find_limit.py, stepping up and stopping on purpose with NO
    # resistance felt: the real stop may be higher, these are the last angles
    # confirmed safe. The older values were far too conservative and made the
    # tibias clamp in flexion under the radial swing term (RADIAL_AMPLITUDE_MM),
    # R1 and R2 almost permanently (R2 had only 0.03 deg of margin over its
    # rest angle).
    # Femur high limits (118.00): L1's femur was raised to vertical (~120 deg
    # wire) with no resistance; 118 leaves a margin below that confirmed point
    # and is not the true mechanical stop. Applied to all 6 legs, only L1 was
    # checked on the robot. The femur scale itself was corrected first
    # (SER0066 is a 360 deg servo, about twice the MG996R range, see
    # diag_femur_measure_scale.py and apply_femur_cmax.py).
}


def joint_limits(leg_label, joint):
    """ABSOLUTE (lo, hi) limits, in wire degrees, of one joint of one leg.

    joint is one of "coxa", "femur", "tibia". Reads SERVO_LIMITS_DEG directly:
    every leg has its own limits.
    """
    return SERVO_LIMITS_DEG[f"{leg_label}_{joint}"]


# ============================================================
# SERVO_LIMITS_DEG vs the real electrical PWM range
# ============================================================
# MANUAL copy (no Python<->firmware import) of the constants that drive the
# degree->PWM conversion in esp32_hexapod.ino::angleToCount. Keep them in sync
# if CMID, PWM_ABS_MIN/MAX or the per-model scales change there.
# Purpose: detect at import time (not on the first test on the floor) a
# SERVO_LIMITS_DEG entry that would ask for a signal outside the electrical
# range PWM_ABS_MIN/MAX. An old firmware "+-90 deg" clamp did this by accident
# for the MG996R, but wrongly cut the SER0066 femurs (different scale) and was
# removed: this check replaces it, per servo model, without any hardware.
_FW_CMID = 375
_FW_PWM_ABS_MIN, _FW_PWM_ABS_MAX = 100, 650
_FW_SCALE_PER_90DEG = {"coxa": 195.92, "femur": 107, "tibia": 195.92}  # PWM counts per 90 deg, per servo model
# 195.92 = DS3218MG scale measured with diag_measure_scale.py (229 was the
# MG996R scale), see esp32_hexapod.ino.

# Deliberately a WARNING, not an assert that would block the import: two
# entries (L2_tibia/L3_tibia, low limit) have been outside this range before.
# This did not change their real behavior (the old "+-90 deg" firmware clamp
# stopped them earlier anyway), but they should be re-measured
# (measure_joint_limits.py). tests/test_invariants.py fails if any OTHER entry
# leaves the range.
_FW_LIMIT_WARNINGS = []
for _name, (_lo, _hi) in SERVO_LIMITS_DEG.items():
    _joint = _name.rsplit("_", 1)[1]
    _scale = _FW_SCALE_PER_90DEG[_joint]
    for _deg in (_lo, _hi):
        _pwm = _FW_CMID + (_deg / 90.0) * _scale
        if not (_FW_PWM_ABS_MIN <= _pwm <= _FW_PWM_ABS_MAX):
            _FW_LIMIT_WARNINGS.append(
                f"{_name}: {_deg}° -> {_pwm:.0f} PWM, outside the firmware electrical "
                f"range [{_FW_PWM_ABS_MIN}, {_FW_PWM_ABS_MAX}] -- the firmware clamps it "
                f"harder than expected, re-measure it")
if _FW_LIMIT_WARNINGS:
    import warnings as _warnings
    _warnings.warn(
        "SERVO_LIMITS_DEG has limits outside the firmware electrical range "
        "(re-measure them, see config.py):\n  " + "\n  ".join(_FW_LIMIT_WARNINGS),
        stacklevel=2)
del _name, _lo, _hi, _joint, _scale, _deg, _pwm, _FW_LIMIT_WARNINGS


# Backward compatibility: scalar limits of the reference leg (L1), for the
# tools that only drive L1.
COXA_MIN,  COXA_MAX  = SERVO_LIMITS_DEG["L1_coxa"]
FEMUR_MIN, FEMUR_MAX = SERVO_LIMITS_DEG["L1_femur"]
TIBIA_MIN, TIBIA_MAX = SERVO_LIMITS_DEG["L1_tibia"]


# ============================================================
# REST POSE: SOFTWARE OFFSET (feet on the ground)
# ============================================================
# The servo horns are mounted at the mechanical CENTER of each servo (simple,
# identical everywhere, symmetric range). These offsets (degrees from the
# center) then bring each leg to the "feet on the ground" rest pose: femur
# raised, tibia lowered. They are ADDED to every IK output, so they also shift
# every command during walking.
#
# How to tune after assembly: start from 0, increase until the robot stands
# with its feet flat on the ground (calibration/set_rest_offset.py).
# WARNING: an offset eats servo range on one side.
# WARNING: do NOT set them at the mechanical limit (tried 82 / -85: femur and
# tibia stayed stuck at their max, no margin left for the gait). Keep a
# comfortable posture, not a stop. A more raised femur also means more
# continuous holding torque on all 18 servos.
REST_COXA_DEG  = 0.0
REST_FEMUR_DEG = 48.00    # > 0 = femur raised at rest. SHARED by the 6 legs
                           # (per leg differences live in SERVO_TRIM_DEG).
REST_TIBIA_DEG = 23.38    # > 0 = tibia lowered at rest. Expressed in the
# DS3218MG scale measured with diag_measure_scale.py (20.00 in the old scale,
# x90/77): same physical rest position, the PWM signal at rest is identical.


# ============================================================
# MECHANICAL TRIM PER SERVO (degrees): horn spline offset
# ============================================================
# The horn clips onto a SPLINED shaft: it can never sit exactly at the servo's
# electrical center (PWM mid), each spline tooth lands differently. This
# offset is measured PER SERVO (calibration/trim_servo.py) and ADDED to the IK
# output (ik.py, right after REST_*_DEG), then sent as is over the serial
# link. Kept in DEGREES rather than PCA9685 counts so it stays valid whatever
# board generates the PWM. 0.0 = not measured.
SERVO_TRIM_DEG = {
    # These values only hold for the firmware's corrected degree->signal
    # scales (see the CMAX comment in esp32_hexapod.ino). If a scale changes,
    # convert instead of re-measuring:
    #     new_angle = old_angle * old_scale / new_scale
    # The PHYSICAL rest position does not move (signal difference checked at
    # 0.000 on all 18 servos after each conversion).
    # Coxa/tibia were re-trimmed after switching to DS3218MG, then converted
    # (x90/77) to the measured DS3218MG scale. Femurs (SER0066) unchanged.
    "L1_coxa": 0.00, "L1_femur": -14.88, "L1_tibia": -14.91,
    "L2_coxa": -1.17, "L2_femur": -16.90, "L2_tibia": -11.34,
    "L3_coxa": 3.51, "L3_femur": -5.88, "L3_tibia": -1.08,
    "R1_coxa": 2.34, "R1_femur": -5.02, "R1_tibia": -8.99,
    "R2_coxa": -3.51, "R2_femur": -24.03, "R2_tibia": -17.54,
    "R3_coxa": -4.68, "R3_femur": -5.12, "R3_tibia": -7.24,
}


# ============================================================
# GAIT PARAMETERS
# ============================================================
# Fraction of the gait cycle each leg spends in the air (swing)
GAIT_SWING_RATIOS = {
    "tripod":      0.50,
    "wave":        1/6,
    "ripple":      1/3,
    "metachronal": 1/6,
    "tetrapod":    1/3,
}

# Step height cap (mm) PER GAIT, used by gait_step_height_cap() in
# control_modes.py instead of STEP_HEIGHT_DEFAULT. Same idea as the speed cap
# (gait_speed_cap), applied to the lift height.
# Why: a servo has a limited angular speed. When the swing window is short,
# it cannot reach a high lift in time and the foot lands far from its target,
# which forces a slip on contact (simulation: up to ~145mm off at 100mm/s on
# wave with a ~139ms swing). A lower lift on short-swing gaits reduces this.
# 35mm was once too low to clear the ground with a short swing; with the
# longer minimum swing durations (GAIT_MIN_SWING_DURATION_S) lower values work.
GAIT_STEP_HEIGHT_MM = {
    "wave":        38,
    # Lower than STEP_HEIGHT_DEFAULT: a lower lift looks more natural, less
    # "military". Higher than metachronal because the tripod swing is shorter
    # in real time at max cadence (~0.42s at 1.2Hz vs 0.55s guaranteed in
    # metachronal) and the foot must clearly clear the ground.
    "tripod":      35,
    # The swing window is long here (GAIT_MIN_SWING_DURATION_S = 0.55s), plenty
    # of time to clear the ground even with a low lift. Higher looked like it
    # lifted the feet too much.
    "metachronal": 25,
    # Without an entry ripple fell back to STEP_HEIGHT_DEFAULT (50mm, outside
    # the geometric envelope). Not in the gamepad gait cycle any more, but still
    # selectable elsewhere: aligned on "wave" (same family, never tuned).
    "ripple":      38,
    # With STEP_HEIGHT_DEFAULT the body bounced a lot in tetrapod (tripod was
    # smooth): 50mm had to be lifted in a swing window as short as 0.20s.
    # 30mm is interpolated between wave and metachronal, not measured: refine
    # it on the robot.
    "tetrapod":    30,
}

# Asymmetry of the lift profile (0..1): fraction of the SWING spent RISING.
# 0.5 = symmetric profile, peak exactly at mid swing.
# Why it exists: with the symmetric profile the foot already moves forward at
# full horizontal speed (Hermite continuity with the stance, see gait.py)
# while it has barely left the ground (vertical speed is zero at lift-off and
# small right after, by construction of the quintic smoothing). It skims the
# ground at the start of the swing, which is how a foot caught on rough
# ground and broke a tibia outdoors. A lower ratio (e.g. 0.3) reaches the peak
# much earlier, keeping the foot high for most of its travel, without
# touching the horizontal profile or the walking speed. Smoothness is the
# same (zero speed and acceleration at lift-off, peak and touch-down, see
# gait.py::_asymmetric_lift).
SWING_LIFT_RISE_FRACTION = 0.5   # neutral: bit for bit the symmetric profile.
# On hold: there is no gamepad toggle for it, 0.3 would apply to all walking.
# Do not lower it before testing on grippy ground (garden), where a foot that
# no longer slips could get blocked instead.

# "Rough ground" step height, EXPERIMENTAL: gamepad toggle (D-pad down, see
# gamepad_bridge.py), not the default behavior. While the toggle is on it
# overrides gait_step_height_cap(gait) for every gait; turning it off goes
# straight back to the per gait cap. Dynamic simulation (gait_slip_test):
# same real speed and same total slip as 35mm in tripod, so the 35mm tripod
# cap is an aesthetic choice, not a servo or timing limit.
TEST_HIGH_STEP_HEIGHT_MM = 60.0

# Step LENGTH cap (mm) PER GAIT, same idea as GAIT_STEP_HEIGHT_MM but on the
# step length. Gaits missing from this dict use WALK_STEP_MAX_MM (100mm).
#
# Why: the MIDDLE legs (L2/R2) point perpendicular to the body, so their
# forward/backward travel is an almost pure coxa rotation (88-93% of the
# propulsion by the coxa alone; their extension varies by 6mm vs 55mm for the
# corner legs, which share the work with femur and tibia). Since
# step_length = v*(1-swing_ratio)/freq, a gait with a small swing ratio asks
# for long steps: metachronal (1/6) once asked for 100mm vs 54mm in tripod,
# i.e. 40.6 deg of coxa sweep under load vs 22.6 deg. With 5 feet on the
# ground (vs 3 in tripod) any tracking error turns into slip, and the legs
# that work hardest let go first.
# Capping the step length also lowers the gait's top speed: this is required.
# Capping the length WITHOUT capping the speed would make the feet travel
# less than the body, i.e. forced slip (gait_speed_cap in control_modes.py
# derives the speed from this cap).
# In pure translation (everything the left stick produces) the kinematics are
# exact (0.00mm change of distance between feet on the ground), so the
# remaining slip is DYNAMIC: longer steps mean faster feet during the stance,
# more servo tracking error and more grip needed.
# Tune by small steps (e.g. +10mm) with a test on the robot each time.
GAIT_STEP_MAX_MM = {
    # Swept in the PyBullet simulation (real production code path,
    # radial_amplitude=0, simulated servo speed set from the DS3218MG
    # datasheet): 130mm gives +32% real speed over 98mm for about the same
    # total slip; at 250mm tracking really breaks down (real speed 83% of the
    # command, slip x2.5). Earlier lower values came from MG996R specs and a
    # too optimistic simulated servo speed.
    # Peak demand to watch: the TIBIA of the corner legs DURING THE SWING
    # (peak angular speed, not the average stance speed).
    # Known side effect: L1_tibia clamps slightly at times at 130mm (its limit
    # is the real mechanical stop); accepted for the speed gained.
    "metachronal": 130.0,
    # In tetrapod (swing ratio 1/3) the L2/R2 coxa has a peak angular speed
    # ~25% higher than in tripod at max amplitude and cadence. PyBullet sweep:
    # 100mm gives +25% real speed over 80mm for +16% slip and no clamp; 130mm
    # would add more speed but with an L1 clamp like metachronal.
    "tetrapod": 100.0,
}

# -- RADIAL excursion during the swing, along each leg's own axis ----------
# The middle legs (L2/R2) barely use femur and tibia when walking straight
# (see GAIT_STEP_MAX_MM above). This is geometric: a longer step does not fix
# it. The radial amplitude adds an excursion along the mount axis of EACH leg
# (LEG_MOUNTS[.][2]), superimposed on the swing trajectory in
# gait.py::compute_foot_position_velocity, so femur and tibia work on every
# leg whatever the walking direction. Uniform on the 6 legs on purpose: the
# goal is a more articulated gait on the whole leg, corners included.
# Unit: mm. 0.0 = no radial term.
#
# Simulated cost in slip (tripod/tetrapod, same cadence): 35mm = +5.8%/+4.6%,
# 50mm = +14.5%/+14.5%, 65mm = +31.3%/+21.3%. On the robot, 50mm showed no
# visible slip (better than the simulation predicted) and 65mm is good in
# tripod. Check for joint clamps on all 6 legs at the real value
# (tests/test_invariants.py): the tibia limits had to be re-measured for
# this term to be fully delivered (see SERVO_LIMITS_DEG).
#
# PER GAIT: one shared value made metachronal and tetrapod worse. Metachronal
# has a much shorter swing (1/6): the same excursion in less time needs an
# angular speed the servos cannot follow (slip and jerks). On tetrapod, 65mm
# combined with the higher BODY_HEIGHT_DEFAULT non-linearly (+121% simulated
# slip, vs +20% radial alone and +48% height alone). Gaits missing from this
# dict get 0.0, so no gait gets the term without being validated.
# tetrapod 50mm is the last value confirmed before the height change: a
# starting point to retune. wave/ripple were never tested (default 0.0).
GAIT_RADIAL_AMPLITUDE_MM = {
    "tripod": 65.0,
    "tetrapod": 50.0,
    "metachronal": 0.0,
}

# -- ROTATION budget (angular amplitude) ------------------------------------
# Body rotation (degrees) allowed during ONE full stance phase.
#
# Why separate from GAIT_STEP_MAX_MM: gait.py used to cap ONE combined value,
# the distance travelled by the busiest foot,
# `hypot(vx + omega·r_z, vz - omega·r_x)·t_stance`, against ONE budget
# (step_max). Step amplitude (translation) and angular amplitude (coxa sweep
# when turning) are different physical quantities. With a shared budget,
# turning while walking let omega eat the budget and the global correction
# factor crushed vx and omega together: the robot turned on the spot.
#
# With two budgets, vx/vz are capped by step_max and omega by THIS budget,
# independently: turning no longer eats the forward speed. The 6 legs still
# share the SAME (vx, vz, omega) after capping, so the motion stays rigid.
#
# Value: angle swept by the body during the whole stance. The coxas absorb
# this sweep (foot planted, body turning above it), so keep it well inside
# their useful range (SERVO_LIMITS_DEG coxa ~+-55-70 deg around rest).
# Note: both budgets can now saturate AT THE SAME TIME, so the worst case foot
# excursion (max forward + max rotation) is larger than with one budget. Lower
# this value if the robot slips in that case.
WALK_ROT_MAX_DEG = 22.0     # default for gaits missing from the dict below
GAIT_ROT_MAX_DEG = {
    # Metachronal has a much longer stance: the same omega sweeps much more
    # angle. The rotation budget IS the coxa sweep. Measured total commanded
    # coxa travel (measure_coxa_sweep.py):
    #     budget   pure rotation   rotation + 70% walking
    #      20 deg     36.5 deg          67.2 deg
    #      25 deg     45.0 deg          73.3 deg
    #      30 deg     53.3 deg          79.5 deg
    #      40 deg     68.8 deg          91.0 deg
    #   tripod 22     43.3 deg          68.2 deg   <- reference
    # PyBullet sweep, pure rotation, 8s (sim/physics/run_pybullet.py
    # --slip-test --slip-omega 1 --slip-rot-max N):
    #     budget   real yaw rate   efficiency   full turn   slip per degree
    #      20 deg     4.5 deg/s        38%          80 s       13.7 mm/deg
    #      35 deg    13.4 deg/s        65%          27 s        7.8 mm/deg
    #      40 deg    14.6 deg/s        62%          25 s        7.3 mm/deg
    #      50 deg    22.8 deg/s        77%          16 s        6.0 mm/deg
    #   tripod 22    26.5 deg/s        50%          14 s        3.8 mm/deg
    # A larger budget makes rotation MORE efficient (fewer cycles, fewer
    # lift/land transients for the same angle). No IK clamp, out of reach or
    # self collision up to 60 deg. But at 40 deg the coxa amplitude looked
    # huge on the robot (1.6x tripod). 25 deg brings it back to the level of
    # the other gaits (45.0 vs 43.3) while turning at 8.5 deg/s.
    # One knob if needed: 30 deg gives 11.9 deg/s for 53.3 deg of coxa; 20 deg
    # is very slow.
    "metachronal": 25.0,
}

GAIT_FREQUENCIES = {
    "tripod":      1.2,   # cycles per second (Hz). At 2.0 Hz the servos could not follow on the floor (current close to stall, the buck's voltage collapsed as soon as it walked). The commanded speed is kept: step length grows to compensate (step = speed*(1-swing)/freq, see compute_foot_position_velocity).
    "wave":        1.2,
    "ripple":      1.6,
    "metachronal": 1.2,
    "tetrapod":    1.6,
}

# Leg order for each gait (indices 0-5, in LEG_MOUNTS order)
GAIT_LEG_ORDERS = {
    "wave":        [0, 3, 2, 5, 1, 4],
    "ripple":      [0, 2, 4, 1, 3, 5],
    # tetrapod: 3 groups of 2 diagonally opposite legs (between tripod and
    # metachronal). Group 0 = R1+L3, group 1 = R3+L2, group 2 = R2+L1:
    # always 4 feet on the ground.
    "tetrapod":    [2, 1, 0, 0, 2, 1],
    # The "perimeter" order from the literature (R1->R2->R3->L3->L2->L1) was
    # tried and rejected: it lifts the two front legs (L1/R1) and the two rear
    # legs (R3/L3) in adjacent time slots, which shrinks the support base at
    # that moment. This order keeps those pairs apart.
    "metachronal": [2, 1, 0, 5, 4, 3],
}

# Number of phase slots (groups) per gait. Default 6 (wave/ripple/
# metachronal, one leg at a time). tetrapod has only 3 groups (2 diagonal
# legs each), so its phase offset is offset_index/3, not /6 (see
# get_leg_phase in gait.py).
GAIT_PHASE_GROUPS = {
    "wave": 6, "ripple": 6, "metachronal": 6,
    "tetrapod": 3,
}

DEFAULT_GAIT = "tripod"   # with 5 feet on the ground (metachronal), the system is stiffer and tolerates a leg that does not lift enough worse than with 3


# ============================================================
# COMMAND SMOOTHING (anti-jerk)
# ============================================================
# Time constant of the low-pass filter on the joystick commands.
# A larger tau makes the robot slower to react but protects the gears.
# Guide values:
#   0.04s  -> very responsive (almost instant)
#   0.08s  -> good compromise (default)
#   0.15s  -> conservative, recommended for the very first power-up
COMMAND_FILTER_TAU = 0.08   # seconds

# ASYMMETRIC time constant on RELEASE (deceleration).
# The step amplitude is proportional to the commanded speed: with tau=0.08s
# the speed collapsed in ~100ms on release, the amplitude went from ~110mm to
# 0 almost instantly and the feet snapped back to rest violently (more
# visible with large amplitudes). Fast ATTACK (COMMAND_FILTER_TAU, the robot
# starts as soon as you push the stick), smooth RETURN: decelerating slowly
# has no driving downside, a soft acceleration is felt immediately.
COMMAND_FILTER_TAU_RELEASE = 0.35   # seconds (deceleration only)

# Deadzone on the raw joystick commands: below this threshold the command is
# zero. Avoids micro drift when the stick is at rest.
COMMAND_DEADZONE = 0.05     # 5% of the range


# ============================================================
# MOTION SMOOTHING
# ============================================================
SERVO_SMOOTHING_FACTOR = 0.4   # 0 = never moves, 1 = instant. Typical: 0.3-0.5
CONTROL_LOOP_HZ = 50


# ============================================================
# DRIVING: gamepad / web modes
# ============================================================
# "Walk" mode: sticks -> real body speeds through the body velocity gait
# (compute_all_foot_positions_velocity) and a cadence/amplitude mixing law:
#   f = clamp(v_leg_max / WALK_STEP_PREF_MM, CADENCE_MIN, CADENCE_MAX)
#   L = v·(1-swing_ratio)/f, capped at WALK_STEP_MAX_MM
# Signs, speeds and law validated in the physics simulation (PyBullet):
# translation followed within ~10%, rotation under-delivered by ~50% (pivot
# slip, acceptable for manual driving).
WALK_SPEED_MAX_MMS  = 240.0  # max linear speed, stick fully pushed (mm/s).
# 240 is exactly where WALK_STEP_MAX_MM (100mm) becomes the limit
# (v = 100·1.2/0.5 = 240 at max cadence in tripod): above it the real speed
# does not grow (tested up to 320mm/s) unless the step budget grows too.
# PyBullet (tripod, production code path, DS3218MG servo speed): going from
# 200 to 240 raised the real body speed 178->213mm/s (+20%) AND lowered the
# total slip by 7%, with no clamp. Gaits with their own envelope
# (metachronal) are not limited by this constant.
WALK_OMEGA_MAX_RADS = 1.3    # max rotation speed (rad/s, clockwise = +). Pivot slip is ~50%, so the commanded omega must be well above the real omega wanted
WALK_STEP_PREF_MM   = 60.0   # preferred step amplitude (mixing law, mm)
WALK_STEP_MAX_MM    = 100.0  # max step amplitude (mm); above it the speed saturates
WALK_CADENCE_MIN_HZ = 0.15   # with a higher floor (0.3) the robot shuffled at low speed: small fast steps instead of a slower, longer stride
WALK_CADENCE_MAX_HZ = 1.2    # at top speed we want more AMPLITUDE per step, not more cadence (step_length = speed*(1-swing)/freq)
WALK_DEADMAN_S      = 0.5    # sticks released for this long -> walking stops (s)
STICKS_TIMEOUT_S    = 0.8    # no stick frame for this long -> sticks set to 0 (s)
                             # (gamepad/web link lost: the robot stops by itself)

# "Posture" modes: sticks -> 6DOF body pose (ik.solve_body_pose).
# Limits ~80% of the single axis ranges measured by
# sim/physics/run_pybullet.py --pose-test (seed 42). Combined poses clamp
# earlier, the IK stays safe (clamp).
POSE_DX_MAX_MM     = 50.0   # forward/backward translation (mm)
POSE_DY_UP_MM      = 90.0   # max body rise (mm)
# The real limit is pure leg extension (femur+tibia aligned): no joint clamp
# before it on any leg. Swept with ik.solve_body_pose at
# BODY_HEIGHT_DEFAULT = 124: every leg is out of reach above dy = +102.3mm.
# 90 keeps a 12mm margin. Raising BODY_HEIGHT_DEFAULT eats this budget (the
# total reach is fixed): recheck it if you change the height.
POSE_DY_DOWN_MM    = 30.0   # max body drop (mm)
# The limit going down is the tibia joint limit (L1 first, at dy = -32.1mm
# with the current SERVO_LIMITS_DEG). Past it the IK clamps the angle, the
# sent angle no longer matches the targeted ground point and the feet really
# slip (the target point itself stays exact). 30 = no clamp on the 6 legs.
# Recheck it whenever a tibia limit or BODY_HEIGHT_DEFAULT changes.
POSE_DZ_MAX_MM     = 38.0   # sideways translation (mm)
# Empirical compensation: standing still in posture2, the feet spread apart
# by ~20mm when the body rises to dy=+90mm (POSE_DY_UP_MM). No software or
# firmware cause was found (IK clamp, firmware clamp, real PWM range all
# checked). This reduces the REACH (horizontal foot distance, see REST_REACH)
# in proportion to dy, ONLY when standing still (see main.py::control_step,
# branch not cmds["walk"]).
POSE_DY_UP_REACH_COMPENSATION_MM = 20.0   # reach reduction at dy=+POSE_DY_UP_MM (mm, proportional between 0 and this value)
POSE_ROLL_MAX_DEG  = 15.0
POSE_PITCH_MAX_DEG = 17.0
POSE_YAW_MAX_DEG   = 15.0
POSE_SLEW_MM_S     = 100.0   # max speed of the pose translation (mm/s, safety)
# With a lower slew (60) plus the POSE_FILTER_TAU_S filter, reaching the full
# rise took more than 1.3s of stick held fully, so a short press felt
# "clamped" while the IK had no clamp at all. 100 shortens this; the filter
# still bounds the acceleration.
POSE_SLEW_DEG_S    = 40.0    # max speed of the pose rotation (deg/s)
# Smoothing ON TOP of the slew above. The slew bounds the SPEED but not the
# ACCELERATION: the pose starts and stops abruptly, which shows as a jerk at
# both ends of the motion. This low-pass filter gives a progressive start and
# stop; the slew is applied AFTER it as a safety net (a badly chosen tau can
# never make the pose faster than POSE_SLEW_*).
POSE_FILTER_TAU_S  = 0.18    # seconds

# -- Held CROSSING mode ------------------------------------------------------
# Held on R2 (see gamepad_bridge.py::CROSSING_HOLD_BUTTON): reduced speed,
# raised body and feet lifted much higher, to cross rough ground (cable, rug,
# door sill). Held rather than toggled: you cross the obstacle, release and
# walk on normally, and the robot is never left in this degraded mode.
# The step height below deliberately IGNORES GAIT_STEP_HEIGHT_MM (which caps
# the lift per gait for smoothness): a less pretty gait is accepted while
# crossing.
CROSSING_STEP_HEIGHT_MM = 85.0   # lift height while crossing (mm).
# Checked with the IK (full tripod and metachronal walk combined with the
# crossing dy): no out of reach position up to 125mm, growing angle clamps
# above 75mm. 85mm steps clearly over obstacles with few clamps (22/480
# points, vs 0 at 65-75mm).
CROSSING_SPEED_SCALE    = 0.45   # multiplies the commanded speed while held

# Minimum swing duration while crossing. CROSSING_STEP_HEIGHT_MM ignores the
# per gait lift cap, but nothing then guaranteed enough REAL swing time for
# the servo to finish lifting and landing the leg: in tripod (no entry in
# control_modes.py::GAIT_MIN_SWING_DURATION_S, generic 0.20s floor) the robot
# lifted a trio before the previous one had landed and swayed, while
# metachronal (own 0.50s floor) was fine. Blended in progressively like
# CROSSING_STEP_HEIGHT_MM (see control_modes.py::crossing_freq_cap), and it
# never LOWERS a gait's own floor (max of both). Not yet tested on the robot.
CROSSING_MIN_SWING_DURATION_S = 0.55   # seconds

# The body boost goes through `dy` (pose parameter, see main.py::control_step),
# NOT through `body_h`: the foot target AND the "neutral" reference
# (ik.py::_neutral_offsets) are both computed with get_rest_foot_position(i,
# body_h) with the SAME body_h, so their difference (the angle really
# commanded) is always zero whatever body_h is. This was a real bug: R2
# never raised the body. dy is the only thing that moves the foot target
# relative to that neutral reference (same as the left stick in posture2).
CROSSING_BODY_HEIGHT_BOOST_MM = 40.0   # added to dy while held (mm): more ground
# clearance to pass over the obstacle, not just higher feet. Stays below
# POSE_DY_UP_MM (checked: no clamp).
# Entry/exit ramp: without it body height, step height and speed switched at
# once when R2 was pressed or released (up to 42.6mm foot jump measured).
# Same idea as POSE_FILTER_TAU_S: progressive normal <-> crossing blend. Short
# enough that a brief press still converges, still a ramp, not a jump.
CROSSING_BLEND_TAU_S = 0.18   # seconds

# Gait change while walking: the phase matching (see main.py::control_step)
# finds the BEST phase of the new gait but would still jump to it at once.
# During this window both trajectories (old gait, still moving on; new gait,
# from the matched phase) are computed in parallel and blended foot by foot.
# The residual jump this blend must absorb can reach 125mm (exhaustive search
# like the real code). This is not a flaw of the matching but a real
# geometric mismatch between gaits: GAIT_RADIAL_AMPLITUDE_MM (65/50/0mm)
# moves the swinging legs independently of the speed, and no phase of a gait
# at 0mm can match a leg in mid radial excursion of a gait at 65mm. With
# tau=0.30s the worst case moved at ~264mm/s on average over the first time
# constant: violent. At 0.80s it is ~99mm/s, much softer, and a slow
# transition while walking is fine. Standing still the switch stays immediate
# (see `real_walk` in main.py::control_step), this value does not apply.
GAIT_SWITCH_BLEND_S = 0.80

# ---- Stopping the walk ------------------------------------------------------
# Problem: releasing the stick brought the feet back to neutral violently,
# even more visible when walking slowly. The old hard snap to rest also
# served as a RESET: stand_up() and sit_down() (startup.py) used to start
# from rest_pose(). Attempts that removed the snap without replacing it left
# the robot frozen with a leg in the air, or refused to sit down. Rejected on
# the robot too: dragging grounded feet back to rest (even 5-10mm scrapes
# the floor and strains the servos) and re-stepping every leg (useless
# stepping on the spot). Current behavior:
#
# FINISH STOPPING. The deadman (WALK_DEADMAN_S = 0.5s) cuts the walk well
# before the command has decayed (COMMAND_FILTER_TAU_RELEASE = 0.35s, ~1.75s
# to reach zero). At that instant a leg can be IN THE AIR (up to 23mm high)
# and the feet up to 57mm from rest: they used to be snapped to the ground
# and to rest in ONE tick. So walking is extended until the robot has really
# finished stopping: every foot grounded and close to rest. Legs already
# grounded and well placed do not move.
#
# Grounded test tolerance (mm) for hold_legs, which reads `f[1]` on
# self._last_target_feet. The gait writes a literal `lift = 0.0` for a
# grounded leg, but after an emote or a gesture
# main.py::_reset_foot_state(hold_wires=...) rebuilds the feet through
# ik.unsolve_body_pose (IK/FK round trip, 0.01 to 0.2mm of real noise). With
# a near zero tolerance that noise made legs look lifted and they took a
# useless full step back to neutral. 0.5mm is large next to that noise and
# invisible in a real swing (a leg spends a fraction of a tick there before
# touching down).
FOOT_GROUNDED_EPS_MM = 0.5
# A foot LESS than this distance (mm) from its rest position simply stays
# where it is: no step, no scraping. Beyond it, the foot takes ONE step back.
# Moving a GROUNDED foot always rubs it on the floor, however gentle the ramp;
# the only clean move is a real step, foot lifted. But stepping a leg that is
# already well placed is useless stepping on the spot. Below the threshold
# nothing moves; above it the step is useful by construction (it brings the
# foot back by more than 40mm).
# As a result the robot stops within this distance of its rest pose, not
# exactly on it. That is the normal walking support polygon, and
# stand_up()/sit_down() start from the REAL pose (see
# startup.py::sit_down, from_wires).
STOP_STEP_THRESHOLD_MM = 40.0
WALK_FINISH_STEP_MAX_S = 2.5       # safety net: never extend the walk longer than this (s)

# Permanent body tilt compensation (mechanical calibration, not a command),
# applied ALL THE TIME in control_modes.py::update() on top of the stick
# pose. Measure it with calibration/calibrate_body_level.py (robot STANDING
# on the floor, a real spirit level on top), not by eye: a visual estimate
# was not reliable.
BODY_ROLL_TRIM_DEG = 0.0    # degrees. Disabled: a non zero value caused a jerk
                             # (most visible on R3) when control_step() takes
                             # over from startup.py::stand_up() (two different
                             # pose computations: rest_pose() without tilt vs
                             # solve_body_pose() with it). Re-measure with
                             # calibration/calibrate_body_level.py.
BODY_PITCH_TRIM_DEG = 0.0    # same


# ============================================================
# NETWORK & I2C
# ============================================================
I2C_BUS            = 1
PCA9685_ADDRESSES  = [0x40, 0x41]
PCA9685_FREQUENCY  = 50    # Hz

WEBSOCKET_HOST = "0.0.0.0"
WEBSOCKET_PORT = 8000


# ============================================================
# SAFETY
# ============================================================
SAFETY_SPEED_LIMIT = 1.5   # relaxed to test at walking pace (cycle ~0.7-1s)
SAFETY_ENABLE      = True  # set to False once confident

# VL53L1X ToF sensor under the front of the body (see tof.py), on the Pi's
# I2C (bus I2C_BUS, address 0x29, no conflict). Blocks Rocky's FORWARD walk
# (autonomous mode) when an obstacle is closer than the threshold; turning
# and backing up stay allowed (that is how it gets free). Tune the values
# with diagnostics/tof_diag.py once the sensor is mounted.
TOF_ENABLE            = True    # False = no sensor at all (no I2C attempt)
TOF_REQUIRED          = False   # True = without a responding sensor, Rocky does not walk forward at all
TOF_OBSTACLE_MM       = 250     # obstacle closer than this -> forward walk blocked (mm)
TOF_CLEAR_MARGIN_MM   = 40      # hysteresis: unblocks beyond threshold + margin (mm)
TOF_BLOCK_READINGS    = 2       # consecutive readings under the threshold to block
TOF_CLEAR_READINGS    = 3       # consecutive readings beyond it to unblock
TOF_STALE_S           = 0.5     # no reading for this long -> considered blocked (s)
TOF_TIMING_BUDGET_MS  = 33      # ~30 readings/s
TOF_ROI               = (4, 4)  # reduced measuring zone (SPADs): narrow beam, sees less floor
TOF_ROI_CENTER        = None    # center SPAD of the zone (None = center, 199); to tune
TOF_FLOOR_MARGIN_MM   = 60      # the threshold stays below the floor distance seen at calibration (mm)
TOF_MIN_FLOOR_MM      = 120     # floor seen closer than this: sensor tilted too far down (warns, mm)


# ============================================================
# DERIVED UTILITIES (do not edit)
# ============================================================
SERVO_PWM_MIN_ABSOLUTE = 100
SERVO_PWM_MAX_ABSOLUTE = 650
REST_REACH = 135  # Rest reach of the legs (mm): horizontal distance from the leg mount point to the foot, along the coxa direction. Lower = feet closer to the body
