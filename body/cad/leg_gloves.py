# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Clip-on cosmetic gloves for the femur and the coxa: thin (1.2 mm) colour accents, like the tibia shell but tight.
  femur_glove : a saddle over the femur, put on from above. It covers the top and the outer faces of both arms and of
                the servo block and snaps with a small lip under the outer edges (the walls spread ~1 mm; a full wrap of
                the arms, top and bottom, would need ~9 mm: not mountable). The horn disc and the M5 pivot boss stay
                visible (holes open downward), the arm window is repeated, and it stops on an arc around the ankle
                axis, where the tibia shell takes over. Nothing on the inner faces of the arms: the coxa runs 1 mm from them.
  coxa_cap    : a cap over the coxa's pivot flange, starting on an arc around the M5 pivot boss. Short skirt (it stays
                above the ears of the knee servo); two slit tongues snap into the V grooves of the flange (coxa.py,
                params.COXA_CLIP). Symmetric: the same part on the left and right coxas.
Skin: level set like tibia_shell.py (two offsets of the part, CLR and CLR + T, one minus the other). Every opening and
edge is then cut with exact booleans: cut in the grid, the slanted and round edges came out jagged.
Outputs: stl/femur_glove_left.stl (femur frame) + _right mirror, stl/coxa_cap.stl (coxa frame)."""
import time, numpy as np, trimesh, shapely, manifold3d
from shapely.geometry import Point
from skimage.measure import marching_cubes
import params as P
import femur_geom as F
_t0 = time.time()
def log(*a): print(f'[{time.time() - _t0:5.1f}s]', *a, flush=True)
# clearance to the part, wall thickness (first prints, 2026-12: 0.3 was loose on both, 1.2 too thin for the femur)
CLR_F, T_F = 0.1, 1.6       # femur glove
CLR_C, T_C = 0.1, 1.2       # coxa cap
def sdf2(g, a, b):          # signed 2D distance to a shapely polygon (negative inside)
    d = shapely.distance(g.boundary, shapely.points(a.ravel(), b.ravel())).reshape(a.shape)
    return np.where(shapely.contains_xy(g, a.ravel(), b.ravel()).reshape(a.shape), -d, d)
def slab(d2, t, h):         # 2D distance d2 extruded over |t| <= h
    q = np.abs(t) - h
    return np.where((d2 > 0) & (q > 0), np.hypot(np.maximum(d2, 0), np.maximum(q, 0)), np.maximum(d2, q))
def offset(D, level, org, pitch):
    """closed surface D = level, smoothed"""
    Fd = (D - level).astype(np.float32)
    for k in (0, -1): Fd[k] = Fd[:, k] = Fd[:, :, k] = 1.0
    v, f, _, _ = marching_cubes(Fd, 0.0, spacing=(pitch,) * 3)
    m = trimesh.Trimesh(v + org, f, process=True)
    m.update_faces(m.nondegenerate_faces()); m.remove_unreferenced_vertices()
    if m.volume < 0: m.invert()
    trimesh.smoothing.filter_taubin(m, iterations=8)
    return man(m)
def skin(D, org, pitch, clr, t): return offset(D, clr + t, org, pitch) - offset(D, clr, org, pitch)
def finish(mf, name):
    """the main piece(s), with few triangles on the flat areas (like tibia_shell.py)"""
    parts = [q for q in mf.decompose() if q.volume() > 20]
    m = tri(manifold3d.Manifold.compose(parts).simplify(0.02))
    log(name, 'pieces', len(parts), 'volume cm3', round(m.volume / 1000, 2), 'watertight', m.is_watertight)
    if len(parts) != 1: print('WARNING:', name, 'is in', len(parts), 'pieces')
    return m
# cutting tools: prisms along z (outline in x, y) or along x (outline in y, z), boxes
def prism_z(g, z0, z1):
    out = manifold3d.Manifold()
    for q in getattr(g, 'geoms', [g]):
        if q.is_empty or q.geom_type != 'Polygon': continue
        m = trimesh.creation.extrude_polygon(q, z1 - z0); m.apply_translation([0, 0, z0]); out += man(m)
    return out
def prism_x(g, x0=-60, x1=60):
    return prism_z(g, x0, x1).transform(np.array([[0, 0, 1, 0], [1, 0, 0, 0], [0, 1, 0, 0]], float))     # (y, z, x) -> (x, y, z)
def box(x0, x1, y0, y1, z0, z1): return prism_z(shapely.geometry.box(x0, y0, x1, y1), z0, z1)
def man(m):
    return manifold3d.Manifold(manifold3d.Mesh(np.asarray(m.vertices, np.float32), np.asarray(m.faces, np.uint32)))
def tri(mf): o = mf.to_mesh(); return trimesh.Trimesh(o.vert_properties[:, :3], o.tri_verts, process=True)

# ===================== femur glove (femur frame) =====================
PITCH = 0.3
Y_LO = -42.0                # lower end of the grid (the glove stops before, on the arc around the ankle axis)
R_HUBHOLE = 11.2            # hole over the horn disc (21 mm, flush) / the M5 pivot boss
WIN_M = 0.8                 # margin around the arm window
X_BLK = 20.0                # side walls only beyond this |x|
R_ARC = 34.0                # glove ends on this arc around the ankle axis (the tibia shell hood starts at r ~30 around it)
LIP = 1.4                   # snap lip under the outer edges
g = CLR_F + T_F + 2
xs = np.arange(-F.ARM_X1 - g, F.ARM_X1 + 2.2 + g, PITCH); ys = np.arange(Y_LO - 6, F.Y_P + F.H + g, PITCH); zs = np.arange(-F.H - g, F.H + g, PITCH)
X2, Y2 = np.meshgrid(xs, ys, indexing='ij'); Yb, Zb = np.meshgrid(ys, zs, indexing='ij')
dT = sdf2(F.TOP_G, X2, Y2); dS = sdf2(F.SIDE_G, Yb, Zb)
X, Y, Z = np.meshgrid(xs, ys, zs, indexing='ij')
D = np.maximum(slab(dT[:, :, None], Z, F.H), slab(dS[None, :, :], X, 40.0)).astype(np.float32)
mf = skin(D, np.array([xs[0], ys[0], zs[0]]), PITCH, CLR_F, T_F)
del D, X, Y, Z
# (the smoothing rounds the inside corners a little: they are cut sharp again, like the edges of the femur)
mf -= prism_z(F.TOP_G.buffer(CLR_F, join_style=2), -F.H - CLR_F, F.H + CLR_F) ^ prism_x(F.SIDE_G.buffer(CLR_F, join_style=2))
mf -= prism_x(Point(F.Y_P, 0).buffer(R_HUBHOLE, 96))                # horn disc / pivot boss
mf -= prism_x(F.DROP_G.buffer(WIN_M, 64))                           # the arm window
mf -= prism_x(Point(F.Y_T, 0).buffer(R_ARC, 256))                   # lower end: arc around the ankle axis
mf -= prism_z(F._u_inside.buffer(0.8, join_style=2), -60, 60)       # no wall on the inner faces of the arms
mf -= box(-X_BLK, X_BLK, -90, 60, -60, F.H - 0.2)                   # block: only the top between the side walls
# it goes on from above (-z), the side walls spreading LIP mm: below mid-height, nothing over the faces of the femur
# (bottom of the arms and of the block) except a LIP-wide lip under the outer edges, on the straight part of the arms and
# the -x side of the block; from the hub on, nothing at all below mid-height: the walls slide past the pivot boss and the
# horn screws, and the end of the arm is only capped from above
mf -= prism_z(F.TOP_G.buffer(-LIP), -60, 0)
mf -= prism_z(F._u_inside.buffer(LIP + 0.2, join_style=2), -60, 0)       # no lip under the inner edges
mf -= prism_z(F.TOP_G.buffer(-0.05).intersection(shapely.geometry.box(-60, F.Y_P - 14, 60, 60)), -60, 0)
mf -= box(-60, 60, F.Y_P - R_HUBHOLE, 60, -60, 0)
fg = finish(mf, 'femur_glove')
fg.export(P.part('femur_glove')); log('femur_glove:', P.part('femur_glove'))
P.export_right('femur_glove', [-1, 1, 1])

# ===================== coxa cap (coxa frame) =====================
PITCH = 0.2
HY, W, YE = P.COXA_HY, 13.0, P.COXA_END                             # hip axis, flange half width, flange end (coxa.py)
plate = F.rnd(shapely.geometry.Polygon([(-W, HY), (-W, YE), (W, YE), (W, HY)]).union(Point(0, HY).buffer(W, 96)), 2.0)
R_C0 = 11.0                 # the cap starts on this arc around the hip axis (M5 pivot boss r 8)
SKIRT = 1.8                 # down the flange edge: stops above the ears of the knee servo (z 27.25)
C = P.COXA_CLIP
Z_TONGUE = 25.4             # the tongues go down to here (flange bottom 25, base top 24)
SLIT, X_SLIT = 0.8, 7.0     # slits on each side of a tongue, from the edge in to |x| = X_SLIT (flex length)
g = CLR_C + T_C + 2
xs = np.arange(-W - g, W + g, PITCH); ys = np.arange(HY - W - g, YE + g, PITCH); zs = np.arange(25 - g, 30 + g, PITCH)
X2, Y2 = np.meshgrid(xs, ys, indexing='ij'); dP = sdf2(plate, X2, Y2)
X, Y, Z = np.meshgrid(xs, ys, zs, indexing='ij')
D = slab(dP[:, :, None], Z - 27.5, 2.5).astype(np.float32)
mf = skin(D, np.array([xs[0], ys[0], zs[0]]), PITCH, CLR_C, T_C)
mf -= box(-60, 60, -60, HY, 0, 60) + prism_z(Point(0, HY).buffer(R_C0, 128), 0, 60)
mf -= box(-60, 60, -60, C['y0'], 0, 30 - SKIRT) + box(-60, 60, C['y1'], 60, 0, 30 - SKIRT) + box(-60, 60, -60, 60, 0, Z_TONGUE)
for sx in (-1, 1):
    for ya in (C['y0'] - SLIT, C['y1']): mf -= box(*sorted((sx * X_SLIT, sx * 60)), ya, ya + SLIT, 0, 60)
# beads on the tongues: 0.6 mm into the 0.8 groove (the first print only had 0.2: loose), a hair above its middle so that
# the V pulls the cap down; flanks at 45 deg (the cap prints upside down)
xi = W + CLR_C; BD = 0.6 + CLR_C; ZB = C['z'] + 0.1
bead = manifold3d.Manifold()
for s in (1, -1):
    prof = [(s * (xi - BD), ZB), (s * (xi + 0.7), ZB - 0.7 - BD), (s * (xi + 0.7), ZB + 0.7 + BD)]
    if s < 0: prof = prof[::-1]
    cs = manifold3d.CrossSection([[(p[0], p[1]) for p in prof]])
    pr = manifold3d.Manifold.extrude(cs, C['y1'] - C['y0'] - 1.0)          # along local z -> rotate to +y
    M = np.array([[1, 0, 0, 0], [0, 0, 1, C['y0'] + 0.5], [0, 1, 0, 0]], float)   # (x, z_prof, y_ext) -> (x, y, z)
    bead += pr.transform(M)
cc = finish(mf + bead, 'coxa_cap')
cc.export(P.part('coxa_cap')); log('coxa_cap:', P.part('coxa_cap'))
