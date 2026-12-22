# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Kinematic audit of the walk, on the REAL code path (main.Hexapod.control_step),
without physics: scripted gamepad scenarios (simulated clock), and at every tick

  - rigid / slip: two feet on the ground at both ticks must keep their distance
    (rigid motion), otherwise a foot is dragged on the ground;
  - gjump: a foot on the ground moving far more than the body;
  - fjump: largest move of any foot from one tick to the next;
  - slam: a foot going from more than 5 mm to 0 in one tick;
  - nground / margin: fewer than 3 feet down, center outside the support polygon;
  - ik: leg out of reach or clamped angle.

Usage: python sim/physics/walk_audit.py [scenario...]   (no argument: all of them)"""
import sys, os, math, itertools
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(_HERE)), "robot"))
import config
import main

DT = 1.0 / config.CONTROL_LOOP_HZ
EPS = config.FOOT_GROUNDED_EPS_MM


class CaptureDriver:
    reconnects = 0

    def __init__(self):
        self.wires = {}

    def set_leg_angles(self, leg, c, f, t, smooth=True):
        self.wires[leg] = (c, f, t)

    def __getattr__(self, name):
        return lambda *a, **k: None


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _hull(pts):
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


def _margin(hull, c):
    """Signed distance from point c to the edge of the convex polygon (>0 inside)."""
    if len(hull) < 3:
        return -1.0
    m = float("inf")
    for a, b in zip(hull, hull[1:] + hull[:1]):
        ex, ez = b[0] - a[0], b[1] - a[1]
        L = math.hypot(ex, ez) or 1e-9
        m = min(m, ((c[0] - a[0]) * ez - (c[1] - a[1]) * ex) / -L)
    return m


CONTACT_MM = 2.0   # foot less than 2 mm from the ground = in contact (play, bending, servo lag)


def _rigid_fit(P, Q):
    """2D rigid transform (rotation + translation) sending P onto Q (Kabsch)."""
    n = len(P)
    pcx = sum(p[0] for p in P) / n; pcz = sum(p[1] for p in P) / n
    qcx = sum(q[0] for q in Q) / n; qcz = sum(q[1] for q in Q) / n
    s_cos = s_sin = 0.0
    for p, q in zip(P, Q):
        ax, az = p[0] - pcx, p[1] - pcz
        bx, bz = q[0] - qcx, q[1] - qcz
        s_cos += ax * bx + az * bz
        s_sin += ax * bz - az * bx
    th = math.atan2(s_sin, s_cos) if n >= 2 else 0.0
    c, s = math.cos(th), math.sin(th)
    def T(p):
        ax, az = p[0] - pcx, p[1] - pcz
        return (qcx + c * ax - s * az, qcz + s * ax + c * az)
    return T


def run(script, gait="tripod", label="", verbose=True, setup=None):
    """script: list of (duration in s, dict) -- dict: ly, lx, rx (raw sticks, up = -1 for
    ly like a real gamepad), turbo, crossing, gait, high."""
    clk = Clock()
    drv = CaptureDriver()
    robot = main.Hexapod(driver=drv)
    robot.modes._clock = clk
    robot.modes._last_activity_t = clk()
    robot.modes._sticks_t = clk()
    robot.standing = True
    robot.set_gait(gait)
    if setup:
        setup(robot)
    labels = [m[4] for m in config.LEG_MOUNTS]
    worst = {"rigid": (0, 0, ""), "gjump": (0, 0, ""), "fjump": (0, 0, ""),
             "slam": (0, 0, ""), "nground": (6, 0, ""), "margin": (1e9, 0, ""),
             "ik": (0, 0, ""), "slip": (0, 0, "")}
    slip_total = 0.0
    prev = None
    prev_anch = None
    t = 0.0
    for dur, cmd in script:
        n = int(round(dur / DT))
        for _ in range(n):
            clk.t += DT
            t += DT
            if "gait" in cmd and robot.gait != cmd["gait"]:
                robot.set_gait(cmd["gait"])
            robot.set_turbo_hold(cmd.get("turbo", False))
            robot.set_crossing_hold(cmd.get("crossing", False))
            if "high" in cmd:
                robot.set_high_step_test(cmd["high"])
            robot.modes.set_sticks(lx=cmd.get("lx", 0.0), ly=cmd.get("ly", 0.0),
                                   rx=cmd.get("rx", 0.0), ry=cmd.get("ry", 0.0))
            robot.control_step(DT)
            feet = robot._last_target_feet
            if feet is None:
                continue
            tag = f"t={t:5.2f} {robot.gait} walk={robot.walking}"
            g = [i for i, f in enumerate(feet) if f[1] <= EPS]
            if robot.walking or prev is not None:
                if len(g) < worst["nground"][0]:
                    worst["nground"] = (len(g), t, tag + f" ground={[labels[i] for i in g]}")
                hull = _hull([(feet[i][0], feet[i][2]) for i in g])
                pose = robot._last_pose_out or {}
                c = (pose.get("dx", 0.0), pose.get("dz", 0.0))
                m = _margin(hull, c)
                if m < worst["margin"][0]:
                    worst["margin"] = (m, t, tag)
            bad = [l for l, a in robot.last_angles.items() if not a["valid"] or a["clamped"]]
            if bad and worst["ik"][0] == 0:
                worst["ik"] = (len(bad), t, tag + f" {bad}")
            if prev is not None:
                pg = [i for i in g if prev[i][1] <= EPS]
                for i, j in itertools.combinations(pg, 2):
                    d = abs(math.dist(feet[i], feet[j]) - math.dist(prev[i], prev[j]))
                    if d > worst["rigid"][0]:
                        worst["rigid"] = (d, t, tag + f" {labels[i]}-{labels[j]}")
                if pg:
                    # motion of the body = mean of the feet on the ground
                    mx = sum(feet[i][0] - prev[i][0] for i in pg) / len(pg)
                    mz = sum(feet[i][2] - prev[i][2] for i in pg) / len(pg)
                    for i in pg:
                        mv = math.hypot(feet[i][0] - prev[i][0], feet[i][2] - prev[i][2])
                        if mv > worst["gjump"][0]:
                            worst["gjump"] = (mv, t, tag + f" {labels[i]} (body {math.hypot(mx, mz):.1f})")
                for i in range(6):
                    d = math.dist(feet[i], prev[i])
                    if d > worst["fjump"][0]:
                        worst["fjump"] = (d, t, tag + f" {labels[i]} y {prev[i][1]:.0f}->{feet[i][1]:.0f}")
                    if prev[i][1] > 5.0 and feet[i][1] <= EPS:
                        if prev[i][1] > worst["slam"][0]:
                            worst["slam"] = (prev[i][1], t, tag + f" {labels[i]}")
                # real slip: feet in contact (< CONTACT_MM) at both ticks, compared with
                # the rigid motion of the body estimated on the anchored feet
                anch = {i for i, a in robot._gait_anchors.items() if a["stance"]}
                ref = [i for i in anch & (prev_anch or set()) if feet[i][1] <= EPS and prev[i][1] <= EPS]
                if len(ref) < 2:
                    ref = pg
                if len(ref) >= 2:
                    T = _rigid_fit([(prev[i][0], prev[i][2]) for i in ref],
                                   [(feet[i][0], feet[i][2]) for i in ref])
                    for i in range(6):
                        if feet[i][1] <= CONTACT_MM and prev[i][1] <= CONTACT_MM:
                            ex, ez = T((prev[i][0], prev[i][2]))
                            sl = math.hypot(feet[i][0] - ex, feet[i][2] - ez)
                            slip_total += sl
                            if sl > worst["slip"][0]:
                                worst["slip"] = (sl, t, tag + f" {labels[i]} y {prev[i][1]:.2f}->{feet[i][1]:.2f}")
            prev_anch = {i for i, a in robot._gait_anchors.items() if a["stance"]}
            prev = [tuple(f) for f in feet]
    rest = [main.get_rest_foot_position(i, robot.body_height, config.REST_REACH) for i in range(6)]
    off = max(math.hypot(f[0] - r[0], f[2] - r[2]) for f, r in zip(prev, rest)) if prev else 0
    airborne = [labels[i] for i, f in enumerate(prev or []) if f[1] > EPS]
    res = dict(worst, end_off=off, end_air=airborne, end_walk=robot.walking,
               slip_total=slip_total)
    if verbose:
        print(f"--- {label} ({gait})")
        print(f"  sliptot  {slip_total:7.1f}  mm (total, feet in contact)")
        for k, (v, tt, tg) in worst.items():
            print(f"  {k:8s} {v:7.1f}  @ {tg}")
        print(f"  end: farthest foot from rest {off:.1f} mm, in the air {airborne}, walking {robot.walking}")
    return res


F = {"ly": -1.0}          # left stick up = forward
B = {"ly": 1.0}
R = {"rx": 1.0}
L_ = {"rx": -1.0}
IDLE = {}

SCENARIOS = {
    "start_stop":   [(0.5, IDLE), (4, F), (4, IDLE)],
    "reverse":      [(3, F), (3, B), (4, IDLE)],
    "rot_reverse":  [(3, R), (3, L_), (4, IDLE)],
    "strafe_rot":   [(3, {"lx": 1.0, "rx": 0.6}), (3, {"lx": -1.0, "ly": -0.5, "rx": -0.6}), (4, IDLE)],
    "repress":      [(3, F), (0.3, IDLE), (2, F), (0.6, IDLE), (2, F), (4, IDLE)],
    "deadzone":     [(3, F)] + [(0.1, {"ly": -0.12}), (0.1, {"ly": -0.05})] * 15 + [(4, IDLE)],
    "turbo":        [(2, F), (3, dict(F, turbo=True)), (2, F), (2, dict(F, turbo=True)), (4, dict(turbo=True))],
    "turbo_rot":    [(2, dict(F, rx=0.7, turbo=True)), (2, dict(rx=1.0, turbo=True)), (4, IDLE)],
    "turbo_cross":  [(2, dict(F, turbo=True)), (2, dict(F, turbo=True, crossing=True)), (2, dict(F, turbo=True)), (4, IDLE)],
    "crossing":     [(2, F), (3, dict(F, crossing=True)), (2, F), (4, IDLE)],
    "high_toggle":  [(2, F), (2, dict(F, high=False)), (2, dict(F, high=True)), (4, IDLE)],
}


def gait_switch_scenarios():
    gaits = list(config.GAIT_SWING_RATIOS)
    out = {}
    for a, b in itertools.permutations(gaits, 2):
        out[f"switch {a}->{b}"] = (a, [(3, F), (3, dict(F, gait=b)), (4, IDLE)])
        out[f"switch_stop {a}->{b}"] = (a, [(3, F), (0.3, IDLE), (3, dict(gait=b))])
    out["switch_turbo tripod->tetrapod"] = ("tripod", [(3, dict(F, turbo=True)), (3, dict(F, turbo=True, gait="tetrapod")), (4, IDLE)])
    out["switch_turbo tetrapod->tripod"] = ("tetrapod", [(3, dict(F, turbo=True)), (3, dict(F, turbo=True, gait="tripod")), (4, IDLE)])
    return out


if __name__ == "__main__":
    want = sys.argv[1:]
    for name, sc in SCENARIOS.items():
        if want and not any(w in name for w in want):
            continue
        for gait in config.GAIT_SWING_RATIOS:
            if name.startswith("turbo") and gait != "tripod":
                continue
            run(sc, gait, name)
    for name, (gait, sc) in gait_switch_scenarios().items():
        if want and not any(w in name for w in want):
            continue
        run(sc, gait, name)
