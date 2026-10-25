# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
command_filter.py -- smoothing of movement commands (anti-jerk).

Implements a first-order low-pass filter (lerp) on the command vectors
(move_x, move_z, rotation) to avoid abrupt changes that would cause jerks
damaging to the servo gears.

Principle:
    filtered = filtered + alpha * (target - filtered)

where alpha (0..1) controls responsiveness:
    - alpha close to 0: very smooth, robot reacts slowly (safe default)
    - alpha close to 1: near-instant, no smoothing (dangerous)

Alpha's value depends on dt and the time constant tau:
    alpha = 1 - exp(-dt / tau)

This guarantees identical behavior regardless of the control loop
frequency (unlike a lerp with a fixed alpha).

Typical usage:
    cmd_filter = CommandFilter(tau=0.08)   # 80ms time constant
    ...
    # In the control loop, every tick:
    filtered = cmd_filter.update(move_x, move_z, rotation, dt)
    feet = compute_all_foot_positions(..., **filtered)
"""

import math
from config import COMMAND_FILTER_TAU, COMMAND_FILTER_TAU_RELEASE, COMMAND_DEADZONE


class CommandFilter:
    """
    First-order low-pass filter on movement commands.

    ASYMMETRIC time constant (tau on acceleration, tau_release on
    deceleration), see config.py::COMMAND_FILTER_TAU_RELEASE for the full
    reasoning. In short: since step amplitude is proportional to the
    commanded speed, releasing the stick too sharply made the amplitude
    collapse in ~100ms, forcing the foot to snap back to its resting
    position all at once (a violent, unsmooth return). The effect is more
    visible the larger the amplitude (see GAIT_STEP_MAX_MM, raised a lot
    later on).

    Attributes:
        tau: time constant in seconds on ACCELERATION (responsiveness)
        tau_release: same on DECELERATION (return to rest), typically
                     larger: decelerating slowly costs nothing for control,
                     unlike a sluggish acceleration
        deadzone: below this threshold the command is set to 0
    """

    def __init__(self, tau=None, deadzone=None, tau_release=None):
        self.tau      = tau      if tau      is not None else COMMAND_FILTER_TAU
        self.deadzone = deadzone if deadzone is not None else COMMAND_DEADZONE
        self.tau_release = (tau_release if tau_release is not None
                            else COMMAND_FILTER_TAU_RELEASE)

        # Current filtered state
        self._move_x   = 0.0
        self._move_z   = 0.0
        self._rotation = 0.0

    def reset(self):
        """Resets the filtered state to zero (e.g. emergency stop)."""
        self._move_x   = 0.0
        self._move_z   = 0.0
        self._rotation = 0.0

    def update(self, move_x, move_z, rotation, dt):
        """
        Applies the filter to the new raw commands.

        Args:
            move_x: raw forward/backward command (-1 to +1)
            move_z: raw lateral command (-1 to +1)
            rotation: raw rotation command (-1 to +1)
            dt: time elapsed since the last call (seconds)

        Returns:
            dict with keys move_x, move_z, rotation (filtered values)
        """
        # Dead zone: avoids micro-drift around zero
        move_x   = 0.0 if abs(move_x)   < self.deadzone else move_x
        move_z   = 0.0 if abs(move_z)   < self.deadzone else move_z
        rotation = 0.0 if abs(rotation) < self.deadzone else rotation

        # Alpha depends on dt to be independent of the loop frequency.
        # dt=0 or tau=0 means no smoothing (alpha=1).
        # Tau is chosen PER AXIS: decelerating (|target| < |current|) uses
        # tau_release, accelerating uses tau, see the class docstring.
        # Bug found: a full reversal (full forward -> full backward, stick
        # flipped in one motion, never released in between) was NOT
        # detected as a deceleration by that criterion alone (|target| =
        # |current| = 1, neither smaller nor larger): the filter applied
        # tau (fast attack, 0.08s) across the WHOLE +1->-1 sweep, producing
        # exactly the "fast servo movements" reported when reversing
        # direction abruptly. Fix: opposite signs mean we are still
        # SLOWING DOWN towards zero (wherever we go next), so tau_release
        # applies as long as the sign has not flipped; once `current` has
        # the same sign as the target, acceleration towards the new target
        # becomes fast again (normal, unchanged behavior) with no extra
        # handling needed: abs(target) > abs(current) right after crossing
        # zero already counts as an acceleration.
        def _alpha_for(target, current):
            decelerating = abs(target) < abs(current) or (current != 0.0 and target * current < 0.0)
            tau = self.tau_release if decelerating else self.tau
            if tau > 0 and dt > 0:
                return 1.0 - math.exp(-dt / tau)
            return 1.0

        # Lerp towards the target
        self._move_x   += _alpha_for(move_x,   self._move_x)   * (move_x   - self._move_x)
        self._move_z   += _alpha_for(move_z,   self._move_z)   * (move_z   - self._move_z)
        self._rotation += _alpha_for(rotation, self._rotation) * (rotation - self._rotation)

        return {
            "move_x":   self._move_x,
            "move_z":   self._move_z,
            "rotation": self._rotation,
        }

    @property
    def is_moving(self):
        """True if the filtered commands are non-zero enough.

        Uses an ABSOLUTE threshold (1e-3) instead of self.deadzone*0.5: a
        caller may legitimately build the filter with deadzone=0.0 when the
        input already went through a dead zone upstream (the case for
        ControlModes, since its progressive dead zone, see
        control_modes.py::_dz), in which case this test would otherwise
        always be true."""
        return (
            abs(self._move_x)   > 1e-3 or
            abs(self._move_z)   > 1e-3 or
            abs(self._rotation) > 1e-3
        )

    def __repr__(self):
        return (f"CommandFilter(tau={self.tau}s, "
                f"move_x={self._move_x:.3f}, "
                f"move_z={self._move_z:.3f}, "
                f"rotation={self._rotation:.3f})")
