# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
trajectory.py -- record/playback of a walk trajectory captured under
gamepad control ("Big Red Button": open loop replay as-is, no
localization/drift correction, drift is handled by hand if it gets too
large).

Records directly the 18 raw angles ALREADY COMPUTED by the walk loop, at
every tick sent to the driver, NOT the raw stick commands. Replaying thus
gives back EXACTLY the recorded motion, without depending on the walk law
(cadence, gait, hula...) staying unchanged in the meantime. Same idea as an
emote (see emote_core.py), but much denser/longer and without
easing/keyframes: just a linear interpolation between neighboring samples,
sampled at a fixed frequency (no hold time).

JSON format:
    {"name": "...", "loop": false,
     "samples": [{"t_ms": 0, "angles": [18 float]}, ...]}

Depends only on the standard lib, importable on Pi and PC alike.
"""
import json
import time


class TrajectoryRecorder:
    """Downsamples the walk loop's ticks (often 50Hz) to a coarser frequency
    (default 20Hz, enough for a walking motion, no need for servo fidelity):
    keeps the file small."""

    def __init__(self, hz=20):
        self.hz = hz
        self._min_gap_ms = 1000.0 / hz
        self.samples = []
        self._t0 = None
        self._last_t_ms = -1e9

    @property
    def active(self):
        return self._t0 is not None

    def start(self):
        self.samples = []
        self._t0 = time.perf_counter()
        self._last_t_ms = -1e9

    def maybe_record(self, angles18):
        """Call on EVERY tick actually committed to the driver (not skipped
        ticks/while stopped). No-op if not currently recording, or if the
        last sample is too recent (throttled to self.hz)."""
        if self._t0 is None:
            return
        t_ms = (time.perf_counter() - self._t0) * 1000.0
        if t_ms - self._last_t_ms < self._min_gap_ms:
            return
        self._last_t_ms = t_ms
        self.samples.append({"t_ms": round(t_ms), "angles": [round(a, 2) for a in angles18]})

    def stop(self):
        self._t0 = None

    def save(self, path, name=""):
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"name": name, "loop": False, "samples": self.samples}, f)
        return len(self.samples)


def load_trajectory(path):
    with open(path, "r", encoding="utf-8") as f:
        traj = json.load(f)
    samples = traj.get("samples", [])
    if not samples:
        raise ValueError(f"'{path}' has no samples")
    for i, s in enumerate(samples):
        if len(s.get("angles", [])) != 18:
            raise ValueError(f"'{path}' sample {i}: needs 18 angles")
    return traj


def total_duration_ms(traj):
    s = traj.get("samples", [])
    return s[-1]["t_ms"] if s else 0.0


def reverse_trajectory(traj):
    """Returns a NEW trajectory that replays the same samples in reverse
    chronological order (the last becomes the first, etc.), to return to the
    starting point after a recorded leg.

    Works because the recording captures the raw angles ACTUALLY sent at
    each instant (not a high-level speed/direction command): reversing the
    sequence's time order retraces each leg exactly backwards. A stance
    phase (foot fixed on the ground, body moving forward over it) becomes,
    once replayed backwards, a stance that moves the body back; a
    swing-forward phase (foot in the air, moving from back to front)
    becomes a swing-backward. Same idea as rewinding a video: purely
    kinematic, it does not model real slip/friction (already the assumed
    limit of open-loop replay, see main.py's trajectory player): an
    approximation, not a guarantee of returning exactly to the start, but
    geometrically consistent.

    Any recorded hula dx/dz (translation/pitch) is reversed along with the
    rest (harmless either way, it is just a cosmetic sway), no special
    handling needed."""
    s = traj.get("samples", [])
    if not s:
        return dict(traj)
    total = s[-1]["t_ms"]
    rev_samples = [
        {"t_ms": round(total - smp["t_ms"], 2), "angles": list(smp["angles"])}
        for smp in reversed(s)
    ]
    out = dict(traj)
    out["samples"] = rev_samples
    out["name"] = str(traj.get("name", "")) + "_retour"
    return out


def sample(traj, t_ms):
    """Raw angles linearly interpolated between the 2 samples around t_ms.
    Before the first / after the last: holds the nearest end (no
    extrapolation). loop=true: t_ms taken modulo the total duration.
    Bisection search (a trajectory can have thousands of samples, unlike
    emotes which only have a few)."""
    s = traj.get("samples", [])
    if not s:
        return None
    if len(s) == 1:
        return list(s[0]["angles"])
    total = s[-1]["t_ms"]
    if traj.get("loop") and total > 0:
        t_ms = t_ms % total
    if t_ms <= s[0]["t_ms"]:
        return list(s[0]["angles"])
    if t_ms >= total:
        return list(s[-1]["angles"])
    lo, hi = 0, len(s) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if s[mid]["t_ms"] <= t_ms:
            lo = mid
        else:
            hi = mid
    a, b = s[lo], s[hi]
    span = b["t_ms"] - a["t_ms"]
    u = (t_ms - a["t_ms"]) / span if span > 0 else 0.0
    aa, ba = a["angles"], b["angles"]
    return [aa[k] + (ba[k] - aa[k]) * u for k in range(18)]
