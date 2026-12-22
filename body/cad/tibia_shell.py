# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Clip-on tibia shell (cosmetic: a touch of colour, a less mechanical look). A hollow pod over the outer (convex)
edge of the blade and its two faces, from the cap all the way up the arc toward the knee, where it tapers into a
rounded tip that leaves the hub (servo horn, pivot screw) free.
The shell is an offset surface of the blade: its distance to the blade (the gap) is CLR at its edges, so the edges lie
close on the blade, and grows smoothly to STAND inside: it stands off the blade, hollow underneath, like a pebble.
It is open all along the inner edge (a U, seen from above): pushed on from the outer edge, along x.
Clip: short hooks at the free ends of the two walls snap round the inner edge, low on the blade, beside the sensor
channel (which stays clear). Easiest way on: slide it up from the foot, before the TPU cap. The blade thickens toward the
knee (stop at the top) and two studs inside the walls drop into the lower end of the blade's grooves: it cannot slide down
again (the first print did, 3.7 mm, onto the cap). To take it off, spread the walls.
Teardrop windows like the femur's. Symmetric: the same part fits the left and the (mirrored) right tibias.
Printed standing on the free ends of its walls (the opening on the bed), with supports from the bed only: they stay
inside, against hidden faces (the vault over the outer edge and the edges of the upper part).
Built as a level set (marching cubes) then manifold booleans: no OCC (its booleans on lofted surfaces ran out of
memory, 14 GB).
Output: stl/tibia_shell.stl (tibia frame, like tibia.py) and build/tibia_shell_print.json (normal of the bed face)"""
import json, time
import numpy as np, trimesh, shapely, shapely.affinity
from shapely.geometry import Polygon as SPoly, Point as SPt, LineString as SLine
from skimage.measure import marching_cubes
import params as P
from tibia_geom import (SIL, OUTER_EDGE, INNER_EDGE, yh, EDGE_R, Z_TIP, H_CAP, Z_FOOT, GROOVE_R, Z_GROOVE_TOP, FLANGE, CHAN_D,
                        CHAN_FLOOR)

_t0 = time.time()
def log(*a): print(f'[{time.time() - _t0:5.1f}s]', *a, flush=True)

# ---------- parameters ----------
CLR, T = 0.2, 1.8              # clearance to the tibia, wall
STAND, STAND_W = 6.0, 22.0      # gap between the shell and the blade inside the shell; reached STAND_W mm from its edges
ROUND = 7.0                     # the shell follows the blade with ROUND mm round corners (the blade's are 2): softer
TIP_Z = None                    # top of the shell on the outer edge: stops where the fork starts (-45); None: a hood over
                                # the fork, up toward the knee
TOP_DIP = 14.0                  # hood: its top edge is an arch seen from the front, R_HUB from the axis over the outer edge
                                # and TOP_DIP lower on the sides (|y| = the fork's width)
HOOK_D = 3.0                    # hooks reach |y| = yh - HOOK_D on the inner edge: past its 2 mm rounding, 3 mm clear
                                # of the sensor channel (+-CHAN_W/2)
HOOK_T = 1.6                    # hook thickness where it is thinnest (the inner edge is hollow: thicker in between)
HOOK_C = 1.2                    # lead-in chamfer at the tip of the hooks (they ride over the outer edge when pushed on)
STUD_D, STUD_W, STUD_H, STUD_RAMP = 0.8, 3.0, 3.0, 2.0   # studs: depth in the groove, width, height, ramp on top (leads in
                                # over the foot)
STUD_CLR = 0.25                 # between the stud and the lower end of the groove
Z_IN = -64.0                    # top of the free edge: higher, the walls meet the femur when the knee folds past 104 deg
Z_BOT = Z_TIP + H_CAP + 0.5     # lowest point (at the outer edge): 0.5 above the cap
END_C_BOT = 1.0                 # bottom end: convex, leaves the free edge at 45 deg (prints), square at the outer edge
# upper part: a band along the outer edge, K_TOP mm wide (inward) where it leaves the free edge, tapering to K_TIP at
# the tip; the tip stops R_HUB from the ankle axis (the horn and the pivot screw stay reachable)
K_TIP, R_HUB = 9.0, 30.0
HOOK_SPANS = [(0.32, 0.47), (0.60, 0.75)]   # hooks, as fractions of the free edge from the top. Not lower: the blade curves
                                            # away toward the foot there, a hook would be 5 mm thick (1.6 to 2.2 here)
# Openings in the sides, through both (the grey blade shows through):
#  ('drop', s, k): teardrop leaving the free edge (fraction s from the top), point toward the outer edge and the knee
#  ('oval', d, z, a, b): soft ellipse d mm inside the outer edge at height z, a long (along the edge), b across
#  ('arc', d, z0, z1, r0, r1): a slot following the outer edge d mm inside it, from z0 to z1, radius r0 -> r1
#  ('comma', s, k): a comma leaving the free edge, curling toward the knee, scale k
OPENINGS = [('drop', 0.45, 1.05), ('drop', 0.78, 0.9)]   # (the top one would meet the front's slanted slots)
# Openings in the front (the face seen from outside the robot), square to the outer edge: (y0, y1, z0, z1, r0, r1) is
# a tapered slot (a pair at +-y when y != 0) from (y0, z0, radius r0) to (y1, z1, radius r1); z0 == z1: a round hole.
NOSE_SLOTS = []
# Front openings drawn flat, then wrapped onto the front: (s, y) with s = mm along the outer edge from the top of the
# shell (fractions of its length L below), y across. After Fabien's sketch (2026-12-13): a big rounded triangle high
# on the hood (wide at the top, point down), two slanted slots on either side below it closing in like a V, and two
# upright slots on the axis below.
#  ('tri', s_top, s_bottom, half_width, corner_radius)       (s as fractions of L)
#  ('pick', s_top, s_bottom, half_width, top_corner_r, point_r, side_bulge)   rounded plectrum, point down
#  ('slot', (s0, y0), (s1, y1), width)
#  ('leaf', (s0, y0), (s1, y1), width)        slot swelling in the middle
# sizes matched on Fabien's sketch (2026-12-13), 3/4 view side by side
FRONT = [('pick', 0.14, 0.35, 13.5, 5.5, 3.0, 1.5),
         ('leaf', (0.30, -23.0), (0.45, -12.5), 7.5), ('leaf', (0.30, 23.0), (0.45, 12.5), 7.5),
         ('slot', (0.48, 0.0), (0.61, 0.0), 8.0), ('slot', (0.67, 0.0), (0.80, 0.0), 8.0)]
DROP = dict(n0=5.0, r0=3.8, r1=1.3, length=13.0, tilt=30.0)            # (tilt + half taper <= 45: prints)
COMMA = dict(n0=5.0, r0=3.6, r1=1.1, length=14.0, tilt=18.0, curl=25.0)   # (angles in degrees from the across direction)
H = 0.35                        # level-set grid step (mm)

# ---------- the blade ----------
_in = SIL.buffer(CLR, 64)
def _xs(g, z):
    seg = g.intersection(SLine([(-200, z), (200, z)]))
    return [c[0] for gg in getattr(seg, 'geoms', [seg]) for c in gg.coords]
def x_in(z): return max(_xs(_in, z))          # inner edge (+CLR)
def x_out(z): return min(_xs(SIL, z))         # outer edge

# ---------- free edge: a straight line (the bed) just outside the inner edge ----------
A = np.array([x_in(Z_IN) + HOOK_T, Z_IN]); B = np.array([x_in(Z_BOT) + HOOK_T, Z_BOT])
_gap = min(A[0] + (B[0] - A[0]) * (z - Z_IN) / (Z_BOT - Z_IN) - x_in(z) for z in np.linspace(Z_IN, Z_BOT, 80))
if _gap < HOOK_T - 0.01:   # (the inner edge is hollow, so the line clears it; shifted if a setting makes it bulge)
    A[0] += HOOK_T - _gap; B[0] += HOOK_T - _gap
U = (A - B) / np.linalg.norm(A - B)          # along the free edge, toward the knee
N = np.array([-U[1], U[0]])                  # across, from the free edge toward the outer edge
if N[0] > 0: N = -N
def x_chord(z): return A[0] + (B[0] - A[0]) * (z - A[1]) / (B[1] - A[1])
W_BOT = (x_chord(Z_BOT) - x_out(Z_BOT) + CLR + T + STAND) * abs(N[0])
B = B + U * (1 - END_C_BOT / 2) * W_BOT      # the bottom end of the free edge: the outer side goes on down to Z_BOT
L_EDGE = float(np.linalg.norm(A - B))
def at(s, n):
    """point at a fraction s of the free edge (0 = top, 1 = bottom), n mm from it toward the outer edge"""
    return tuple(A + (B - A) * s + N * n)

# ---------- extent of the shell, seen from the side (x, z) ----------
# lower part: between the free edge and the outer side, convex bottom end
_far = 40.0
_bot = [tuple(B - U * (n - END_C_BOT * n * n / (2 * W_BOT) if n < W_BOT else W_BOT * (1 - END_C_BOT / 2)) + N * n)
        for n in np.linspace(0, W_BOT + _far, 50)]
_lower = SPoly([tuple(A), tuple(A + N * (W_BOT + _far))] + _bot[::-1])
# upper part: a band along the outer edge, from below A up to the tip
E = np.array(OUTER_EDGE)                                         # top (knee) to bottom (foot)
E = E[(E[:, 1] >= A[1] - 20) & (np.hypot(E[:, 0], E[:, 1]) >= R_HUB - 6) & (E[:, 1] <= (TIP_Z if TIP_Z is not None else 99) + 6)]
tg = np.gradient(E, axis=0); tg /= np.linalg.norm(tg, axis=1)[:, None]
nin = np.c_[-tg[:, 1], tg[:, 0]]
if not SIL.contains(SPt(*(E[len(E) // 2] + 2 * nin[len(E) // 2]))): nin = -nin
k0 = float(min(SLine(OUTER_EDGE).distance(SPt(*A)), 40.0))           # band width where it leaves the free edge
t = np.clip((E[:, 1] - A[1]) / max(E[:, 1].max() - A[1], 1e-6), 0, 1)
K = k0 + (K_TIP - k0) * (3 * t * t - 2 * t ** 3)
_band = SPoly([tuple(p) for p in E - nin * _far] + [tuple(p) for p in (E + nin * K[:, None])[::-1]]).buffer(0)
REGION = _lower.union(_band).difference(SPt(0, 0).buffer(R_HUB - 6 if TIP_Z is None else R_HUB, 128))   # (hood: the
REGION = REGION.intersection(SPoly([(-300, -300), (300, -300), (300, TIP_Z if TIP_Z is not None else 8),  # arch below
                                    (-300, TIP_Z if TIP_Z is not None else 8)]))                           # trims it)
REGION = max(getattr(REGION, 'geoms', [REGION]), key=lambda g: g.area)
REGION = REGION.buffer(6, 64).buffer(-12, 64).buffer(6, 64)      # rounded: no corner, a soft tip
log(f'free edge {L_EDGE:.1f} mm, shell from z={REGION.bounds[1]:.1f} to {REGION.bounds[3]:.1f}')

# ---------- openings, seen from the side ----------
def tapered(path, r0, r1):
    """a slot along the path, radius r0 at its start to r1 at its end (round, smooth)"""
    path = np.asarray(path, float); n = len(path)
    g = shapely.union_all([SPt(*p).buffer(r0 + (r1 - r0) * i / (n - 1), 32) for i, p in enumerate(path)])
    return g.buffer(0.4, 32).buffer(-0.4, 32)
_EF = np.array(OUTER_EDGE)[::-1]                                  # foot -> knee
_tf = np.gradient(_EF, axis=0); _tf /= np.linalg.norm(_tf, axis=1)[:, None]
_nf = np.c_[-_tf[:, 1], _tf[:, 0]]
if not SIL.contains(SPt(*(_EF[len(_EF) // 2] + 2 * _nf[len(_EF) // 2]))): _nf = -_nf   # inward
def openings():
    out = []
    for o in OPENINGS:
        if o[0] == 'arc':
            _, d, za, zb, r0, r1 = o
            sel = (_EF[:, 1] >= za) & (_EF[:, 1] <= zb)
            path = SLine(_EF[sel] + _nf[sel] * d)
            path = [path.interpolate(f, normalized=True).coords[0] for f in np.linspace(0, 1, 60)]
            g = tapered(path, r0, r1)
        elif o[0] == 'drop':                    # ('drop', s, k): teardrop, round end by the free edge (fraction s from the
            _, q, k = o; c = DROP               # top), point toward the outer edge, tilted toward the knee, scale k
            dd = np.cos(np.radians(c['tilt'])) * N + np.sin(np.radians(c['tilt'])) * U
            c0 = np.array(at(q, c['n0'] + c['r0'] * k)); c1 = c0 + dd * c['length'] * k
            g = SPt(*c0).buffer(c['r0'] * k, 64).union(SPt(*c1).buffer(c['r1'] * k, 64)).convex_hull
        elif o[0] == 'oval':                    # ('oval', d, z, a, b): soft ellipse d mm inside the outer edge at height z,
            _, d, z, a_, b_ = o                 # a mm long along the edge, b mm across
            j = int(np.argmin(np.abs(_EF[:, 1] - z))); c0 = _EF[j] + _nf[j] * d
            ang = np.degrees(np.arctan2(_tf[j][1], _tf[j][0]))
            g = shapely.affinity.rotate(shapely.affinity.scale(SPt(0, 0).buffer(1, 64), a_ / 2, b_ / 2), ang, origin=(0, 0))
            g = shapely.affinity.translate(g, *c0)
        else:
            _, q, k = o; c = COMMA
            p, pts = np.array(at(q, c['n0'] + c['r0'] * k)), []
            for i in range(40):
                a = np.radians(c['tilt'] + c['curl'] * i / 39)
                pts.append(p.copy()); p = p + (np.cos(a) * N + np.sin(a) * U) * c['length'] * k / 39
            g = tapered(pts, c['r0'] * k, c['r1'] * k)
        if not REGION.buffer(-3.0).contains(g): print('WARNING: opening', o, 'runs into the edge of the shell')
        if g.distance(SLine(OUTER_EDGE)) < 3.0: print('WARNING: opening', o, 'runs into the nose')
        out.append(g)
    return out

# ---------- level set: the shell is where gap <= distance to the blade <= gap + T ----------
_xz_box = REGION.intersection(SIL.buffer(STAND + T + 3)).bounds
x0, z0, x1, z1 = _xz_box[0] - 2, _xz_box[1] - 2, _xz_box[2] + 2, _xz_box[3] + 2
ymax = max(yh(z) for z in np.linspace(z0, z1, 200)) + STAND + T + 2
xs, ys, zs = np.arange(x0, x1, H), np.arange(-ymax, ymax + H, H), np.arange(z0, z1, H)
GX, GZ = np.meshgrid(xs, zs, indexing='ij')
_pts = shapely.points(GX.ravel(), GZ.ravel())
# the outline the shell follows: the blade, drawn out without end on the inner side (+x). The walls then run straight past
# the inner edge and stay open there: the shell never wraps it, and slides on along x (the thickness yh only depends on z)
_oe = [q for q in OUTER_EDGE if q[1] <= 12.0]
SWEPT = SPoly([(300.0, _oe[0][1])] + _oe + [(300.0, _oe[-1][1])]).buffer(0).union(SIL)
a2 = shapely.distance(SWEPT.exterior, _pts).reshape(GX.shape)                # 2D signed distance to that outline
a2[shapely.contains_xy(SWEPT, GX.ravel(), GZ.ravel()).reshape(GX.shape)] *= -1
inR = shapely.contains_xy(REGION, GX.ravel(), GZ.ravel()).reshape(GX.shape)
dR = np.where(inR, shapely.distance(REGION.exterior, _pts).reshape(GX.shape), 0.0)   # depth inside the extent
# gap: CLR at the edges, swelling smoothly inside (blurred: the raw depth has creases along the middle of the extent)
from scipy.ndimage import gaussian_filter
s = np.clip(gaussian_filter(dR, 4.0 / H) / STAND_W, 0, 1)
gap = CLR + STAND * s * s * (3 - 2 * s) * np.clip(dR / 3.0, 0, 1)
log('grid', len(xs), len(ys), len(zs))
yhz = np.array([yh(z) for z in zs], np.float32)
ay = np.abs(ys).astype(np.float32)[None, :, None] - yhz[None, None, :]
def blade_sdf(r):
    """distance to the blade with r mm round corners (r > EDGE_R: inside the real corners)"""
    a = (a2 + r).astype(np.float32)[:, None, :]; b = ay + r
    return np.sqrt(np.maximum(a, 0) ** 2 + np.maximum(b, 0) ** 2) + np.minimum(np.maximum(a, b), 0) - r
D_true = blade_sdf(EDGE_R); D = blade_sdf(ROUND)
# the shell follows the softer blade; where that one cuts inside the real corners, the gap grows by as much
G = np.maximum(gap.astype(np.float32)[:, None, :], CLR + (D - D_true))
del D_true
ay = None
F = np.abs(D - (G + T / 2)) - T / 2
del D, G
F[0], F[-1], F[:, 0], F[:, -1], F[:, :, 0], F[:, :, -1] = 1, 1, 1, 1, 1, 1   # closed surfaces
v, f, _, _ = marching_cubes(F, 0.0, spacing=(H, H, H))
del F
v += [x0, -ymax, z0]
shell = trimesh.Trimesh(v, f[:, ::-1], process=True)
_deg = len(shell.faces) - int(shell.nondegenerate_faces().sum())
shell.update_faces(shell.nondegenerate_faces()); shell.remove_unreferenced_vertices()
log('level set', len(shell.faces), 'faces,', _deg, 'degenerate removed, watertight', shell.is_watertight,
    'winding', shell.is_winding_consistent, 'volume', shell.is_volume)
if shell.volume < 0: shell.invert()
trimesh.smoothing.filter_taubin(shell, iterations=8)

# ---------- mesh helpers ----------
def prism_xz(poly, half):
    """shapely polygon in the (x, z) plane, extruded along y over [-half, half]"""
    m = trimesh.creation.extrude_polygon(poly, 2 * half)        # (x, z, extrusion)
    m.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))   # -> (x, -extrusion, z)
    m.apply_translation([0, half, 0]); return m
def prism_along(poly, origin, a_, b_, c_, length):
    """shapely polygon in the plane (a, b) through origin, extruded along c over +-length/2"""
    m = trimesh.creation.extrude_polygon(poly, length); m.apply_translation([0, 0, -length / 2])
    M = np.eye(4); M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = a_, b_, c_, origin
    m.apply_transform(M)
    if m.volume < 0: m.invert()
    return m
def boolean(op, m1, m2):
    return getattr(trimesh.boolean, op)([m1, m2], engine='manifold')

# keep the extent only (clean cut faces, flat on the bed); the closed offset elsewhere goes
shell = boolean('intersection', shell, prism_xz(REGION, ymax + 5))
if TIP_Z is None:   # hood: arched top edge (highest over the outer edge, lower toward the sides): a turned shape around the
    _w, _yc = max(yh(-41.0), 1.0), np.linspace(-ymax - 5, ymax + 5, 161)              # ankle axis, cut off (clean edge)
    _rc = R_HUB + TOP_DIP * np.clip(np.abs(_yc) / _w, 0, 1.2) ** 2
    _hub = trimesh.creation.revolve(np.r_[[[0, _yc[0]]], np.c_[_rc, _yc], [[0, _yc[-1]]]], sections=360)   # axis z -> y
    _hub.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
    if _hub.volume < 0: _hub.invert()
    shell = boolean('difference', shell, _hub)
shell = max(shell.split(only_watertight=False), key=lambda m: m.volume)
log('trimmed', round(shell.volume / 1000, 2), 'cm3')

# ---------- hooks ----------
U3, N3, Y3 = np.array([U[0], 0, U[1]]), np.array([N[0], 0, N[1]]), np.array([0, 1.0, 0])
for s0, s1 in HOOK_SPANS:
    zz = [A[1] + (B[1] - A[1]) * q for q in (s0, s1)]
    y_tip = min(yh(zz[0]), yh(zz[1])) - HOOK_D
    strip = SPoly([at(s0, 0), at(s1, 0), at(s1, 6), at(s0, 6)]).difference(_in)
    strip = max(getattr(strip, 'geoms', [strip]), key=lambda g: g.area)
    hook = prism_xz(strip, max(yh(z) for z in zz) + CLR + T / 2)
    hook = boolean('difference', hook, trimesh.creation.box([400, 2 * y_tip, 400]))
    o = at((s0 + s1) / 2, 0)                    # lead-in: 45 deg chamfer at the tip, on the bed side
    wedge = SPoly([(-1, -(y_tip + HOOK_C + 1)), (HOOK_C, -y_tip), (HOOK_C, y_tip), (-1, y_tip + HOOK_C + 1)])
    hook = boolean('difference', hook, prism_along(wedge, [o[0], 0, o[1]], N3, Y3, U3, 2 * L_EDGE))
    shell = boolean('union', shell, hook)
log('hooks done')

# ---------- studs in the lower end of the grooves ----------
_gr = SIL.intersection(shapely.geometry.box(-200, Z_FOOT + GROOVE_R, 200, Z_GROOVE_TOP)).buffer(-FLANGE)     # like tibia.py
_gr = _gr.difference(SLine(INNER_EDGE).buffer(CHAN_D + CHAN_FLOOR)).buffer(-GROOVE_R).buffer(GROOVE_R)
_gr = max(getattr(_gr, 'geoms', [_gr]), key=lambda g: g.area).buffer(-STUD_CLR)
zg = _gr.bounds[1]
xg = min(_gr.exterior.coords, key=lambda q: q[1])[0]               # lowest point of the groove: the stud sits there
_gr = _gr.intersection(shapely.geometry.box(xg - STUD_W / 2, -200, xg + STUD_W / 2, 0)).buffer(-0.8).buffer(0.8)
zg = _gr.bounds[1]
foot = shapely.segmentize(_gr.intersection(shapely.geometry.box(-200, zg, 200, zg + STUD_H)), 0.5)
tip = foot.intersection(shapely.geometry.box(-200, zg, 200, zg + STUD_H - STUD_RAMP))
fp, tp = np.array(foot.exterior.coords)[:-1], np.array(tip.exterior.coords)[:-1]
yf = yh(zg)
for sy in (1, -1):
    o = np.c_[fp[:, 0], np.zeros(len(fp)), fp[:, 1]]                # up to the inside of the wall, 0.9 into it
    hit, ri, _ = shell.ray.intersects_location(o, np.tile([0.0, sy, 0.0], (len(o), 1)), multiple_hits=False)
    stud = np.r_[hit + [0, sy * 0.9, 0], np.c_[fp[:, 0], np.full(len(fp), sy * (yf + 0.1)), fp[:, 1]],
                 np.c_[tp[:, 0], np.full(len(tp), sy * (yf - STUD_D)), tp[:, 1]]]
    shell = boolean('union', shell, trimesh.PointCloud(stud).convex_hull)
log('studs done, groove end', [round(q, 1) for q in foot.bounds], 'wall hits', len(hit), '/', len(o))

# ---------- openings ----------
for g in openings():
    shell = boolean('difference', shell, prism_xz(g, ymax + 5))
# nose slots: short cylinders square to the outer edge, hulled two by two (a smooth tapered slot)
for y0, y1, za, zb, r0, r1 in NOSE_SLOTS:
    if za == zb:                                # a round hole: one cylinder (y0: its y, r0: its radius)
        j = int(np.argmin(np.abs(_EF[:, 1] - za))); out = -_nf[j]
        M = np.eye(4); M[:3, 2] = [out[0], 0, out[1]]; M[:3, 0] = [0, 1, 0]; M[:3, 1] = np.cross(M[:3, 2], M[:3, 0])
        M[:3, 3] = np.array([_EF[j][0], y0, _EF[j][1]]) + np.array([out[0], 0, out[1]]) * (STAND / 2 + T)
        shell = boolean('difference', shell, trimesh.creation.cylinder(radius=r0, height=2 * (STAND + T), sections=48, transform=M))
        continue
    sel = (_EF[:, 1] >= za) & (_EF[:, 1] <= zb)
    path = SLine(_EF[sel]); n = 50
    cut = []
    for side in (1, -1):
        cyl = []
        for i, f in enumerate(np.linspace(0, 1, n)):
            p = np.array(path.interpolate(f, normalized=True).coords[0])
            j = int(np.argmin(np.linalg.norm(_EF - p, axis=1))); out = -_nf[j]       # outward, in (x, z)
            c = np.array([p[0], side * (y0 + (y1 - y0) * f), p[1]]) + np.array([out[0], 0, out[1]]) * (STAND / 2 + T)
            M = np.eye(4); M[:3, 2] = [out[0], 0, out[1]]; M[:3, 0] = [0, 1, 0]; M[:3, 1] = np.cross(M[:3, 2], M[:3, 0])
            M[:3, 3] = c
            cyl.append(trimesh.creation.cylinder(radius=r0 + (r1 - r0) * f, height=2 * (STAND + T), sections=24, transform=M))
        cut += [trimesh.util.concatenate([cyl[i], cyl[i + 1]]).convex_hull for i in range(n - 1)]
    shell = boolean('difference', shell, trimesh.boolean.union(cut, engine='manifold'))
# front openings: flat shapes in (s, y) wrapped onto the front, cut square to the outer edge
_r = np.hypot(_EF[:, 0], _EF[:, 1]); _i_top = int(np.argmax(_r < R_HUB)) if (_r < R_HUB).any() else len(_EF) - 1
_FP = _EF[_i_top::-1]; _FN = -_nf[_i_top::-1]                       # top of the shell -> foot; outward normals
_FS = np.r_[0, np.cumsum(np.linalg.norm(np.diff(_FP, axis=0), axis=1))]
L_FRONT = float(np.interp(Z_BOT, _FP[::-1, 1], _FS[::-1]))          # length along the outer edge, top to bottom
def front_shape(o):
    if o[0] == 'tri':
        _, s0, s1, hw, rc = o
        g = SPoly([(s0 * L_FRONT, -hw), (s0 * L_FRONT, hw), (s1 * L_FRONT, 0)]).buffer(-rc, 32).buffer(rc, 32)
    elif o[0] == 'pick':                       # rounded triangle, sides bulging out (a plectrum), point down
        _, s0, s1, hw, rt, rb, bulge = o
        a, b, c = np.array([s0 * L_FRONT + rt, -hw + rt]), np.array([s0 * L_FRONT + rt, hw - rt]), np.array([s1 * L_FRONT - rb, 0.0])
        g0 = SPoly([a, b, c]).centroid.coords[0]
        circ = [(a, rt), (b, rt), (c, rb)]
        for p, q, r in ((a, b, rt), (b, c, (rt + rb) / 2), (c, a, (rt + rb) / 2)):
            m = (p + q) / 2; d = m - np.array(g0); circ.append((m + d / np.linalg.norm(d) * bulge, r))
        g = shapely.unary_union([SPt(*p).buffer(r, 32) for p, r in circ]).convex_hull
    elif o[0] == 'leaf':                       # slot swelling in the middle, rounded ends
        _, (s0, y0), (s1, y1), w = o
        a, b = np.array([s0 * L_FRONT, y0]), np.array([s1 * L_FRONT, y1])
        g = shapely.unary_union([SPt(*(a + (b - a) * t)).buffer(w / 2 * (0.45 + 0.55 * np.sin(np.pi * t)), 32)
                                 for t in np.linspace(0, 1, 41)]).convex_hull
    else:
        _, (s0, y0), (s1, y1), w = o
        g = SLine([(s0 * L_FRONT, y0), (s1 * L_FRONT, y1)]).buffer(w / 2, 32)
    return shapely.segmentize(g, 0.6)
def wrap(g, h0=-3.0, h1=STAND + T + 6):
    m = trimesh.creation.extrude_polygon(g, h1 - h0)
    s, y, h = m.vertices[:, 0], m.vertices[:, 1], m.vertices[:, 2] + h0
    px, pz = np.interp(s, _FS, _FP[:, 0]), np.interp(s, _FS, _FP[:, 1])
    nx, nz = np.interp(s, _FS, _FN[:, 0]), np.interp(s, _FS, _FN[:, 1]); nn = np.hypot(nx, nz)
    m.vertices = np.c_[px + nx / nn * h, y, pz + nz / nn * h]
    if m.volume < 0: m.invert()
    return m
if FRONT:
    shell = boolean('difference', shell, trimesh.boolean.union([wrap(front_shape(o)) for o in FRONT], engine='manifold'))
log('openings done')

# fewer triangles where the surface is flat enough (0.02 mm tolerance: invisible once printed)
import manifold3d
_mf = manifold3d.Manifold(manifold3d.Mesh(vert_properties=np.asarray(shell.vertices, np.float32),
                                          tri_verts=np.asarray(shell.faces, np.uint32))).simplify(0.02).to_mesh()
shell = trimesh.Trimesh(np.asarray(_mf.vert_properties)[:, :3], np.asarray(_mf.tri_verts), process=True)
log('volume cm3', round(shell.volume / 1000, 2), 'bounds', shell.bounds.round(1).tolist(), 'watertight', shell.is_volume,
    'faces', len(shell.faces))
shell.export(P.part('tibia_shell'))
log('tibia_shell:', P.part('tibia_shell'))
# printing face: the plane of the free edges, outward normal = from the outer edge toward the bed
json.dump({'normal': [float(-N[0]), 0.0, float(-N[1])]}, open(P.b('tibia_shell_print.json'), 'w'))
