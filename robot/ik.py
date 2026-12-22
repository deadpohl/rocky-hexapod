# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
ik.py -- Inverse kinematics for a 3-DOF leg

Direct port of the `solveleg` function validated in the 3D simulator.

Update D (hardware safety):
  - Output angles are clamped to the joint limits defined in config.py.
  - New 'clamped' field in the result to signal saturation.
  - 'valid' = insufficient geometric reach (unchanged).
  - 'clamped' = an angle was bounded, so the real position differs from the
    requested one.
"""

from math import atan2, sqrt, acos, sin, cos, pi, radians, degrees
from config import (
    COXA_LENGTH, FEMUR_LENGTH, TIBIA_LENGTH, FOOT_RADIUS_MM,
    LEG_MOUNTS,
    joint_limits,
    REST_COXA_DEG, REST_FEMUR_DEG, REST_TIBIA_DEG,
    SERVO_TRIM_DEG,
)


def clamp(value, lo, hi):
    """Bound value between lo and hi."""
    return max(lo, min(hi, value))


def _wrap_pi(rad):
    """Bring an angle (radians) back into [-pi, pi) (modulo; +pi itself maps
    to -pi, same physical angle). Without this, a foot whose absolute angle
    crosses the atan2 cut at +-180 deg produces a 360 deg jump on
    coxa_relative: critical on L3/R3 (base_ang +-147 deg, measured case:
    yaw=18 deg -> +32.6 deg, yaw=19 deg -> -99.6 deg, hits the limit in one
    tick)."""
    return (rad + pi) % (2 * pi) - pi


def _ik_core(leg_index, foot_world, body_height):
    """
    Geometric core of the IK: computes the ABSOLUTE angles (before the
    neutral offset and before clamping) for a leg.

    Returns dict: coxa_deg, femur_deg, tibia_deg (absolute), valid,
                  coxa_angle, coxa_end, femur_angle, shoulder
    """
    fx, fy, fz = foot_world
    fy = fy + FOOT_RADIUS_MM   # the IK aims at the center of the foot ball
    mount_x, mount_z, base_ang_deg, group, label = LEG_MOUNTS[leg_index]

    shoulder = (mount_x, body_height, mount_z)

    # Step 1: coxa angle (horizontal rotation)
    dx = fx - shoulder[0]
    dz = fz - shoulder[2]
    coxa_angle = atan2(dz, dx)

    coxa_end = (
        shoulder[0] + cos(coxa_angle) * COXA_LENGTH,
        body_height,
        shoulder[2] + sin(coxa_angle) * COXA_LENGTH,
    )

    # Step 2: femur + tibia (2D problem in the vertical plane)
    dx2 = fx - coxa_end[0]
    dz2 = fz - coxa_end[2]
    h_dist = sqrt(dx2*dx2 + dz2*dz2)
    v_dist = fy - coxa_end[1]
    d = sqrt(h_dist*h_dist + v_dist*v_dist)

    valid = True
    max_reach = FEMUR_LENGTH + TIBIA_LENGTH - 0.5
    d_clamped = d
    if d > max_reach:
        d_clamped = max_reach
        valid = False
    if d_clamped < 1:
        d_clamped = 1
        valid = False

    # Law of cosines
    cos_knee = (FEMUR_LENGTH**2 + TIBIA_LENGTH**2 - d_clamped**2) / (2 * FEMUR_LENGTH * TIBIA_LENGTH)
    knee_angle = acos(clamp(cos_knee, -1.0, 1.0))

    cos_hip = (FEMUR_LENGTH**2 + d_clamped**2 - TIBIA_LENGTH**2) / (2 * FEMUR_LENGTH * d_clamped)
    hip_sub = acos(clamp(cos_hip, -1.0, 1.0))

    reach_angle = atan2(v_dist, h_dist)
    femur_angle = reach_angle + hip_sub
    tibia_angle = pi - knee_angle

    base_ang_rad = radians(base_ang_deg)
    coxa_relative = _wrap_pi(coxa_angle - base_ang_rad)

    return {
        "coxa_deg":    degrees(coxa_relative),
        "femur_deg":   degrees(femur_angle),
        "tibia_deg":   degrees(tibia_angle),
        "valid":       valid,
        "coxa_angle":  coxa_angle,
        "coxa_end":    coxa_end,
        "femur_angle": femur_angle,
        "shoulder":    shoulder,
    }


# Cache of the neutral offsets (femur, tibia) per (leg, body_height).
# The rest pose must correspond to 0 deg servo (PWM mid) on all 3 joints.
# The rest coxa is already 0 (coxa - base_ang); only femur/tibia need an
# absolute offset subtracted so that "rest = 0 deg", per the contract in
# config.py ("JOINT LIMITS (degrees relative to the rest position)").
_NEUTRAL_CACHE = {}


def _neutral_offsets(leg_index, body_height=None):
    """(femur_abs, tibia_abs) of the rest pose, subtracted from the IK output.
    Always the rest at BODY_HEIGHT_DEFAULT, so body_height is a real height
    (the argument is ignored, kept for the callers)."""
    if leg_index not in _NEUTRAL_CACHE:
        from config import BODY_HEIGHT_DEFAULT
        rest_foot = get_rest_foot_position(leg_index, BODY_HEIGHT_DEFAULT)
        rest = _ik_core(leg_index, rest_foot, BODY_HEIGHT_DEFAULT)
        _NEUTRAL_CACHE[leg_index] = (rest["femur_deg"], rest["tibia_deg"])
    return _NEUTRAL_CACHE[leg_index]


def solve_leg(leg_index, foot_world, body_height):
    """
    Inverse kinematics for a 3-DOF leg.

    Args:
        leg_index:    leg index (0-5) in LEG_MOUNTS
        foot_world:   tuple (x, y, z) target foot position (world coords)
        body_height:  body height (Y of the shoulder center)

    Returns:
        dict with keys:
            coxa_deg, femur_deg, tibia_deg: servo angles (degrees), after clamping
            valid:   bool, False if the position is out of geometric reach
            clamped: bool, False if all angles are within their physical limits.
                     True if at least one angle was saturated (position
                     approximated, not exact).
            joints:  dict shoulder, coxa_end, knee, foot (debug)
    """
    core = _ik_core(leg_index, foot_world, body_height)
    coxa_angle  = core["coxa_angle"]
    coxa_end    = core["coxa_end"]
    femur_angle = core["femur_angle"]
    shoulder    = core["shoulder"]
    valid       = core["valid"]

    # ============================================================
    # Neutral offset: femur/tibia are expressed RELATIVE to the rest pose
    # (rest = 0 deg = PWM mid), the same way the coxa already is via base_ang.
    # ============================================================
    femur_neutral, tibia_neutral = _neutral_offsets(leg_index, body_height)

    coxa_deg_raw  = core["coxa_deg"]
    femur_deg_raw = core["femur_deg"] - femur_neutral
    tibia_deg_raw = core["tibia_deg"] - tibia_neutral

    # ============================================================
    # Rest "foot on the ground" offset (flat mount -> software rest). Default 0.
    # + mechanical trim PER SERVO (horn play on the splines, see config.py).
    # ============================================================
    label = LEG_MOUNTS[leg_index][4]
    coxa_wire_raw  = coxa_deg_raw  + REST_COXA_DEG  + SERVO_TRIM_DEG[f"{label}_coxa"]
    femur_wire_raw = femur_deg_raw + REST_FEMUR_DEG + SERVO_TRIM_DEG[f"{label}_femur"]
    tibia_wire_raw = tibia_deg_raw + REST_TIBIA_DEG + SERVO_TRIM_DEG[f"{label}_tibia"]

    # ============================================================
    # Clamping to the physical joint limits (safety update D).
    # ABSOLUTE bounds per servo (final wire degrees), see joint_limits() in
    # config.py. Applied AFTER REST+TRIM: the bound depends only on the angle
    # actually sent, so it cannot go stale if REST_*_DEG/SERVO_TRIM_DEG change
    # later (see config.py for the history).
    # ============================================================
    coxa_lo,  coxa_hi  = joint_limits(label, "coxa")
    femur_lo, femur_hi = joint_limits(label, "femur")
    tibia_lo, tibia_hi = joint_limits(label, "tibia")
    coxa_deg  = clamp(coxa_wire_raw,  coxa_lo,  coxa_hi)
    femur_deg = clamp(femur_wire_raw, femur_lo, femur_hi)
    tibia_deg = clamp(tibia_wire_raw, tibia_lo, tibia_hi)

    # Was any angle saturated?
    clamped = (
        coxa_deg  != coxa_wire_raw  or
        femur_deg != femur_wire_raw or
        tibia_deg != tibia_wire_raw
    )

    if clamped:
        # Useful log while testing, remove if too verbose in production
        pass  # print(f"[IK CLAMP] {label} coxa={coxa_deg_raw:.1f}->{coxa_deg:.1f} "
              #       f"femur={femur_deg_raw:.1f}->{femur_deg:.1f} "
              #       f"tibia={tibia_deg_raw:.1f}->{tibia_deg:.1f}")

    # Knee position (debug/visualization, computed before clamping)
    knee = (
        coxa_end[0] + cos(coxa_angle) * FEMUR_LENGTH * cos(femur_angle),
        coxa_end[1] + FEMUR_LENGTH * sin(femur_angle),
        coxa_end[2] + sin(coxa_angle) * FEMUR_LENGTH * cos(femur_angle),
    )

    return {
        "coxa_deg":  coxa_deg,
        "femur_deg": femur_deg,
        "tibia_deg": tibia_deg,
        "valid":     valid,
        "clamped":   clamped,
        "joints": {
            "shoulder": shoulder,
            "coxa_end": coxa_end,
            "knee":     knee,
            "foot":     foot_world,
        },
    }


def _body_rotation(roll_deg, pitch_deg, yaw_deg):
    """
    Body-to-world rotation matrix (3x3, lists), rest axes
    (X=forward, Y=up, Z=left), right-hand rule:
        roll+  (around X): the body tilts LEFT
        pitch+ (around Z): the nose goes UP
        yaw+   (around Y): turns CLOCKWISE seen from above
    Application order: yaw -> pitch -> roll (R = Ry*Rz*Rx), rotation around
    the body CENTER. Conventions match rotation=+1 clockwise in gait.py.
    """
    r, p, y = radians(roll_deg), radians(pitch_deg), radians(yaw_deg)
    cr, sr = cos(r), sin(r)
    cp, sp = cos(p), sin(p)
    cy, sy = cos(y), sin(y)
    # Ry(yaw) @ Rz(pitch) @ Rx(roll), expanded by hand (no numpy here)
    return [
        [cy*cp, -cy*sp*cr + sy*sr,  cy*sp*sr + sy*cr],
        [sp,     cp*cr,            -cp*sr           ],
        [-sy*cp, sy*sp*cr + cy*sr, -sy*sp*sr + cy*cr],
    ]


def solve_body_pose(dx=0.0, dy=0.0, dz=0.0,
                    roll_deg=0.0, pitch_deg=0.0, yaw_deg=0.0,
                    body_height=None, reach=None, feet_world=None,
                    pivot_x=0.0):
    """
    IK of the 6 legs for a generalized (quasi-static) body POSE: the body
    translates (dx, dy, dz, mm) and rotates (roll/pitch/yaw, degrees) around
    its center, the FEET STAY FIXED on the ground; each foot target is
    re-expressed in the moved body frame before going through solve_leg()
    (which alone is responsible for the SERVO_LIMITS_DEG clamp and the
    neutral offsets: nothing is duplicated here).

    Deltas relative to the neutral rest pose (all 0 = strictly identical to
    solve_leg(get_rest_foot_position()), exact round-trip). Translations in
    the rest frame: dx+=forward, dy+=up, dz+=left. Rotations: see
    _body_rotation (roll+=tilts left, pitch+=nose up, yaw+=clockwise from above).

    feet_world: the 6 foot positions to hold (default: rest positions at
    body_height/reach; used later to apply a body pose while the feet are
    somewhere other than rest).

    pivot_x: shifts the ROTATION CENTER (roll/pitch/yaw) along X, default 0.0
    (geometric center of the body, unchanged for every existing caller). A
    strong pitch combined with a strong rise (dy) demands a reach from the
    FRONT legs beyond their physical length (the center moves away from the
    ground in front more than it gets closer behind); moving pivot_x to the
    front legs' mount X (config.LEG_MOUNTS[0][0]) removes that extra reach
    requirement for them (they become the pivot), at the cost of more reach
    at the back (which has more margin). Validated geometrically: dy=+90 /
    pitch=+17 deg goes from invalid (L1/R1) to valid with this pivot.
    """
    from config import BODY_HEIGHT_DEFAULT
    if body_height is None:
        body_height = BODY_HEIGHT_DEFAULT
    if feet_world is None:
        feet_world = [get_rest_foot_position(i, body_height, reach)
                      for i in range(6)]

    R = _body_rotation(roll_deg, pitch_deg, yaw_deg)
    cx, cy, cz = pivot_x, body_height, 0.0   # body center, neutral pose

    results = []
    for i in range(6):
        fx, fy, fz = feet_world[i]
        fy = fy + FOOT_RADIUS_MM   # rotate the ball center: the foot rolls, it does not tilt
        # World foot -> moved body frame: p_body = R^T (f - c - t), then the
        # neutral center is re-added to keep solve_leg's input convention
        # (body at (0, body_height, 0), ground at y=0).
        vx, vy, vz = fx - cx - dx, fy - cy - dy, fz - cz - dz
        px = R[0][0]*vx + R[1][0]*vy + R[2][0]*vz + cx
        py = R[0][1]*vx + R[1][1]*vy + R[2][1]*vz + cy
        pz = R[0][2]*vx + R[1][2]*vy + R[2][2]*vz + cz
        results.append(solve_leg(i, (px, py - FOOT_RADIUS_MM, pz), body_height))
    return results


def unsolve_body_pose(wires, dx=0.0, dy=0.0, dz=0.0,
                      roll_deg=0.0, pitch_deg=0.0, yaw_deg=0.0,
                      body_height=None, pivot_x=0.0):
    """Exact inverse of solve_body_pose: wire angles of the 6 legs + the SAME
    pose (dx,dy,dz,roll,pitch,yaw,body_height,pivot_x) that produced them ->
    foot positions in the ABSOLUTE BODY frame (feet_world), the format
    expected by gait.py / target_feet.

    Round-trip guaranteed: solve_body_pose(pose, feet_world=F) -> wires;
    unsolve_body_pose(wires, SAME pose) -> F, modulo IK clamping (if an angle
    was saturated in solve_leg, the round-trip is no longer exact; not our
    use case, reserved for neutral/reachable poses).

    Created for main.py::Hexapod._reset_foot_state: after an emote or a
    gesture (which write wire angles directly to the driver, outside the
    normal gait/pose cycle), the EQUIVALENT foot position must be
    reconstructed in the body frame so that the next control_step tick,
    going back through solve_body_pose with the SAME pose, recovers exactly
    the same wire angles. Without this, ignoring the pose (even just the
    chassis's permanent trim, ALWAYS active, see control_modes.py::
    BODY_ROLL_TRIM_DEG/PITCH_TRIM_DEG) introduces a jump measured at 16.7mm
    on the next tick, even though nothing moved."""
    from fk import fk_leg   # local import: fk.py already imports ik.py (cycle)
    if body_height is None:
        body_height = BODY_HEIGHT_DEFAULT
    R = _body_rotation(roll_deg, pitch_deg, yaw_deg)
    cx, cy, cz = pivot_x, body_height, 0.0
    out = []
    for i in range(6):
        px, py, pz = fk_leg(i, *wires[i], body_height)["ball"]
        vx, vy, vz = px - cx, py - cy, pz - cz
        # Inverse of p = R^T(f-c-t)+c (see solve_body_pose): f = R(p-c)+c+t.
        fx = R[0][0]*vx + R[0][1]*vy + R[0][2]*vz + cx + dx
        fy = R[1][0]*vx + R[1][1]*vy + R[1][2]*vz + cy + dy
        fz = R[2][0]*vx + R[2][1]*vy + R[2][2]*vz + cz + dz
        out.append((fx, fy - FOOT_RADIUS_MM, fz))
    return out


def get_rest_foot_position(leg_index, body_height=None, reach=None):
    """
    Rest (on the ground) position of leg leg_index's foot.

    reach: horizontal spread of the foot relative to the mount axis (mm).
           None -> config.REST_REACH (default 150mm). A value outside the
           reachable geometric range produces an IK 'clamped'/'invalid'
           result (already handled and shown downstream by solve_leg).
    """
    from config import BODY_HEIGHT_DEFAULT, REST_REACH
    if body_height is None:
        body_height = BODY_HEIGHT_DEFAULT
    if reach is None:
        reach = REST_REACH

    mount_x, mount_z, base_ang_deg, _, _ = LEG_MOUNTS[leg_index]
    a = radians(base_ang_deg)

    return (
        mount_x + cos(a) * reach,
        0.0,
        mount_z + sin(a) * reach,
    )


if __name__ == "__main__":
    print("IK test with clamping")
    print("=" * 50)
    from config import BODY_HEIGHT_DEFAULT, REST_REACH
    for i in range(6):
        rest = get_rest_foot_position(i, BODY_HEIGHT_DEFAULT)
        result = solve_leg(i, rest, BODY_HEIGHT_DEFAULT)
        label = LEG_MOUNTS[i][4]
        flags = []
        if not result['valid']:   flags.append("OUT OF REACH")
        if result['clamped']:     flags.append("CLAMPED")
        flag_str = " ⚠ " + ", ".join(flags) if flags else " ✓"
        print(f"{label}: coxa={result['coxa_deg']:6.1f}°  "
              f"femur={result['femur_deg']:6.1f}°  "
              f"tibia={result['tibia_deg']:6.1f}°{flag_str}")
