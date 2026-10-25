# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""3-part base for 254 x 254 printers, assembled by GLUING only (thick CA glue or epoxy).
  A = front (screen, 2 pockets)   B = rear left (2 pockets)   C = rear right (2 pockets, switch)
Joints:
  - plate: dovetails (interlock in the plane, dropped in from above);
  - walls: vertical tongue inside the wall thickness (alignment + gluing surface);
  - splice plates: 3 mm strips glued on the plate, across each cut (bending stiffness).
Input: stl/base_vNN.stl (one-piece base).  Outputs: stl/base_a/b/c_vNN.stl, stl/splice_vNN.stl (2 parts in the file)."""
import numpy as np, trimesh, manifold3d as mf
from shapely.geometry import Polygon as SP, LineString, box as sbox, MultiPolygon
from shapely.ops import unary_union
import params as P

S = P.SPLIT; XS, YS, GAP = S['x'], S['y'], S['gap']
BIG = 600
base = trimesh.load(P.part('base'))

def section(z):
    s = base.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
    p, _ = s.to_2D(to_2D=np.eye(4))
    return unary_union(list(p.polygons_full))
plate = section(2.5)                    # plate (with its holes)
above = section(8.0).buffer(1.0)        # everything above the plate (walls, pockets, screen support)
free = plate.buffer(-0.01).difference(above)

# ---------- dovetails ----------
NECK, HEAD, DEPTH = 8.0, 13.0, 7.0
def dovetail(s, t, d):                  # s: point on the cut, t: cut direction, d: toward the neighboring part
    s, t, d = map(np.asarray, (s, t, d))
    return SP([s - t*NECK/2 - d*0.5, s + t*NECK/2 - d*0.5, s + t*HEAD/2 + d*DEPTH, s - t*HEAD/2 + d*DEPTH]).buffer(0.6).buffer(-0.6)
def tabs_along(p0, p1, t, d, avoid, pitch=34.0):
    out = []; L = np.linalg.norm(np.subtract(p1, p0)); last = -1e9
    for k in np.arange(0, L, 1.0):
        s = np.asarray(p0) + np.asarray(t) * k
        if k - last < pitch or avoid(s): continue
        tab = dovetail(s, t, d)
        if free.contains(tab.buffer(2.5)): out.append(tab); last = k
    return out
tabs_A = tabs_along((XS, -200), (XS, 400), (0, 1), (-1, 0), lambda s: abs(s[1] - YS) < 18)   # A -> B/C
tabs_B = tabs_along((-200, YS), (XS, YS), (1, 0), (0, -1), lambda s: XS - s[0] < 18)          # B -> C

# ---------- tongues in the walls ----------
def wall_tongues(p0, p1, d, ztest=20.0):
    out = []; seam = LineString([p0, p1]); w = section(ztest)
    inter = seam.intersection(w)
    for seg in getattr(inter, 'geoms', [inter]):
        if seg.is_empty or seg.length < 2: continue
        c = np.asarray(seg.interpolate(0.5, normalized=True).coords[0]); t = np.subtract(p1, p0); t = t/np.linalg.norm(t)
        hw = seg.length/6
        out.append(SP([c - t*hw, c + t*hw, c + t*hw + np.asarray(d)*4.0, c - t*hw + np.asarray(d)*4.0]))
    return out
tong_A = wall_tongues((XS, -200), (XS, YS - 1), (-1, 0)) + wall_tongues((XS, YS + 1), (XS, 400), (-1, 0))
tong_B = wall_tongues((-200, YS), (XS - 1, YS), (0, -1))

# ---------- regions ----------
reg_A = unary_union([sbox(XS, -BIG, BIG, BIG)] + tabs_A + tong_A)
rest = sbox(-BIG, -BIG, BIG, BIG).difference(reg_A)
reg_B = unary_union([sbox(-BIG, YS, BIG, BIG)] + tabs_B + tong_B).intersection(rest)
reg_C = rest.difference(reg_B)

def prism(poly, z0=-5, z1=150):
    polys = getattr(poly, 'geoms', [poly]); ms = []
    for g in polys:
        if g.area < 1: continue
        ms.append(trimesh.creation.extrude_polygon(g, z1 - z0).apply_translation([0, 0, z0]))
    return trimesh.util.concatenate(ms)
def clean(m):
    mm = mf.Manifold(mf.Mesh(vert_properties=np.asarray(m.vertices, np.float32), tri_verts=np.asarray(m.faces, np.uint32))).simplify(0.01).to_mesh()
    return trimesh.Trimesh(np.asarray(mm.vert_properties)[:, :3], np.asarray(mm.tri_verts), process=False)
def fit(m):                              # smallest bounding box side, turning the part on the print bed
    v = m.vertices[:, :2]; best = (1e9, 0)
    for a in np.radians(np.arange(0, 180, 1)):
        R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]); e = np.ptp(v @ R, axis=0)
        best = min(best, (max(e), np.degrees(a)))
    return best

parts = {}
for name, reg in (('base_a', reg_A), ('base_b', reg_B), ('base_c', reg_C)):
    piece = trimesh.boolean.intersection([base, prism(reg.buffer(-GAP, join_style=2))], engine='manifold')
    piece = clean(piece); piece.export(P.part(name)); parts[name] = piece
    side, ang = fit(piece)
    print(f'{name}: watertight {piece.is_volume}  {piece.volume/1000:.1f} cm3  longest side {side:.0f} mm (turned by {ang:.0f} deg)')

# ---------- splice plates (strips glued over each cut, inside the base) ----------
ECL_T, ECL_W = 3.0, 2*S['band'] - 2.0
strips = []
for line in (LineString([(XS, -200), (XS, 400)]), LineString([(-200, YS), (XS - ECL_W/2 - 1.0, YS)])):
    band = line.buffer(ECL_W/2, cap_style=2).intersection(free.buffer(-0.6))
    best = max(getattr(band, 'geoms', [band]), key=lambda g: g.area)
    best = best.buffer(-2.5, join_style=1).buffer(2.0, join_style=1)        # rounded corners, 0.5 mm from the walls
    if best.geom_type != 'Polygon': best = max(best.geoms, key=lambda g: g.area)
    m = trimesh.creation.extrude_polygon(best, ECL_T); m.apply_translation([0, 0, 5.0])
    strips.append(m); print('splice plate', round(best.length/2), 'mm long')
ecl = trimesh.util.concatenate(strips)
ecl.export(P.part('splice')); print('splice plates:', P.part('splice'), 'watertight', ecl.is_volume)
