# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Coxa (hip). Frame: vertical hip axis at (0,-8.05); flanges at z +-(25..30) (horn at the bottom, M5 pivot at the top);
knee servo pocket (SER0066) between the cheek (servo bottom, 695 bearing) and the tab seat;
knee axis along X at (y=30, z=-10). Output: stl/coxa_vNN.stl"""
from build123d import *
import numpy as np
from shapely.geometry import Polygon as SP, Point, box as sbox
from shapely.geometry.polygon import orient
def rnd(g,r): return g.buffer(r,join_style=1).buffer(-2*r,join_style=1).buffer(r,join_style=1)
def pts_of(g): return [tuple(p) for p in list(orient(g,1.0).exterior.coords)[:-1]]
def prism(plane, pts, a0, a1, axis):
    p = extrude(plane.offset(a0) * Polygon(*pts, align=None), amount=a1 - a0)
    bb = p.bounding_box(); lo = {'X':bb.min.X,'Y':bb.min.Y,'Z':bb.min.Z}[axis]
    if lo < a0 - 1e-3: p = Pos(*[(a0-lo) if k==axis else 0 for k in 'XYZ']) * p
    return p
def cylz(x,y,r,z0,z1): return Pos(x,y,z0)*Cylinder(r,z1-z0,align=(Align.CENTER,Align.CENTER,Align.MIN))
def cylx(y,z,r,x0,x1): return Pos(x0,y,z)*Rot(0,90,0)*Cylinder(r,x1-x0,align=(Align.CENTER,Align.CENTER,Align.MIN))
HX, HY = 0.0, -8.05                     # coxa axis
W = 14.25
# ---- flanges: half-round end around the axis, rounded corners ----
RB = 12.4                               # half-round end centered on the axis
plate_g = SP([(-RB, HY), (-W, 14.0), (-W, 40.0), (W, 40.0), (W, 14.0), (RB, HY)]).union(Point(HX, HY).buffer(RB, 96))
plate_g = rnd(plate_g, 2.0)
pz = pts_of(plate_g)
BV = 1.6                                # bevel on the outer edges of the flanges (faceted look)
bev_top = prism(Plane.XZ, [(-W - 5, 25), (W + 5, 25), (W + 5 - (BV + 5), 30), (-W - 5 + (BV + 5), 30)], -50, 50, 'Y')
bev_bot = prism(Plane.XZ, [(-W - 5, -25), (W + 5, -25), (W + 5 - (BV + 5), -30), (-W - 5 + (BV + 5), -30)], -50, 50, 'Y')
def fix_y(p):
    bb = p.bounding_box(); return Pos(0, -50 - bb.min.Y, 0) * p
plates = (prism(Plane.XY, pz, 25, 30, 'Z') & fix_y(bev_top)) + (prism(Plane.XY, pz, -30, -25, 'Z') & fix_y(bev_bot))
# ---- femur servo tab seats (z +-20..25), rear web, side cheek ----
# SER0066 (manufacturer drawing, checked): case bottom -> underside of the tabs = 32; bottom -> top of the shaft = 47.4
import params as _P
X_TAB = 13.0
X_BOT = X_TAB - _P.SER0066['bottom_to_tab']            # servo bottom / tab seat face (horn flush with the femur arm at x=30)
CHEEK_OUT = X_BOT - 5.0               # 5 mm cheek (bearing seat)
tabs = Pos((X_BOT + X_TAB) / 2, 30, 22.5) * Box(X_TAB - X_BOT, 20, 5) + Pos((X_BOT + X_TAB) / 2, 30, -22.5) * Box(X_TAB - X_BOT, 20, 5)
web = Pos((X_BOT + W) / 2, 17.5, 0) * Box(W - X_BOT, 5, 50)
# cheek: faceted profile (YZ) around the femur axis (y=30, z=-10), beveled on the outer side
cg = SP([(15, -25), (40, -25), (40, 10), (37, 21), (30, 25), (23, 21), (15, 8)])
cg = rnd(cg, 1.5)
cheek_in = prism(Plane.YZ, pts_of(cg), CHEEK_OUT + 2.0, -14.25, 'X')
cheek_out = prism(Plane.YZ, pts_of(cg.buffer(-2.0, join_style=2)), CHEEK_OUT, CHEEK_OUT + 2.2, 'X')
cheek = cheek_in + cheek_out
body = plates + tabs + web + cheek
# ---- functional clearances ----
body -= Pos((X_BOT + 60) / 2, 30, 0) * Box(60 - X_BOT, 20.0 + 2*_P.SERVO_CLR, 40.0 + 2*_P.SERVO_CLR)    # femur servo pocket (x > servo bottom)
# clearance for the SER0066 tab ears (they reach z +-27.25, beyond the tab seat)
body -= Pos((X_TAB + 20) / 2, 30, 0) * Box(20 - X_TAB, 23, 60)
# ---- coxa horn interface (upper flange) ----
body -= cylz(HX, HY, 10.5, 27.3, 31)            # 21 mm horn disc, 2.7 deep
body -= cylz(HX, HY, 4.5, 24, 31)               # 9 mm hub
for a in range(4):
    dx, dy = 7 * np.cos(a * np.pi / 2), 7 * np.sin(a * np.pi / 2)
    body -= cylz(HX + dx, HY + dy, 1.0, 24, 31)                 # 2 mm screws
# pivot: M5 screw tapped (4.2 mm) into the 695 bearing, outer boss chamfered at 45 deg
body += Pos(HX, HY, -29.9) * Rot(180, 0, 0) * Cone(8.1, 6.0, 2.1, align=(Align.CENTER, Align.CENTER, Align.MIN))
body -= cylz(HX, HY, _P.PIVOT_TAP_D/2, -33, -24)
# cable slot (horn side of the femur servo): through the tab seat + flange, open toward +X to slide the cable in with the servo
body -= Pos((X_BOT - 0.1 + 16) / 2, 30, 25.5) * Box(16 - X_BOT + 0.1, 5.5, 11.2)
# ---- 695 bearing seat at the bottom of the femur servo: 13.1 mm, 4 deep from the outside, then 7 mm ----
body -= cylx(30, 10, _P.BEARING_SEAT_R, CHEEK_OUT - 1, CHEEK_OUT + _P.BEARING['w']) + cylx(30, 10, 3.5, CHEEK_OUT - 1, X_BOT + 1)
# ---- femur servo tab screws: 3 mm, 10 deep from x=14.25, spacing 49 x 10 ----
for yy in (25, 35):
    for zz in (24.5, -24.5):
        body -= cylx(yy, zz, 1.5, X_TAB - 10, X_TAB + 1)
# ---- complementary triangular cut-outs in the flanges ----
for tri in ([(-10.2, 5.0), (10.2, 5.0), (-11.6, 12.6)], [(11.6, 7.4), (11.6, 12.6), (-8.0, 12.6)]):
    g = SP(tri).buffer(-1.4, join_style=1).buffer(1.4, join_style=1)
    body -= prism(Plane.XY, pts_of(g), 24, 31, 'Z') + prism(Plane.XY, pts_of(g), -31, -24, 'Z')
# ---- decorative triangular recess in the cheek (blind, 2 mm) ----
g = SP([(19.0, -21.0), (36.5, -21.0), (36.5, -6.0)]).buffer(-1.2, join_style=1).buffer(1.2, join_style=1)
body -= prism(Plane.YZ, pts_of(g), CHEEK_OUT - 0.35, CHEEK_OUT + 1.65, 'X')
body = mirror(body, Plane.XY)   # flipped coxa servo: horn at the bottom, pivot at the top
print('volume cm3', round(body.volume / 1000, 1), body.bounding_box())
import params as P, trimesh
export_stl(body, P.part('coxa'), tolerance=0.01, angular_tolerance=0.1)
_m=trimesh.load(P.part('coxa'))
if not _m.is_volume: trimesh.repair.fill_holes(_m); _m.export(P.part('coxa'))
print('coxa:',P.part('coxa'))
