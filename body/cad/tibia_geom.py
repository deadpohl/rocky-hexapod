# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Shape of the tibia blade, shared by tibia.py (the part) and tibia_shell.py (the clip-on shell that hugs it).
Frame: ankle axis = origin, rotation axis // Y, Z up, foot toward -Z. Nothing is built or exported here."""
import numpy as np
from build123d import BuildPart, BuildSketch, Plane, Polygon, extrude
from shapely.geometry import Polygon as SPoly, Point as SPt
import params as P

# ---------- parameters ----------
ARM_T, GAP = 5.0, 50.0
OUT = GAP/2 + ARM_T                 # 30
NOTCH_Z = -43.0                     # bottom of the fork
HORN_R = 7.0
Z_TIP = -P.TIBIA_LENGTH             # length set in params.py
FOOT_X, FOOT_R = -50.0, 10.0        # foot: x of its axis, radius seen from the side
H_CAP = P.CAP['height']
Z_FOOT = Z_TIP + H_CAP + 8.0        # the foot zone (under the cap) keeps a straight 20 x 20 section below this
HUB_R = 16.0                        # material around the ankle axis (horn, pivot boss)
# Side outline (XZ): the two edges of the blade, smooth curves through these points (top to bottom). The outer
# edge bulges a little (convex), the inner one is hollow (concave): the arc. Under the fork the inner edge stays
# outside (x <=) the straight edge of the previous tibia: the top of the bridge is where the femur touches when the
# knee folds past 106 deg.
# Drawn for the default 165 mm: below Z_STRETCH the points follow the tibia length (stretched or squeezed).
OUTER = [(-4.0, 15.6), (-20.0, 9.5), (-34.0, -3.0), (-45.0, -22.0), (-52.5, -45.0), (-56.5, -70.0), (-58.5, -100.0)]
INNER = [(13.0, -9.0), (2.0, -16.5), (-14.0, -20.0), (-24.5, -30.0), (-30.5, -48.0), (-33.0, -75.0), (-35.5, -105.0)]
Z_STRETCH = -40.0
_k = (Z_FOOT + 15.0 - Z_STRETCH) / (-165.0 + H_CAP + 8.0 + 15.0 - Z_STRETCH)
OUTER, INNER = ([(x, z if z >= Z_STRETCH else Z_STRETCH + (z - Z_STRETCH) * _k) for x, z in pts] for pts in (OUTER, INNER))
SMOOTH_R = 6.0                      # fillet of the hollow corners left between the hub and the edges
# Thickness (Y): the fork cheeks (+-OUT) narrow to the blade (+-Y_BLADE) between Z_FLARE_TOP and Z_FLARE_BOT, a
# smooth curve, then the blade thins to +-Y_TIP at the foot zone.
Y_TIP, Y_BLADE = 10.0, 11.0
# (the curve stays inside the straight slope of the previous tibia between z=-45 and -60: the femur sweeps there
# when the knee folds past 100 deg)
Z_FLARE_TOP, Z_FLARE_BOT = -41.0, -76.0
# I-beam: a groove on each face, from under the fork (Z_GROOVE_TOP: the bridge below the notch stays full) to the
# foot zone, leaving FLANGE mm of full edge and a WEB mm web. EDGE_R: rounded long edges of the blade.
FLANGE, WEB, GROOVE_R = 4.5, 7.0, 5.0     # GROOVE_R: about half the groove width at the foot: a round end
Z_GROOVE_TOP = NOTCH_Z - 12.0
EDGE_R = 2.0
# Sensor channel: a flat-bottomed channel in the inner edge (the hollow one, toward the body) for the tail of the
# foot pressure sensor (FSR402: 60 mm long, the tail, its pins and the two wires come out above the cap). It starts
# with a ramp under the top of the cap and opens into the floor of the fork: the wires stay below the edge where the
# femur touches when the knee folds right up.
CHAN_W, CHAN_D, CHAN_RAMP = 8.0, 3.0, 8.0
CHAN_FLOOR = 2.5                    # material left under the channel (the inner flange is thicker by that much)

def yh(z):
    """half thickness (Y) at height z"""
    if z >= Z_FLARE_TOP: return OUT
    if z >= Z_FLARE_BOT:
        t = (Z_FLARE_TOP - z) / (Z_FLARE_TOP - Z_FLARE_BOT)
        return Y_BLADE + (OUT - Y_BLADE) * (1 - t*t*(3 - 2*t))   # smoothstep: no kink at either end
    if z >= Z_FOOT: return Y_TIP + (Y_BLADE - Y_TIP) * (z - Z_FOOT) / (Z_FLARE_BOT - Z_FOOT)
    return Y_TIP

def spline(pts, n=12):
    """Catmull-Rom curve through the points (ends: tangent toward the neighbour)"""
    p = [np.array(q, float) for q in pts]
    p = [2*p[0] - p[1]] + p + [2*p[-1] - p[-2]]
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i-1], p[i], p[i+1], p[i+2]
        for t in np.linspace(0, 1, n, endpoint=False):
            out.append(0.5*((2*p1) + (-p0 + p2)*t + (2*p0 - 5*p1 + 4*p2 - p3)*t*t + (-p0 + 3*p1 - 3*p2 + p3)*t**3))
    out.append(p[-2])
    return [tuple(q) for q in out]

def prism_xz(pts, half):
    with BuildPart() as b:
        with BuildSketch(Plane.XZ): Polygon(*pts, align=None)
        extrude(amount=half, both=True)
    return b.part
def prism_yz(pts, half=100):
    with BuildPart() as b:
        with BuildSketch(Plane.YZ): Polygon(*pts, align=None)
        extrude(amount=half, both=True)
    return b.part

# ---------- side outline (shapely, XZ) ----------
_zc = Z_TIP + FOOT_R                                   # foot axis height
# (two points on the foot line above Z_FOOT: the curve is already straight when it enters the foot zone, no bulge
# under the cap)
_outer = spline(OUTER + [(FOOT_X - FOOT_R, z) for z in (Z_FOOT + 15, Z_FOOT, _zc)])
_inner = spline(INNER + [(FOOT_X + FOOT_R, z) for z in (Z_FOOT + 15, Z_FOOT, _zc)])
_foot = [(FOOT_X - FOOT_R*np.cos(a), _zc - FOOT_R*np.sin(a)) for a in np.linspace(0, np.pi, 33)[1:-1]]
_blade = SPoly(_outer + _foot + _inner[::-1])
if not _blade.is_valid: _blade = _blade.buffer(0)
_sil = _blade.union(SPt(0, 0).buffer(HUB_R, 128))
_sil = _sil.buffer(SMOOTH_R, 64).buffer(-SMOOTH_R, 64)   # closing: rounds the hollow corners only
SIL, OUTER_EDGE, INNER_EDGE = _sil, _outer, _inner      # public names (tibia_shell.py)
