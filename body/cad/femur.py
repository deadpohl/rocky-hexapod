# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Femur. Frame: knee pivot = X axis at (y=18.5, z=0); ankle axis = X axis at (y=Y_T, z=0).
Wishbone arms flowing into the servo block; horn on the -X side, M5 pivot on the +X side; DS3218 ankle servo lying down, 695 bearing in the wall.
Output: stl/femur_left.stl"""
from build123d import *
import params as _P
if _P.FEMUR_LENGTH < 90: raise ValueError('FEMUR_LENGTH < 90 mm: the ankle servo would hit the coxa (see params.py)')
from shapely.geometry.polygon import orient
def pts_of(g): return [tuple(p) for p in list(orient(g,1.0).exterior.coords)[:-1]]
import numpy as np
# parameters and outlines: femur_geom.py (shared with the clip-on glove, leg_gloves.py)
from femur_geom import (Y_P, Y_T, H, ARM_X0, ARM_X1, X_TAB, X_TOP, WALL, SERVO_L, SERVO_W, Y_SC, Y_TABS, Y_BOX0,
                        TAB_SPACING, TAB_PAIR, xb0, TOP_G, SIDE_G, DROP_G)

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

# ---------- top view outline (XY) x side profile (YZ): see femur_geom.py ----------
body = xy_prism(pts_of(TOP_G), -H, H)
body = body & yz_prism(pts_of(SIDE_G), -40, 40)
# (no edge fillet: OCC refuses it on this part)
# ---------- tibia servo pocket ----------
pocket = Pos((X_TOP + X_TAB + 20) / 2, Y_SC, 0) * Box(X_TAB + 20 - X_TOP, SERVO_L, SERVO_W)
body -= pocket
# 695 bearing seat (5x13x4) in the wall: 13.1 mm, 4 deep from the outside, then 7 mm through (2.5 mm left behind the bearing)
body -= Pos(xb0 - 1, Y_T, 0) * Rot(0, 90, 0) * Cylinder(_P.BEARING_SEAT_R, 1 + _P.BEARING['w'], align=(Align.CENTER, Align.CENTER, Align.MIN))
body -= Pos(xb0 - 1, Y_T, 0) * Rot(0, 90, 0) * Cylinder(3.5, WALL + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
# tab screws, 3 mm, 8 deep (spacing 49 x 10)
for yy in (Y_TABS - TAB_SPACING / 2, Y_TABS + TAB_SPACING / 2):
    for zz in (-TAB_PAIR / 2, TAB_PAIR / 2):
        body -= Pos(X_TAB + 0.1, yy, zz) * Rot(0, -90, 0) * Cylinder(1.5, 8.1, align=(Align.CENTER, Align.CENTER, Align.MIN))
# cable passage: slot open over the full height and outward (-Y end), horn side, to slide the cable in;
# 7.8 mm all along (DS3218 grommet: 7 mm; a narrower part caught the cable)
body -= Pos((X_TOP + X_TAB + 2) / 2, (Y_SC - SERVO_L / 2 + 0.5 + Y_BOX0 - 2) / 2, 0) * Box(X_TAB + 2 - X_TOP, (Y_SC - SERVO_L / 2 + 0.5) - (Y_BOX0 - 2), 7.8)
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
# ---------- one teardrop window per arm (through along X): round end toward the block, point toward the pivot ----------
_drop = pts_of(DROP_G.simplify(0.05))
try: body -= yz_prism(_drop, -ARM_X1 - 1, -ARM_X0 + 1) + yz_prism(_drop, ARM_X0 - 1, ARM_X1 + 1)
except Exception as e: print('window skipped', e)
print('volume cm3', round(body.volume / 1000, 1), 'bbox', body.bounding_box())
import params as P, trimesh
export_stl(body, P.part('femur'))
_m=trimesh.load(P.part('femur'))
if not _m.is_volume: trimesh.repair.fill_holes(_m); _m.export(P.part('femur'))
print('femur:',P.part('femur'))
P.export_right('femur', [-1, 1, 1])   # right legs: mirror across the leg plane (x=0)
