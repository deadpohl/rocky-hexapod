# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
emote_core.py -- Shared core of the emote generator (poses + animations).

An EMOTE is a joint-space animation (wire angles, S frame order:
L1,L2,L3,R1,R2,R3 x coxa,femur,tibia: the exact 18 values sent to the servos).

JSON format:
    {
      "name": "wave",
      "description": "...",
      "body_height": 80,          # reference body height (visualization)
      "loop": false,
      "keyframes": [
        {"angles": [18 float],    # target pose (wire degrees)
         "duration_ms": 400,      # time to REACH this pose from the previous one
         "hold_ms": 0,            # pause once the pose is reached
         "easing": "ease_in_out"} # linear | ease_in | ease_out | ease_in_out
        ...
      ]
    }

Playback model (identical in JS and Python, so what you see is what plays):
  - t=0: pose keyframe[0], held for hold_ms[0].
  - then for i=1..N-1: transition kf[i-1]->kf[i] over duration_ms[i]
    (easing[i]), then hold hold_ms[i].
  - if loop: transition kf[N-1]->kf[0] over duration_ms[0] (easing[0]), then
    loop. So duration_ms[0] is ONLY used for the loop back (ignored otherwise).

This module depends ONLY on the standard library: importable on the Pi, on
the PC, and by the simulator server.
"""

EASING_NAMES = ("linear", "ease_in", "ease_out", "ease_in_out")


def _ease(name, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    if name == "linear":
        return x
    if name == "ease_in":
        return x * x
    if name == "ease_out":
        return 1.0 - (1.0 - x) * (1.0 - x)
    # ease_in_out: quintic smootherstep (zero speed and acceleration at both
    # ends, like the gait swing smoothing, see gait._quintic_ease)
    return x * x * x * (x * (x * 6 - 15) + 10)


def _lerp(a, b, s):
    return [a[k] + (b[k] - a[k]) * s for k in range(len(a))]


def _kf(k):
    """Normalizes a keyframe (tolerant defaults)."""
    return (
        list(k["angles"]),
        max(0.0, float(k.get("duration_ms", 300))),
        max(0.0, float(k.get("hold_ms", 0))),
        k.get("easing", "ease_in_out"),
    )


def total_duration_ms(emote):
    """Total duration of one emote cycle (ms). 0 if there is no keyframe."""
    kfs = emote.get("keyframes", [])
    if not kfs:
        return 0.0
    loop = bool(emote.get("loop", False))
    _, dur0, hold0, _ = _kf(kfs[0])
    total = hold0
    for k in kfs[1:]:
        _, dur, hold, _ = _kf(k)
        total += dur + hold
    if loop and len(kfs) >= 1:
        total += dur0
    return total


def sample(emote, t_ms):
    """Returns the emote's 18 wire angles at time t_ms.

    Non-loop: t is clamped to [0, total]. Loop: t is taken modulo total.
    Returns None if the emote has no keyframe.
    """
    kfs = emote.get("keyframes", [])
    if not kfs:
        return None
    if len(kfs) == 1:
        return list(kfs[0]["angles"])

    loop = bool(emote.get("loop", False))
    total = total_duration_ms(emote)
    if total <= 0.0:
        return list(kfs[-1]["angles"])
    t = (t_ms % total) if loop else max(0.0, min(t_ms, total))

    a0, dur0, hold0, ease0 = _kf(kfs[0])
    cursor = 0.0

    # initial hold on kf[0]
    if t < cursor + hold0:
        return list(a0)
    cursor += hold0

    prev = a0
    for k in kfs[1:]:
        ai, dur, hold, ease = _kf(k)
        if dur <= 0.0:
            if t < cursor:  # never, dur=0 -> instant transition
                return list(prev)
        else:
            if t < cursor + dur:
                s = _ease(ease, (t - cursor) / dur)
                return _lerp(prev, ai, s)
            cursor += dur
        if t < cursor + hold:
            return list(ai)
        cursor += hold
        prev = ai

    if loop and dur0 > 0.0:
        if t < cursor + dur0:
            s = _ease(ease0, (t - cursor) / dur0)
            return _lerp(prev, a0, s)

    return list(prev)


def _kf_bh(k, default_bh):
    return (
        float(k.get("body_height", default_bh)),
        max(0.0, float(k.get("duration_ms", 300))),
        max(0.0, float(k.get("hold_ms", 0))),
        k.get("easing", "ease_in_out"),
    )


def sample_body_height(emote, t_ms):
    """Like sample(), but interpolates the body height PER KEYFRAME instead of
    the angles. Used ONLY for FK reconstruction / visualization
    (emote_player.py never calls it: the servos only know wire angles, the
    body height is only a geometric IK parameter at capture time, already
    "baked" into the final angle).

    Each keyframe may have its OWN 'body_height' (captured with it, e.g. a
    crouched pose then a standing one); otherwise it falls back to the
    emote's global body_height (compatible with older emotes that only have
    one emote-level body_height, e.g. emotes/wave.json). Without this,
    /emote/frames used ONE height to rebuild the FK of the whole sequence,
    geometrically wrong as soon as a keyframe was captured at another height
    (animations captured at varying heights played wrong). Deliberately
    duplicated from sample() (no shared refactor): sample() also drives the
    real player (emote_player.py) and must not risk any regression here."""
    kfs = emote.get("keyframes", [])
    if not kfs:
        return None
    default_bh = float(emote.get("body_height", 80.0))
    if len(kfs) == 1:
        return float(kfs[0].get("body_height", default_bh))

    loop = bool(emote.get("loop", False))
    total = total_duration_ms(emote)
    if total <= 0.0:
        return float(kfs[-1].get("body_height", default_bh))
    t = (t_ms % total) if loop else max(0.0, min(t_ms, total))

    bh0, dur0, hold0, ease0 = _kf_bh(kfs[0], default_bh)
    cursor = 0.0
    if t < cursor + hold0:
        return bh0
    cursor += hold0

    prev_bh = bh0
    for k in kfs[1:]:
        bhi, dur, hold, ease = _kf_bh(k, default_bh)
        if dur > 0.0:
            if t < cursor + dur:
                s = _ease(ease, (t - cursor) / dur)
                return prev_bh + (bhi - prev_bh) * s
            cursor += dur
        if t < cursor + hold:
            return bhi
        cursor += hold
        prev_bh = bhi

    if loop and dur0 > 0.0:
        if t < cursor + dur0:
            s = _ease(ease0, (t - cursor) / dur0)
            return prev_bh + (bh0 - prev_bh) * s

    return prev_bh


# -- "Anti-scrape" interpolation (Cartesian space + lift) ---------------------
# By default a transition interpolates the 18 ANGLES in a straight line: a foot
# that moves on the ground SCRAPES all along. The "lift" option recomputes the
# transition in CARTESIAN SPACE (the foot moves in a straight line in the
# world) and ADDS a lift arc to feet whose horizontal travel exceeds a
# threshold, like a gait swing phase, so the feet do not drag between poses.
LIFT_HORIZ_THRESHOLD_MM = 3.0    # horizontal foot travel that triggers the lift
LIFT_HEIGHT_DEFAULT_MM = 40.0    # arc height (sine over the transition)


def _locate(emote, t_ms):
    """Time position -> ('hold', idx) | ('trans', prev_idx, next_idx, s_eased).
    EXACT mirror of the segmentation of sample()/sample_body_height(): it
    centralizes the time slicing so the three samplers (angles, height, lift)
    stay perfectly in sync."""
    kfs = emote.get("keyframes", [])
    n = len(kfs)
    if n == 0:
        return None
    if n == 1:
        return ("hold", 0)
    loop = bool(emote.get("loop", False))
    total = total_duration_ms(emote)
    if total <= 0.0:
        return ("hold", n - 1)
    t = (t_ms % total) if loop else max(0.0, min(t_ms, total))

    _, dur0, hold0, ease0 = _kf(kfs[0])
    cursor = 0.0
    if t < cursor + hold0:
        return ("hold", 0)
    cursor += hold0

    prev = 0
    for idx in range(1, n):
        _, dur, hold, ease = _kf(kfs[idx])
        if dur > 0.0:
            if t < cursor + dur:
                return ("trans", prev, idx, _ease(ease, (t - cursor) / dur))
            cursor += dur
        if t < cursor + hold:
            return ("hold", idx)
        cursor += hold
        prev = idx

    if loop and dur0 > 0.0:
        if t < cursor + dur0:
            return ("trans", prev, 0, _ease(ease0, (t - cursor) / dur0))
    return ("hold", prev)


def _foot_space_interp(emote, a_idx, b_idx, s, lift_height):
    """Wire angles interpolated in CARTESIAN SPACE between two keyframes, with
    a lift arc on feet that move horizontally. Lazy import of ik/fk/config
    (present wherever emotes play: PC, Pi) keeps sample() pure stdlib for the
    common case without lift."""
    from math import hypot, sin, pi
    import ik as _ik
    import fk as _fk
    kfs = emote["keyframes"]
    default_bh = float(emote.get("body_height", 80.0))
    A, B = kfs[a_idx], kfs[b_idx]
    aa, ab = A["angles"], B["angles"]
    bhA = float(A.get("body_height", default_bh))
    bhB = float(B.get("body_height", default_bh))
    bh = bhA + (bhB - bhA) * s
    out = []
    for i in range(6):
        fa = _fk.fk_leg(i, aa[i*3], aa[i*3+1], aa[i*3+2], bhA)["foot"]
        fb = _fk.fk_leg(i, ab[i*3], ab[i*3+1], ab[i*3+2], bhB)["foot"]
        fx = fa[0] + (fb[0] - fa[0]) * s
        fy = fa[1] + (fb[1] - fa[1]) * s
        fz = fa[2] + (fb[2] - fa[2]) * s
        if hypot(fb[0] - fa[0], fb[2] - fa[2]) > LIFT_HORIZ_THRESHOLD_MM:
            fy += sin(s * pi) * lift_height     # swing arc (0 at both ends)
        r = _ik.solve_leg(i, (fx, fy, fz), bh)
        out += [r["coxa_deg"], r["femur_deg"], r["tibia_deg"]]
    return out


def sample_auto(emote, t_ms):
    """Single angle sampler for all consumers (server preview, robot player,
    PyBullet).

    Granularity is PER TRANSITION (not global to the emote): the DESTINATION
    keyframe of the current transition decides whether THAT transition uses
    Cartesian interpolation + lift (kf['lift']) or plain joint interpolation
    (sample()). Getting into position needs lifting, but once in position the
    rest of the animation does not (lifting there looks odd). Example:
    kf0->kf1 (getting into position) lift=true, kf1->kf2 (fine adjustment once
    in place) lift=false: each transition chooses independently.

    Backward compatibility: if a keyframe has no 'lift' field, it falls back
    to emote['lift'] (the old global flag), so existing emotes behave the
    same."""
    loc = _locate(emote, t_ms)
    if loc is None:
        return None
    kfs = emote.get("keyframes", [])
    if loc[0] == "hold":
        return list(kfs[loc[1]]["angles"])
    _, a_idx, b_idx, s = loc
    if s <= 1e-4:
        return list(kfs[a_idx]["angles"])
    if s >= 1.0 - 1e-4:
        return list(kfs[b_idx]["angles"])

    dest_kf = kfs[b_idx]
    use_lift = dest_kf.get("lift", emote.get("lift", False))
    if not use_lift:
        return _lerp(kfs[a_idx]["angles"], dest_kf["angles"], s)
    lift_height = dest_kf.get("lift_height", emote.get("lift_height", LIFT_HEIGHT_DEFAULT_MM))
    return _foot_space_interp(emote, a_idx, b_idx, s, float(lift_height))


def clamp_to_limits(angles18):
    """Clamps each wire angle to the physical joint limits (robot safety).
    Needs config; returns a clamped COPY + the list of clamped indices."""
    import config
    JOINTS = ("coxa", "femur", "tibia")
    out = list(angles18)
    clamped = []
    for i, m in enumerate(config.LEG_MOUNTS):
        label = m[4]
        for j, jn in enumerate(JOINTS):
            idx = i * 3 + j
            lo, hi = config.joint_limits(label, jn)
            v = out[idx]
            nv = max(lo, min(hi, v))
            if nv != v:
                clamped.append(idx)
            out[idx] = nv
    return out, clamped
