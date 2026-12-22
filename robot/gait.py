# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
gait.py -- Walking gait algorithms

Computes foot positions from the gait, time, and movement commands. Logic
matches the validated 3D simulator.

Key principles:
  - The foot tip follows a LINEAR trajectory relative to the ground.
  - The movement direction is a normalized vector (move_x, move_z).
  - Rotation is an independent tangential component, per leg.
  - Both combine as vectors: the resulting step is their sum.
"""

from math import sin, cos, pi, sqrt, radians
from ik import get_rest_foot_position
from config import (
    LEG_MOUNTS, GAIT_SWING_RATIOS, GAIT_FREQUENCIES, GAIT_LEG_ORDERS,
    GAIT_PHASE_GROUPS, SWING_LIFT_RISE_FRACTION,
    SWING_LIFTOFF_FRACTION, SWING_TOUCHDOWN_FRACTION,
)


def _quintic_ease(u):
    """
    Quintic time reparametrization ('S-curve' smoothing): u (0..1) -> s (0..1)
    with s(0)=0, s(1)=1, and BOTH speed and acceleration zero at both ends
    (unlike a plain cosine, which only zeroes speed). Applied to the phase
    parameter before the cos/sin profiles below, it removes the vertical
    foot-speed discontinuity at landing (a likely source of jerk on ground
    contact) without changing the trajectory's geometric shape. Inspired by
    the quintic-polynomial swing trajectories of the godunko/hexapod project
    (see ROADMAP, References).
    """
    return u * u * u * (u * (u * 6 - 15) + 10)


def _asymmetric_lift(u, rise_frac=0.5):
    """Lift envelope 0..1 (multiplied by step_height) -- same formula as the
    old symmetric profile (sin(_quintic_ease(u)*pi)), but the time axis is
    first WARPED (remapped u->u', piecewise linear) so the peak (u'=0.5)
    falls at u=rise_frac instead of u=0.5. At rise_frac=0.5 this remap is the
    IDENTITY (u'=u), an exact equivalence with the old profile (checked
    numerically, diff=0 over the whole interval), so rise_frac=0.5 remains a
    real rollback switch if needed.

    Smoothness at the boundaries is guaranteed for ANY rise_frac, despite the
    non-smooth remap (piecewise linear, discontinuous slope at u=rise_frac):
    - at u=0 and u=1: _quintic_ease has zero slope AND zero curvature at its
      own 0/1 bounds, so d(lift)/du=0 regardless of the remap's (finite)
      slope there (chain rule, the zero factor wins);
    - at the peak (u=rise_frac, u'=0.5): sin(pi*u') itself has zero slope at
      u'=0.5 (cos(pi/2)=0), which exactly absorbs the remap's slope
      discontinuity, d(lift)/du=0 on both sides despite the underlying kink.
    rise_frac < 0.5 makes the foot reach full height earlier in ABSOLUTE time
    (see config.py::SWING_LIFT_RISE_FRACTION for the reasoning), without ever
    forcing a non-zero speed at liftoff."""
    if u < rise_frac:
        u_prime = 0.5 * (u / rise_frac)
    else:
        u_prime = 0.5 + 0.5 * ((u - rise_frac) / (1.0 - rise_frac))
    return sin(_quintic_ease(u_prime) * pi)


def get_leg_phase(gait_name, leg_index, t):
    """
    Returns the local phase (0..1) of leg leg_index.

    t: global cycle phase (0..1, advances by dt*freq*0.25 each tick)
    """
    if gait_name == "tripod":
        # 2 groups: A (L1, L3, R2) and B (R1, L2, R3), offset by 0.5
        is_group_a = LEG_MOUNTS[leg_index][3] == 'A'
        return (t + (0.0 if is_group_a else 0.5)) % 1.0

    # wave, ripple, metachronal, tetrapod: offset distributed per the order.
    # n_groups generalizes the old fixed /6 divisor -- tetrapod only has 3
    # groups (2 diagonal legs per group) instead of 6 (one leg at a time),
    # see GAIT_PHASE_GROUPS in config.py.
    order = GAIT_LEG_ORDERS.get(gait_name)
    if order is None:
        return t % 1.0
    offset_index = order[leg_index]
    n_groups = GAIT_PHASE_GROUPS.get(gait_name, 6)
    return (t + offset_index / n_groups) % 1.0


# -- Chassis sag compensation --------------------------------------------
# Diagnosis: corner legs (L1/R1/L3/R3) showed a lift deficit (L3/R3 ~10mm
# short of the targeted 38mm, L1/R1 almost none, L2/R2 fine) only in
# wave/ripple/metachronal, never in tripod. The leg kinematics themselves
# were confirmed correct (an isolated leg in the air lifts exactly the
# computed mm); the deficit comes from the CHASSIS sagging locally at the
# corner that is lifting. Tripod is unaffected because both corner legs on
# the same side lift TOGETHER, braced by a triangulated diagonal support on
# the other side; wave/ripple/metachronal lift a single corner leg at a
# time, without that support.
# Two fixes were tried:
#   1. Body pitch/roll compensation (corner_lift_compensation, tilting the
#      chassis to relieve the lifting corner): ABANDONED. The mechanical
#      asymmetry needed per-leg tuning, and even reduced to 3 degrees it
#      triggered unwanted leg slip.
#   2. Targeted lift height boost (CORNER_LIFT_BOOST_MM, +20mm on
#      L1/L3/R1/R3 only, never in tripod): KEPT, it visibly helped.
# Later removed on the bet that a stiffer chassis base no longer needed it,
# then restored after a leg (L3 in metachronal) was again seen dragging
# instead of lifting, the same corner-leg symptom as before: the base is
# stiffer but not fully rigid.
# A later test with the boost removed (after the exact-rotation and
# L1_tibia-limit fixes) showed it brings no net benefit anymore, and it does
# not explain a separate metachronal jerkiness (cause still unidentified).
# Reset to zero; the mechanism is kept in place (just disabled) in case it
# is needed again.
CORNER_LIFT_BOOST_MM = {
    "L1": 0.0,
    "L3": 0.0,
    "R1": 0.0,
    "R3": 0.0,
}


def corner_step_height(gait_name, label, base_step_height):
    """Lift height for this leg, with the CORNER_LIFT_BOOST_MM extra if this
    is a corner leg on an affected gait (see rationale above)."""
    if gait_name == "tripod":
        return base_step_height
    return base_step_height + CORNER_LIFT_BOOST_MM.get(label, 0.0)


def compute_foot_position(gait_name, leg_index, t, step_length, step_height,
                          move_x=1.0, move_z=0.0, rotation=0.0, body_height=None,
                          reach=None):
    """
    Computes the target foot position for leg leg_index at time t.

    Linear trajectory: during stance the foot moves back to push the robot
    forward. During swing it returns forward through the air.

    Args:
        gait_name    : gait name ('tripod', 'wave', 'ripple', 'metachronal')
        leg_index    : leg index (0-5)
        t            : global cycle phase (0..1)
        step_length  : step length (mm)
        step_height  : foot lift height (mm)
        move_x       : forward/back direction (-1..+1), forward = +1
        move_z       : lateral direction (-1..+1), left = -1, right = +1
        rotation     : rotation in place (-1..+1), clockwise = +1
        body_height  : body height (mm), uses BODY_HEIGHT_DEFAULT if None
        reach        : horizontal foot spread at rest (mm), uses
                       config.REST_REACH if None

    Returns:
        (x, y, z) world target position of the foot (mm)
    """
    rest = get_rest_foot_position(leg_index, body_height, reach)
    phase = get_leg_phase(gait_name, leg_index, t)
    swing_ratio = GAIT_SWING_RATIOS.get(gait_name, 0.5)
    step_height = corner_step_height(gait_name, LEG_MOUNTS[leg_index][4], step_height)

    # ---- Offset by phase ----
    #   swing (0..swing_ratio)  : foot in the air, moves from -L/2 to +L/2
    #   stance (swing_ratio..1) : foot on the ground, moves from +L/2 to -L/2
    if phase < swing_ratio:
        # COSINE profile + quintic smoothing, anti-resonance: the foot speed
        # (especially the lift) goes to zero smoothly at landing instead of
        # snapping, which avoids exciting the tibia's resonance.
        u = _quintic_ease(phase / swing_ratio)           # 0..1, quintic-smoothed
        fwd = -(step_length / 2) * cos(u * pi)           # -L/2 -> +L/2 (ease in/out)
        lift = sin(u * pi) * step_height
    else:
        # CONSTANT horizontal speed (linear, no ease) during stance. Required
        # once several legs can be on the ground AT THE SAME TIME at
        # different local progressions (wave/ripple/metachronal): with an
        # eased profile (speed varying with progression), two legs
        # simultaneously on the ground but at different progressions would
        # each demand a different body speed at the same instant, which can
        # only be resolved by forced slip. Measured in physics simulation
        # (PyBullet): 5 to 8x more slip than tripod with the old eased
        # profile. Tripod (grounded legs always at the same progression,
        # never in conflict) is unaffected by this change: same start/end
        # positions for the phase.
        u = (phase - swing_ratio) / (1.0 - swing_ratio)  # 0..1, linear
        fwd = (step_length / 2) - step_length * u          # +L/2 -> -L/2, constant speed
        lift = 0.0

    # ---- Translation vector (linear movement) ----
    # Normalize the direction vector (avoids division by zero).
    # dir_z is NEGATED: real-robot testing showed move_z=-1 ("left" per the
    # docs) made the robot go RIGHT. The docs convention (left=-1, right=+1)
    # stays correct from the caller's point of view; only the internal sign
    # applied here changes.
    dir_mag = sqrt(move_x * move_x + move_z * move_z)
    if dir_mag > 0.01:
        dir_x = move_x / dir_mag
        dir_z = -move_z / dir_mag
    else:
        dir_x = 0.0
        dir_z = 0.0

    tx_lin = dir_x * fwd
    tz_lin = dir_z * fwd

    # ---- Tangential rotation vector (per leg) ----
    # Each leg has its own tangential vector perpendicular to its radius.
    # (-sin(baseAng), cos(baseAng)) is the tangential unit vector.
    # rotation is NEGATED: real-robot testing showed rotation=+1 ("clockwise/
    # right" per the docs) made the robot turn LEFT. The -1 sign here
    # corrects this to match the documented clockwise=+1 convention, without
    # changing the docs or the caller's API.
    mount_x, mount_z, base_ang_deg, _, _ = LEG_MOUNTS[leg_index]
    a = radians(base_ang_deg)
    rot = -rotation
    tx_rot = -sin(a) * rot * fwd
    tz_rot =  cos(a) * rot * fwd

    # ---- Sum of both contributions ----
    x = rest[0] + tx_lin + tx_rot
    y = lift
    z = rest[2] + tz_lin + tz_rot

    return (x, y, z)


def compute_all_foot_positions(gait_name, t, step_length, step_height,
                                move_x=1.0, move_z=0.0, rotation=0.0,
                                body_height=None, reach=None):
    """
    Computes the 6 foot positions at time t.

    Returns:
        list of 6 (x, y, z) tuples
    """
    return [
        compute_foot_position(
            gait_name, i, t, step_length, step_height,
            move_x, move_z, rotation, body_height, reach
        )
        for i in range(6)
    ]


def compute_foot_position_velocity(gait_name, leg_index, t, vx, vz, omega,
                                    step_height, body_height=None,
                                    freq=None, step_max=None, rot_max_deg=None,
                                    radial_amplitude=0.0, anchors=None, dt=None,
                                    hold_legs=None):
    """
    "Body velocity" variant of compute_foot_position.

    Instead of normalized move_x/move_z/rotation + a fixed step_length shared
    by all 6 legs, this takes a real body velocity: vx, vz (mm/s, X=forward,
    Z=left) and omega (rad/s, clockwise = +). Each leg gets its OWN step
    amplitude, computed from ITS real velocity at the mount point (vx, vz,
    plus the rigid-rotation contribution omega x radius), unlike
    compute_foot_position where a leg in pure rotation gets the same
    amplitude (step_length) as every other leg, even though a leg farther
    from the center must sweep more than one close to it. This allows
    continuous omnidirectional walking (simultaneous crab + rotation,
    variable speed) suited to an analog gamepad command. Inspired by the
    body-velocity to joint-velocity matrices of the godunko/hexapod project
    (see ROADMAP, References).

    Args:
        vx, vz      : body linear velocity (mm/s), X=forward, Z=left
        omega       : body rotation velocity (rad/s), clockwise = positive
        step_height : foot lift height (mm)
        freq        : REAL cycle frequency (Hz) used by the caller to advance
                      t; must match so that step_length = v/freq stays
                      consistent. None = GAIT_FREQUENCIES (legacy behavior).
                      Supports the speed-mix law: the caller picks the
                      cadence (clamp(v/L_pref, f_min, f_max)), amplitude
                      absorbs the rest.
        step_max    : STEP amplitude bound (mm), translation only, bounds
                      vx/vz. Beyond it the real speed saturates (the step
                      cannot keep lengthening). None = no bound.
        rot_max_deg : ANGULAR amplitude bound (degrees swept by the body
                      during one stance phase), bounds omega, INDEPENDENTLY
                      of step_max (translation and rotation must not steal
                      each other's budget, see below). None = no bound.
        radial_amplitude : excursion (mm) added in SWING ONLY, along the
                      leg's own mount axis (LEG_MOUNTS[.][2]); forces the
                      femur/tibia to work even when the walking direction is
                      perpendicular to that axis (the L2/R2 straight-line
                      case, see config.py comment on "88-93% with the coxa
                      alone"). Envelope is zero at both swing bounds (like
                      `lift`): does not affect speed continuity or stance.
                      0.0 = legacy behavior unchanged.
        anchors     : dict {leg_index: state}, MUTATED IN PLACE by the caller
                      who keeps it across ticks. None (default) = legacy
                      behavior with NO MEMORY, unchanged. See the "ANCHORED
                      STANCE" block below.
        dt          : tick duration (s), required if `anchors` is given;
                      it is the stance integration step.

    ANCHORED STANCE: a planted foot used to be repositioned from the current
    command every tick. Measuring forced slip (how far a PLANTED foot moves
    without the body's own motion explaining it) showed it was exactly 0mm
    at a constant command, but tens to hundreds of mm during a command
    change (walk start, reversal): `step_length` is proportional to the
    commanded speed, and the touch point `x0,z0` drifts with it, but both
    were recomputed every tick from the instantaneous command. Changing the
    stick thus moved the step anchor UNDER an already-planted foot, dragging
    it on the ground. The anti-jerk filter (command_filter.py) could not fix
    this: it spreads the jerk over time, but the TOTAL slip stays the same.

    Fix: when `anchors` is given, a foot in stance is no longer repositioned
    from the command; its position is INTEGRATED tick by tick,
    `pos <- arc(pos, dt)`, i.e. one tick of body motion applied to its
    previous position. Consequences:
      - a command change can no longer retroactively rewrite the trajectory
        since touchdown (which a simple anchor lock would still have done:
        re-integrating the whole stance with the NEW velocity);
      - all 6 planted feet get the SAME rigid increment each tick, so the
        rigidity invariant holds by construction, not only at steady state;
      - it is the SWING (foot in the air, where it costs nothing) that
        absorbs any command change: it starts from the REAL (remembered)
        liftoff point and aims at the touch point of the CURRENT command.

    Direction convention matches compute_foot_position (swing -L/2 to +L/2,
    stance +L/2 to -L/2: the foot moves back on the ground, which moves the
    body forward); stance speed is LINEAR (constant) instead of cosine-eased,
    for the same multi-leg slip reason measured and fixed on
    compute_foot_position.

    A purely geometric check (no hardware needed: the distance between two
    feet PLANTED AT THE SAME TIME must stay exactly constant, otherwise the
    motion is geometrically impossible and FORCES slip) showed pure
    translation (vx,vz, omega=0) was already exact (0.00mm), but omega != 0
    caused up to 29.5mm of inconsistency.

    Cause: while in stance, a foot planted on the ground does not move in
    the real world; it is the BODY that rotates and translates around it.
    The old code computed an instantaneous foot velocity (at its rest
    position) and drew a STRAIGHT LINE at that velocity for the whole
    stance, exact only if omega=0. As soon as there is rotation, the
    trajectory of a fixed ground point, seen from a rotating body, is a
    CIRCULAR ARC, not a line.

    Solved analytically (not a patch): writing r=(X,Z) for the foot position
    in the BODY frame (origin = robot center, not the rest position), a foot
    planted on the ground satisfies the differential equation
        dX/ds = -omega*Z - vx      dZ/ds = +omega*X - vz
    (the same omega x r formula already validated in PyBullet, here applied
    continuously instead of evaluated once at the rest position). This is a
    linear system with constant coefficients, solved in closed form (see
    arc() below, cos/sin, not a numerical integration). At omega=0 it
    reduces EXACTLY to the old linear formula (checked term by term).
    Validated: the distance variation between feet simultaneously on the
    ground is 0.00mm across all tested cases (forward, strafe, rotation,
    combined, tripod and metachronal).

    Returns:
        (x, y, z) world target position of the foot (mm)
    """
    if freq is None:
        freq = GAIT_FREQUENCIES.get(gait_name, 1.5)
    swing_ratio = GAIT_SWING_RATIOS.get(gait_name, 0.5)

    # Amplitude budgets, two independent bounds.
    #
    # An earlier version bounded (vx, vz, omega) by a single scale factor k
    # computed on the most-loaded leg (largest radius) then applied
    # identically to all 6 legs: a per-leg clamp would break the rigidity
    # invariant (two legs on the ground at the same time must share the same
    # effective vx/vz/omega, otherwise the distance between them changes,
    # forcing slip). But a single shared budget (step_max alone) mixes
    # translation and rotation into one combined quantity: turning while
    # walking made the omega contribution dominate the shared budget, the
    # correction factor crushed vx and omega together, and forward motion
    # (already the smaller of the two) became invisible while rotation
    # stayed clearly visible.
    #
    # Step amplitude (translation) and angular amplitude (coxa sweep from
    # rotation) are physically different quantities with no reason to share
    # one budget: the variable lever arm per leg in rotation is a NORMAL
    # effect, not an excessive step length to correct with the same rule as
    # a translation.
    #
    # Mechanism, two independent bounds:
    #   - TRANSLATION: distance traveled by the foot from vx/vz during
    #     stance, bounded by step_max (mm). Same for all 6 legs since
    #     translation does not depend on the radius.
    #   - ROTATION: angle swept by the BODY during stance, bounded by
    #     rot_max_deg (degrees, see config.py::GAIT_ROT_MAX_DEG). An angular
    #     quantity, directly comparable to the coxas' usable range, unlike a
    #     distance in mm which depends on each leg's radius.
    # Both factors are applied UNIFORMLY to all 6 legs, so the rigidity
    # invariant still holds (what matters is that all legs share the SAME
    # (vx,vz,omega) triplet, not its value). Turning no longer eats into
    # forward speed: each has its own ceiling.
    if freq:
        t_stance_budget = (1.0 - swing_ratio) / freq
        if step_max is not None:
            l_trans = sqrt(vx * vx + vz * vz) * t_stance_budget
            if l_trans > step_max and l_trans > 1e-9:
                k_trans = step_max / l_trans
                vx *= k_trans
                vz *= k_trans
        if rot_max_deg is not None:
            sweep_deg = abs(omega) * t_stance_budget * 180.0 / pi
            if sweep_deg > rot_max_deg and sweep_deg > 1e-9:
                omega *= rot_max_deg / sweep_deg

    rest = get_rest_foot_position(leg_index, body_height)
    step_height = corner_step_height(gait_name, LEG_MOUNTS[leg_index][4], step_height)

    # REFERENCE direction/speed (estimates step_length and the step's
    # dominant direction), evaluated at the rest position as before. This is
    # now only an amplitude ESTIMATE; the real trajectory during stance no
    # longer uses this value directly (see arc() below, which integrates the
    # exact equation instead of extrapolating this velocity in a straight
    # line).
    leg_vx = vx + omega * rest[2]
    leg_vz = vz - omega * rest[0]
    speed = sqrt(leg_vx * leg_vx + leg_vz * leg_vz)

    # Degenerate direction (0,0) at near-zero speed, instead of an early
    # `if speed < 1e-6: return rest` which used to return the raw rest
    # position (Y=0, ground) whenever this leg's speed hit zero, regardless
    # of its real phase, including mid-SWING (should be in the air, `lift`
    # nonzero). This was invisible with a near-instant command reversal but
    # became visible slip once the transition was slowed down: each leg's
    # speed crosses zero for longer during a reversal, and every leg
    # collapsed to the exact rest point and back. With this fix, step_length
    # (proportional to speed) also tends continuously to 0, so x0/z0 (touch
    # point) tend to rest[0]/rest[2] WITHOUT a discontinuity, and the phase
    # (swing/stance, lift) keeps applying normally instead of being
    # short-circuited.
    if speed < 1e-6:
        dir_x = 0.0
        dir_z = 0.0
    else:
        dir_x = leg_vx / speed
        dir_z = leg_vz / speed

    # Amplitude = v*(1-swing_ratio)/f: the foot only pushes during stance
    # (fraction 1-swing_ratio of the cycle), so the instantaneous body speed
    # is L*f/(1-swing_ratio); without this factor the real speed exceeded
    # the command by about 20-34% (measured in physics simulation,
    # metachronal).
    #
    # No clamp to step_max here: step_length places the GROUND TOUCH point,
    # step_length/2 ahead of the rest position, so the stance run is
    # CENTERED on rest. Clamping it below the chord actually swept by the
    # arc would decenter that run (the foot would start too close to rest
    # and end up too far behind), skewing the leg's working range. The clamp
    # is redundant anyway: vx/vz and omega are already bounded upstream by
    # their respective budgets (see above), so step_length derived from them
    # is too. In rotation, step_length can legitimately exceed step_max on a
    # large-radius leg; that is correct, bounded by the angular budget, not
    # the step one.
    step_length = speed * (1.0 - swing_ratio) / freq

    phase = get_leg_phase(gait_name, leg_index, t)
    t_stance = (1.0 - swing_ratio) / freq if freq else 0.0

    # GROUND TOUCH point, in the ABSOLUTE BODY frame (origin = robot center;
    # rest[0]/rest[2] are already expressed in this frame, see
    # get_rest_foot_position). This is the x0,z0 of the differential
    # equation.
    x0 = rest[0] + dir_x * (step_length / 2.0)
    z0 = rest[2] + dir_z * (step_length / 2.0)

    def arc(x_start, z_start, s):
        """Position (absolute body frame) after a stance time s, for a foot
        that started at (x_start, z_start) and stayed fixed on the ground
        while the body moves at (vx, vz, omega). Closed-form solution of
        dX/ds=-omega*Z-vx, dZ/ds=omega*X-vz (rotation matrix plus constant
        forcing term)."""
        if abs(omega) < 1e-9:
            return (x_start - vx * s, z_start - vz * s)
        c, sn = cos(omega * s), sin(omega * s)
        x = c * x_start - sn * z_start + (-sn * vx + (1.0 - c) * vz) / omega
        z = sn * x_start + c * z_start - ((1.0 - c) * vx + sn * vz) / omega
        return (x, z)

    # Remembered state of THIS leg at the previous tick (see "ANCHORED
    # STANCE" in the docstring). None everywhere = legacy behavior
    # unchanged.
    _st = anchors.get(leg_index) if anchors is not None else None
    _lift_pt = None

    # LEG HELD ON THE GROUND: the caller asks that THIS leg does not lift,
    # whatever its phase says: it keeps its position, exactly as in stance.
    # Used when the walk stops (see main.py, STOP block): a foot already
    # close to its rest position has no reason to take a step, and DRAGGING
    # it is not an option (it scrapes, it is audible, it strains the
    # servos). So it simply stays where it is.
    #
    # A foot ON THE GROUND only lifts off at the START of a swing: if its phase
    # is already in mid swing (stick pushed again during a stop, first step...),
    # it waits for its next swing. Lifting off halfway made the foot target jump
    # in one tick (up to 46 mm up and 125 mm sideways, measured in simulation).
    held = (hold_legs is not None and leg_index in hold_legs
            and _st is not None and _st["stance"])
    if (not held and phase < swing_ratio
            and _st is not None and _st["stance"] and dt):
        prev_ph = _st.get("phase")
        if prev_ph is not None:
            started = prev_ph >= swing_ratio
        else:
            started = phase / swing_ratio <= 2.0 * dt * freq / swing_ratio + 1e-9
        held = not started
    if held:
        x, z = arc(_st["pos"][0], _st["pos"][1], dt or 0.0)
        anchors[leg_index] = {"stance": True, "pos": (x, z),
                              "lift": _st["lift"], "phase": phase}
        return (x, 0.0, z)

    if phase < swing_ratio:
        # Swing: from the LIFT-OFF point (where the previous stance arc,
        # started from the SAME touch-down point x0,z0, would be after
        # t_stance; by periodicity this is exactly the real lift-off point)
        # to the TOUCH-DOWN point (x0,z0).
        #
        # The HORIZONTAL component is a cubic Hermite interpolation that
        # matches EXACTLY the stance velocity at both ends (velocity
        # continuity, not just position). A (1-cos(u*pi))/2 blend, as used for
        # the lift, has zero derivative at both ends: right for the lift
        # (zero vertical speed at contact), WRONG for the horizontal, where
        # the adjacent stance speed is NOT zero (-vx at omega=0; it caused
        # speed jumps up to 150 mm/s at touch-down/lift-off for a 150 mm/s
        # command). The vertical lift is independent of this (see the
        # asymmetric profile below).
        if _st is not None and _st["stance"]:
            # LIFT-OFF: the foot starts from where the stance REALLY left it,
            # not from a point rebuilt from the current command.
            #
            # The legacy `arc(x0, z0, t_stance)` (`else` branch below) aims
            # at the position after a COMPLETE stance, while the last stance
            # tick always falls slightly before: the foot was commanded to
            # JUMP BACK by one tick at lift-off, exactly when the lift
            # envelope is still 0 (_asymmetric_lift(0)=0). Foot at ground
            # level, so a backward scrape that pushes the body forward: speed
            # bought by rubbing the feet.
            # Isolated in physics (PyBullet, tripod 24 s, stance memory on in
            # both cases, only this point changed):
            #     legacy start: 212.9 mm/s, slip 6326 mm, 13% at touch-down
            #     real start  : 205.9 mm/s, slip 6357 mm, 10% at touch-down
            # i.e. -3.3% speed but -25% touch-down slip (841 -> 634 mm) for
            # the same total slip (+0.5%). The real start was chosen: the
            # lost speed was a scraping artifact, and touch-down slip is the
            # quality criterion tracked here (see the gait_slip_test
            # warning). If top speed became the priority again, going back to
            # the legacy start is a one-line change, but it is a trade-off,
            # not a free gain.
            lx, lz = _st["pos"]
        elif _st is not None and _st["lift"] is not None:
            lx, lz = _st["lift"]        # swing already running: same origin
        else:
            lx, lz = arc(x0, z0, t_stance)      # legacy (no memory)
        _lift_pt = (lx, lz)
        # Real horizontal speed of the adjacent stance at each end of the
        # swing, same differential equation as arc() (dX/ds=-omega*Z-vx):
        # at lift-off = END speed of the previous stance (s=t_stance),
        # at touch-down = START speed of the next stance (s=0).
        u_lin = phase / swing_ratio            # 0..1, real time (not eased):
                                                # the shape comes from the
                                                # imposed speeds, not a
                                                # reparametrization
        t_swing = swing_ratio / freq
        # SWING IN THREE PARTS, no sliding while the foot grazes the ground:
        #   lift-off   [0, a_f]     : the foot FOLLOWS THE GROUND, it only rises;
        #   transfer   [a_f, 1-b_f] : cubic Hermite toward the landing point;
        #   touch-down [1-b_f, 1]   : follows the ground again, only comes down.
        # One Hermite over the whole swing scraped the floor ~10 mm per step.
        # mem = with the stance memory: start from the REAL foot position.
        a_f, b_f = SWING_LIFTOFF_FRACTION, SWING_TOUCHDOWN_FRACTION
        mem = _st is not None and bool(dt)
        lift_u = 0.0
        if mem and _st["lift"] is not None and not _st["stance"]:
            lift_u = _st.get("lift_u", 0.0)
        w_tr = None
        if u_lin <= a_f and a_f > 0:
            if mem:
                x, z = arc(_st["pos"][0], _st["pos"][1], dt)
                _lift_pt, lift_u = (x, z), u_lin
            else:
                x, z = arc(lx, lz, u_lin * t_swing)
        elif u_lin >= 1.0 - b_f and b_f > 0 and (not mem or not _st["stance"]):
            if mem:
                x, z = arc(_st["pos"][0], _st["pos"][1], dt)
            else:
                x, z = arc(x0, z0, -(1.0 - u_lin) * t_swing)
        else:
            if mem:
                ax_, az_ = lx, lz
                u_a = lift_u if not _st["stance"] else 0.0
            else:
                ax_, az_ = arc(lx, lz, a_f * t_swing)
                u_a = a_f
            bx_, bz_ = arc(x0, z0, -b_f * t_swing)
            vx_lift,  vz_lift  = -omega * az_ - vx,  omega * ax_ - vz
            vx_touch, vz_touch = -omega * bz_ - vx,  omega * bx_ - vz
            span = max(1e-6, 1.0 - b_f - u_a)
            T_mid = span * t_swing
            w = min(1.0, max(0.0, (u_lin - u_a) / span))
            w_tr = w
            h00 = 2*w**3 - 3*w**2 + 1
            h10 = w**3 - 2*w**2 + w
            h01 = -2*w**3 + 3*w**2
            h11 = w**3 - w**2
            x = h00*ax_ + h10*T_mid*vx_lift + h01*bx_ + h11*T_mid*vx_touch
            z = h00*az_ + h10*T_mid*vz_lift + h01*bz_ + h11*T_mid*vz_touch
        # ASYMMETRIC vertical component (see _asymmetric_lift,
        # config.py::SWING_LIFT_RISE_FRACTION): height peaks before
        # mid-swing instead of exactly in the middle (rise_frac=0.5 gives
        # the symmetric sin(_quintic_ease(u)*pi)). Same smoothness
        # (zero speed and acceleration at both ends), the foot just clears
        # the ground earlier.
        lift_env = _asymmetric_lift(u_lin, SWING_LIFT_RISE_FRACTION)
        lift = lift_env * step_height
        if radial_amplitude and w_tr is not None:
            # Radial excursion along the leg's own axis, during the transfer
            # only (zero at both ends, so no scraping), added AFTER the Hermite blend (never
            # on x0/z0, which also feed arc() for the stance: touching them
            # would break touch-down/lift-off continuity and the rigidity
            # invariant).
            a = radians(LEG_MOUNTS[leg_index][2])
            radial = sin(_quintic_ease(w_tr) * pi) * radial_amplitude
            x += cos(a) * radial
            z += sin(a) * radial
    else:
        if _st is not None and _st["stance"]:
            # STANCE IN PROGRESS: one tick of body motion applied to the
            # previous position. The current command enters ONLY through the
            # increment: it can no longer rewrite the past of the stance.
            x, z = arc(_st["pos"][0], _st["pos"][1], dt or 0.0)
        elif _st is not None and dt and SWING_TOUCHDOWN_FRACTION > 0:
            # TOUCH-DOWN after a three-part swing: the end of the swing already
            # follows the ground, so the foot goes on from where it really is.
            x, z = arc(_st["pos"][0], _st["pos"][1], dt)
        elif _st is not None:
            # TOUCH-DOWN: start from the IDEAL position of this tick, exactly
            # what the legacy code computed at that instant.
            #
            # Using _st["pos"] (real end of the swing) instead is tempting
            # but WORSE: the last swing tick falls at u_lin<1, so the foot
            # would land with a sub-tick offset that carries over the whole
            # stance. Measured in physics: +10% slip in tetrapod.
            # Here, since arc() is the flow of a linear ODE with constant
            # coefficients (arc(arc(p,a),b) = arc(p,a+b)) and u advances by
            # dt/t_stance per tick, integrating dt by dt from this point gives
            # EXACTLY arc(x0,z0,u*t_stance) as long as the command does not
            # change: at constant command the stance memory is strictly
            # equivalent to the legacy computation, and only differs while
            # the command changes, which is the whole point.
            u = (phase - swing_ratio) / (1.0 - swing_ratio)
            x, z = arc(x0, z0, u * t_stance)
        else:
            u = (phase - swing_ratio) / (1.0 - swing_ratio)  # 0..1, linear
            x, z = arc(x0, z0, u * t_stance)                 # legacy
        lift = 0.0

    if anchors is not None:
        anchors[leg_index] = {
            "stance": phase >= swing_ratio,
            "pos": (x, z),
            # kept from one swing tick to the next; re-locked at the next
            # lift-off, so its value during stance has no effect
            "lift": _lift_pt if _lift_pt is not None
                    else (_st["lift"] if _st is not None else None),
            "phase": phase,
            "lift_u": (lift_u if phase < swing_ratio else 0.0),
        }

    return (x, lift, z)


def compute_all_foot_positions_velocity(gait_name, t, vx, vz, omega,
                                         step_height, body_height=None,
                                         freq=None, step_max=None,
                                         rot_max_deg=None, radial_amplitude=0.0,
                                         anchors=None, dt=None, hold_legs=None):
    """Compute the positions of the 6 feet at time t, body-velocity variant.

    anchors/dt: see compute_foot_position_velocity ("ANCHORED STANCE"). The
    dict is mutated in place: the caller creates it once and keeps it
    between ticks. CLEARING it (anchors.clear()) resets the memory of all
    legs: do it on any event that makes the remembered position stale
    (walk stop, gait change), otherwise the next tick would restart from an
    outdated contact point."""
    return [
        compute_foot_position_velocity(
            gait_name, i, t, vx, vz, omega, step_height, body_height,
            freq=freq, step_max=step_max, rot_max_deg=rot_max_deg,
            radial_amplitude=radial_amplitude, anchors=anchors, dt=dt,
            hold_legs=hold_legs
        )
        for i in range(6)
    ]


def get_rest_positions(body_height=None):
    """All legs in rest position."""
    return [get_rest_foot_position(i, body_height) for i in range(6)]


# ---- Quick test ----
if __name__ == "__main__":
    from config import BODY_HEIGHT_DEFAULT, LEG_MOUNTS as LM

    print("gait.py test: simulator logic")
    print("=" * 55)

    print(f"\nRest positions (body_height={BODY_HEIGHT_DEFAULT}):")
    for i, pos in enumerate(get_rest_positions(BODY_HEIGHT_DEFAULT)):
        print(f"  {LM[i][4]}: ({pos[0]:6.1f}, {pos[1]:4.1f}, {pos[2]:6.1f})")

    print(f"\nTripod t=0.1, pure forward (move_x=1):")
    feet = compute_all_foot_positions("tripod", 0.1, 60, 35, move_x=1.0, move_z=0.0)
    for i, f in enumerate(feet):
        print(f"  {LM[i][4]}: ({f[0]:6.1f}, {f[1]:5.1f}, {f[2]:6.1f})")

    print(f"\nTripod t=0.1, strafe left (move_z=-1):")
    feet = compute_all_foot_positions("tripod", 0.1, 60, 35, move_x=0.0, move_z=-1.0)
    for i, f in enumerate(feet):
        print(f"  {LM[i][4]}: ({f[0]:6.1f}, {f[1]:5.1f}, {f[2]:6.1f})")

    print(f"\nTripod t=0.1, clockwise rotation (rotation=1):")
    feet = compute_all_foot_positions("tripod", 0.1, 60, 35, move_x=0.0, move_z=0.0, rotation=1.0)
    for i, f in enumerate(feet):
        print(f"  {LM[i][4]}: ({f[0]:6.1f}, {f[1]:5.1f}, {f[2]:6.1f})")

    print(f"\nQuintic vs cosine smoothing (speed at ground contact):")
    print(f"  u=0   : quintic={_quintic_ease(0.0):.4f}  (speed=0 guaranteed)")
    print(f"  u=0.5 : quintic={_quintic_ease(0.5):.4f}  (= 0.5, symmetric)")
    print(f"  u=1   : quintic={_quintic_ease(1.0):.4f}  (speed=0 guaranteed)")

    print(f"\nBody-velocity gait: forward + rotation at the same time (crab + turn):")
    print(f"  vx=80 mm/s, vz=0, omega=1.0 rad/s, t=0.1:")
    feet = compute_all_foot_positions_velocity("tripod", 0.1, vx=80.0, vz=0.0, omega=1.0, step_height=35)
    for i, f in enumerate(feet):
        print(f"  {LM[i][4]}: ({f[0]:6.1f}, {f[1]:5.1f}, {f[2]:6.1f})")

    print(f"\nBody-velocity gait: pure rotation (checks scaling by leg radius):")
    print(f"  vx=0, vz=0, omega=1.0 rad/s, t=0.1 (corner vs middle: different amplitudes expected):")

    feet = compute_all_foot_positions_velocity("tripod", 0.1, vx=0.0, vz=0.0, omega=1.0, step_height=35)
    for i, f in enumerate(feet):
        print(f"  {LM[i][4]}: ({f[0]:6.1f}, {f[1]:5.1f}, {f[2]:6.1f})")
