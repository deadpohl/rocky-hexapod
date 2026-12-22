# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Arched tibia + TPU cap. Frame: ankle axis = origin, rotation axis // Y, Z up, foot toward -Z.
Fork (horn on the -Y side, M5 pivot on the +Y side). Below it, an organic blade after the first robot's tibia
(Leg_C): seen from the side it sweeps in an arc from the ankle to the foot and narrows on the way; across, an
I-beam (a groove on each face, the two edges stay full). 20 mm half-cylinder foot (the pressure sensor wraps
around it), TPU cap screwed on the side (M3). A channel in the inner edge takes the sensor's tail and wires up to
the fork.
Outputs: stl/tibia_left.stl, stl/cap_tpu.stl"""
from build123d import *
import numpy as np
from shapely.geometry import Polygon as SPoly, Point as SPt, box as sbox, LineString as SLine
import params as P
if not 140 <= P.TIBIA_LENGTH <= 200: print('WARNING: TIBIA_LENGTH outside the tested range (145-195 mm), check the blade')
# the blade's parameters and side outline live in tibia_geom.py (shared with the clip-on shell, tibia_shell.py)
from tibia_geom import *
from tibia_geom import _zc, _outer, _inner, _foot, _blade, _sil


# ---------- side outline: one smooth closed spline ----------
# the outline is smooth all around: one closed spline (a polygon of hundreds of segments would not take the fillets)
_ring = _sil.exterior
_n = int(_ring.length / 2.5)                     # evenly spaced points (uneven ones make the fillets fail)
_pts = np.array([_ring.interpolate(i * _ring.length / _n).coords[0] for i in range(_n)])
with BuildPart() as _bp:
    with BuildSketch(Plane.XZ):
        with BuildLine(): Spline(*[tuple(p) for p in _pts], periodic=True)
        make_face()
    extrude(amount=OUT+1, both=True)
body = _bp.part

# ---------- thickness ----------
# one smooth closed curve too (its far ends, above and below the part, are free to round off)
zs = list(np.linspace(Z_TIP-30, 70, 120))
right = [(yh(z), z) for z in zs]
prof = [(y, z) for y, z in right] + [(-y, z) for y, z in reversed(right)]
with BuildPart() as _bp:
    with BuildSketch(Plane.YZ):
        with BuildLine(): Spline(*prof, periodic=True)
        make_face()
    extrude(amount=100, both=True)
body = body & _bp.part
for _r in (EDGE_R, EDGE_R * 0.75, EDGE_R * 0.5):   # every edge of the outline rounded, both faces (organic, and
    try:                                          # kinder to the hands); OCC sometimes refuses a radius
        body = fillet(body.edges(), _r)
        print('edges rounded, radius', _r)
        break
    except Exception as e:  # noqa: BLE001 -- the next radius, or sharp edges: still a good part
        print('edge fillet', _r, 'failed:', e)
g = GAP/2
body = body - prism_yz([(-g,40),(-g,NOTCH_Z+4),(-g+4,NOTCH_Z),(g-4,NOTCH_Z),(g,NOTCH_Z+4),(g,40)])

# ---------- I-beam grooves (both faces) ----------
_groove = _sil.intersection(sbox(-200, Z_FOOT + GROOVE_R, 200, Z_GROOVE_TOP)).buffer(-FLANGE)
_groove = _groove.difference(SLine(_inner).buffer(CHAN_D + CHAN_FLOOR))   # inner flange: room for the sensor channel
_groove = _groove.buffer(-GROOVE_R).buffer(GROOVE_R)
for piece in getattr(_groove, 'geoms', [_groove]):
    if piece.area < 50: continue
    body = body - (prism_xz(list(piece.exterior.coords)[:-1], OUT) - Box(400, WEB, 400))   # both faces, the web stays

# ---------- sensor channel (inner edge) ----------
_z0 = Z_TIP + H_CAP - CHAN_RAMP / 2                    # start of the ramp, under the top of the cap
_xi = FOOT_X + FOOT_R                                  # inner face of the foot zone (straight, vertical)
_chan = (_sil.buffer(1.0, 64).difference(_sil.buffer(-CHAN_D, 64))   # band CHAN_D deep along the whole outline
                                                       # (from 1 mm outside: the spline outline bulges a little)...
         .intersection(SLine(_inner).buffer(CHAN_D + 2))                 # ...on the inner edge only
         .intersection(sbox(-200, _z0 + CHAN_RAMP, 200, NOTCH_Z + 1)))   # ...up to the floor of the fork
_chan = _chan.union(SPoly([(_xi + 1, _z0), (_xi - CHAN_D, _z0 + CHAN_RAMP), (_xi + 1, _z0 + CHAN_RAMP + 0.5)]))  # ramp
# (cut on the exported mesh, below: cut on the solid, its faces against the spline and fillet faces tessellate with gaps)

# ---------- servo interface ----------
def cyl(dm,y0,y1,x=0,z=0): return Pos(x,(y0+y1)/2,z)*Rot(X=90)*Cylinder(dm/2,abs(y1-y0))
# -Y side: horn (21 mm counterbore, 9 mm hub, 4 x 2 mm screws)
body = body - cyl(21,-OUT-0.01,-OUT+2.5) - cyl(9,-OUT-0.01,-GAP/2+0.01)
for dx,dz in [(HORN_R,0),(-HORN_R,0),(0,HORN_R),(0,-HORN_R)]:
    body = body - cyl(2.0,-OUT+2.5-0.01,-GAP/2+0.01,dx,dz)
# +Y side: pivot = M5 screw (tapped 4.2 mm); chamfered outer boss + 0.8 shim against the inner race (same stack as the
# knee and the hip: M5 x 12)
body = body + Pos(0,OUT-0.1,0)*Rot(X=-90)*Cone(8.0,6.0,2.1,align=(Align.CENTER,Align.CENTER,Align.MIN))
body = body + Pos(0,GAP/2+0.1,0)*Rot(X=90)*Cone(5.0,4.0,0.9,align=(Align.CENTER,Align.CENTER,Align.MIN))
body = body - cyl(P.PIVOT_TAP_D,GAP/2-4,OUT+4)
bb=body.bounding_box()
print('volume cm3',round(body.volume/1000,1),'bbox',bb.min,bb.max,'valid',body.is_valid)
# ---------- side screw of the TPU cap (pilot hole in the tibia, +Y side) ----------
Z_SCREW = Z_TIP + H_CAP - P.CAP['screw_from_top']
body -= Pos(FOOT_X, 0, Z_SCREW) * Rot(X=-90) * Cylinder(P.SERVO_PILOT_D/2, 40, align=(Align.CENTER,Align.CENTER,Align.MIN))   # 2.5 mm for an M3 screw
export_stl(body,P.part('tibia'),tolerance=0.01,angular_tolerance=0.1)   # (fine: the spline and fillet faces then close)
import trimesh
_T = trimesh.load(P.part('tibia'))
_cm = trimesh.creation.extrude_polygon(max(getattr(_chan, 'geoms', [_chan]), key=lambda g: g.area).simplify(0.05), CHAN_W)    # (x, z) outline, extruded along Y
_cm.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0])); _cm.apply_translation([0, CHAN_W / 2, 0])
_T = trimesh.boolean.difference([_T, _cm], engine='manifold')
_T.export(P.part('tibia'))
print('sensor channel cut, volume cm3', round(_T.volume / 1000, 1), 'watertight', _T.is_volume)
print('tibia:',P.part('tibia'))
P.export_right('tibia', [1, -1, 1])   # right legs: mirror across the leg plane (y=0)
# ---------- TPU cap: dilated hull of the foot (0.5 clearance for the sensor, 2 thick) ----------
import trimesh
T=trimesh.load(P.part('tibia'))
low=trimesh.creation.box([300,300,H_CAP+8]); low.apply_translation([0,0,Z_TIP+(H_CAP+8)/2-0.01])
foot=trimesh.boolean.intersection([T,low],engine='manifold')
ico=trimesh.creation.icosphere(subdivisions=2,radius=1.0).vertices
hv=foot.convex_hull.vertices
def dil(r): return trimesh.Trimesh((hv[:,None,:]+ico[None]*r).reshape(-1,3)).convex_hull
CLR, T_CAP = P.CAP['sensor_clr'], P.CAP['wall']
clip=trimesh.creation.box([300,300,H_CAP+5]); clip.apply_translation([0,0,Z_TIP-5+(H_CAP+5)/2])
cap=trimesh.boolean.difference([trimesh.boolean.intersection([dil(CLR+T_CAP),clip],engine='manifold'),dil(CLR)],engine='manifold')
# a hole on both sides: the same cap fits the left tibias (pilot hole on +Y) and the mirrored right ones (on -Y)
hole=trimesh.creation.cylinder(radius=1.65,height=80); hole.apply_transform(trimesh.transformations.rotation_matrix(np.pi/2,[1,0,0])); hole.apply_translation([FOOT_X,0,Z_SCREW])
cap=trimesh.boolean.difference([cap,hole],engine='manifold')
cap.export(P.part('cap_tpu')); print('cap', cap.is_volume, round(cap.volume/1000,2),'cm3', cap.bounds.round(1).tolist())
