# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Femur. Frame: knee pivot = X axis at (y=18.5, z=0); ankle axis = X axis at (y=Y_T, z=0).
Truss arms; horn on the -X side, M5 pivot on the +X side; DS3218 ankle servo lying down, 695 bearing in the wall.
Output: stl/femur_vNN.stl"""
from build123d import *
import params as _P
if _P.FEMUR_LENGTH < 90: raise ValueError('FEMUR_LENGTH < 90 mm: the ankle servo would hit the coxa (see params.py)')
from shapely.geometry import Polygon as SP, Point
def rnd(g,r):  # rounds every corner (convex and concave)
    return g.buffer(r,join_style=1).buffer(-2*r,join_style=1).buffer(r,join_style=1)
from shapely.geometry.polygon import orient
def pts_of(g): return [tuple(p) for p in list(orient(g,1.0).exterior.coords)[:-1]]
import numpy as np
# ---------- parameters ----------
Y_P       = 18.5                    # femur pivot
Y_T       = Y_P - _P.FEMUR_LENGTH   # tibia axis (axis distance set in params.py)
H         = 14.25                   # half height (z) at the servo
ARM_X0, ARM_X1 = 25.0, 30.0         # fork arms (5 thick)
TOP_TO_TAB = _P.DS3218['bottom_to_tab']   # case bottom -> underside of the tabs (DS3218)
X_TAB     = 17.5                    # tab seat face
X_TOP     = X_TAB - TOP_TO_TAB      # inner face of the wall = servo bottom (bearing)
WALL      = 5.0
SERVO_L, SERVO_W = 40.0 + 2*_P.SERVO_CLR + 0.2, 20.0 + 2*_P.SERVO_CLR   # pocket (SERVO_CLR per side, +0.2 lengthwise)
SPLINE_OFF = 10.05                    # shaft 9.7 mm from the case center, on the -Y side
TAB_SPACING, TAB_PAIR = 49.0, 10.0
Y_SC      = Y_T + SPLINE_OFF        # servo case center
Y_BOX0, Y_BOX1 = Y_SC - 27.5, Y_SC + 30.5    # servo block (with tab seats)
U_BOTTOM  = -25.0                   # bottom of the U between the arms (coxa clearance: >= 43.5 from the pivot)
CH        = 2.0                     # general chamfer (crystal style)

def xy_prism(pts, z0, z1):
    p = extrude(Plane.XY.offset(z0) * Polygon(*pts, align=None), amount=z1 - z0)
    bb = p.bounding_box()
    if bb.min.Z < z0 - 1e-3: p = Pos(0, 0, z0 - bb.min.Z) * p
    return p
def yz_prism(pts, x0, x1):          # profile in the (y,z) plane, extruded along X (direction forced)
    p = extrude(Plane.YZ.offset(x0) * Polygon(*pts, align=None), amount=x1 - x0)
    bb = p.bounding_box()
    if bb.min.X < x0 - 1e-3: p = Pos(x0 - bb.min.X, 0, 0) * p
    return p

# ---------- top view outline (XY) ----------
xb0, xb1 = X_TOP - WALL, X_TAB
top = [(-ARM_X1, Y_P + 12), (-ARM_X1, U_BOTTOM + 4), (xb0, Y_BOX1 - 2), (xb0, Y_BOX0 + 3), (xb0 + 4, Y_BOX0),
       (xb1 - 4, Y_BOX0), (xb1, Y_BOX0 + 3), (xb1, Y_BOX1 - 2), (ARM_X1, U_BOTTOM + 4), (ARM_X1, Y_P + 12),
       (ARM_X0, Y_P + 12), (ARM_X0, U_BOTTOM + 7), (ARM_X0 - 6, U_BOTTOM), (-ARM_X0 + 6, U_BOTTOM),
       (-ARM_X0, U_BOTTOM + 7), (-ARM_X0, Y_P + 12)]
body = xy_prism(pts_of(rnd(SP(top), 1.6).simplify(0.05)), -H, H)
# ---------- side profile (YZ): blade tapering toward the pivot, rounded pointed end ----------
HP = 11.5                                   # half height at the pivot
R_END = 12.0                                # rounded end centered on the pivot
side_g = SP([(Y_P, HP), (Y_P - 12, HP), (U_BOTTOM - 2, H), (Y_BOX0, H), (Y_BOX0, -H),
        (U_BOTTOM - 2, -H), (Y_P - 12, -HP), (Y_P, -HP)]).union(Point(Y_P, 0).buffer(R_END, 64))
side_g = rnd(side_g, 4.0).simplify(0.05)
body = body & yz_prism(pts_of(side_g), -40, 40)
# ---------- chamfers on the outer vertical edges (faceted look) ----------
try:
    body = chamfer(body.edges().filter_by(Axis.X).group_by(Axis.Y)[0], CH)
except Exception as e: print('chamfer skipped', e)
# ---------- tibia servo pocket ----------
pocket = Pos((X_TOP + X_TAB + 20) / 2, Y_SC, 0) * Box(X_TAB + 20 - X_TOP, SERVO_L, SERVO_W)
body -= pocket
# 695 bearing seat (5x13x4) in the wall: 13.1 mm, 4 deep from the outside, then 7 mm through
body -= Pos(xb0 - 1, Y_T, 0) * Rot(0, 90, 0) * Cylinder(_P.BEARING_SEAT_R, 1 + _P.BEARING['w'], align=(Align.CENTER, Align.CENTER, Align.MIN))
body -= Pos(xb0 - 1, Y_T, 0) * Rot(0, 90, 0) * Cylinder(3.5, WALL + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
# tab screws, 3 mm, 8 deep (spacing 49 x 10)
for yy in (Y_SC - TAB_SPACING / 2, Y_SC + TAB_SPACING / 2):
    for zz in (-TAB_PAIR / 2, TAB_PAIR / 2):
        body -= Pos(X_TAB + 0.1, yy, zz) * Rot(0, -90, 0) * Cylinder(1.5, 8.1, align=(Align.CENTER, Align.CENTER, Align.MIN))
# cable passage: slot open over the full height and outward (-Y end), horn side, to slide the cable in
body -= Pos((X_TOP + X_TAB + 2) / 2, (Y_SC - SERVO_L / 2 + 0.5 + Y_BOX0 - 2) / 2, 0) * Box(X_TAB + 2 - X_TOP, (Y_SC - SERVO_L / 2 + 0.5) - (Y_BOX0 - 2), 6.0)
body -= Pos((X_TOP + 2) / 2, Y_SC - SERVO_L / 2 - 4, 0) * Box(2 - X_TOP + 0.1, 9, 7.8)    # DS3218 grommet (7 mm wide)
# ---------- pivot interfaces ----------
for side_x, outer in ((-ARM_X1, -1), (ARM_X1, 1)):
    pass
# -X arm: 21 mm horn disc (2.5 deep on the outer side), 9 mm hub, 4 x 2 mm screws at r=7
body -= Pos(-ARM_X1 - 0.1, Y_P, 0) * Rot(0, 90, 0) * Cylinder(10.5, 2.6, align=(Align.CENTER, Align.CENTER, Align.MIN))
body -= Pos(-ARM_X1 - 1, Y_P, 0) * Rot(0, 90, 0) * Cylinder(4.5, 7, align=(Align.CENTER, Align.CENTER, Align.MIN))
# -X arm: horn, 9 mm hub + 4 x 2 mm screws (the 21 mm counterbore is cut above)
body -= Pos(-ARM_X1 - 1, Y_P, 0) * Rot(0, 90, 0) * Cylinder(4.5, 7, align=(Align.CENTER, Align.CENTER, Align.MIN))
for a in range(4):
    dy, dz = 7 * np.cos(a * np.pi / 2), 7 * np.sin(a * np.pi / 2)
    body -= Pos(-ARM_X1 - 1, Y_P + dy, dz) * Rot(0, 90, 0) * Cylinder(1.0, 7, align=(Align.CENTER, Align.CENTER, Align.MIN))
# +X arm: pivot = M5 screw (tapped 4.2 mm) in the 695 bearing; chamfered outer boss + 2.5 mm inner spacer
body += Pos(ARM_X1 - 0.1, Y_P, 0) * Rot(0, 90, 0) * Cone(8.0, 6.0, 2.1, align=(Align.CENTER, Align.CENTER, Align.MIN))
body += Pos(ARM_X0 + 0.1, Y_P, 0) * Rot(0, -90, 0) * Cone(5.0, 4.0, 0.9, align=(Align.CENTER, Align.CENTER, Align.MIN))   # 0.8 shim against the inner race
body -= Pos(ARM_X0 - 4, Y_P, 0) * Rot(0, 90, 0) * Cylinder(_P.PIVOT_TAP_D/2, 12, align=(Align.CENTER, Align.CENTER, Align.MIN))
# ---------- complementary triangular cut-outs in the arms (through along X) ----------
ya, yb = Y_P - 13.5, U_BOTTOM + 3.5
zt = lambda y: HP + (H - HP) * (Y_P - 12 - y) / (Y_P - 12 - (U_BOTTOM - 2)) if y < Y_P - 12 else HP
m = 3.6
t1 = [(ya, zt(ya) - m), (yb, zt(yb) - m), (yb, -zt(yb) + m + 2.4)]          # upper triangle
t2 = [(ya, -zt(ya) + m), (ya, zt(ya) - m - 2.4 * 1.0 - 3.0), (yb + 2.5, -zt(yb) + m)]  # complementary lower one
for tri in (t1, t2):
    tri = pts_of(SP(tri).buffer(-1.6, join_style=1).buffer(1.6, join_style=1).simplify(0.05))
    try: body -= yz_prism(tri, -ARM_X1 - 1, -ARM_X0 + 1) + yz_prism(tri, ARM_X0 - 1, ARM_X1 + 1)
    except Exception as e: print('triangle skipped', e)
print('volume cm3', round(body.volume / 1000, 1), 'bbox', body.bounding_box())
import params as P, trimesh
export_stl(body, P.part('femur'))
_m=trimesh.load(P.part('femur'))
if not _m.is_volume: trimesh.repair.fill_holes(_m); _m.export(P.part('femur'))
print('femur:',P.part('femur'))
