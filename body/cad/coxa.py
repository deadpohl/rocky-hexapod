# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Coxa (hip). Frame: vertical hip axis at (0,-8.05); flanges at z +-(25..30) (horn at the bottom, M5 pivot at the top);
knee servo pocket between the cheek (servo bottom, 695 bearing) and the tab seat;
knee axis along X at (y=KNEE_Y, z=-10), KNEE_Y = hip axis + params.COXA_LENGTH (30 until 2026-12-18, now 35). Outputs: stl/coxa_left.stl (SER0066 knee servo), stl/coxa_ds3218_left.stl (DS3218MG
knee servo, for a robot with one servo model), and their _right mirrors."""
from build123d import *
import numpy as np
from shapely.geometry import Polygon as SP, Point, box as sbox
from shapely.geometry.polygon import orient
import params as _P, trimesh
def rnd(g,r): return g.buffer(r,join_style=1).buffer(-2*r,join_style=1).buffer(r,join_style=1)
def pts_of(g): return [tuple(p) for p in list(orient(g,1.0).exterior.coords)[:-1]]
def prism(plane, pts, a0, a1, axis):
    p = extrude(plane.offset(a0) * Polygon(*pts, align=None), amount=a1 - a0)
    bb = p.bounding_box(); lo = {'X':bb.min.X,'Y':bb.min.Y,'Z':bb.min.Z}[axis]
    if lo < a0 - 1e-3: p = Pos(*[(a0-lo) if k==axis else 0 for k in 'XYZ']) * p
    return p
def cylz(x,y,r,z0,z1): return Pos(x,y,z0)*Cylinder(r,z1-z0,align=(Align.CENTER,Align.CENTER,Align.MIN))
def cylx(y,z,r,x0,x1): return Pos(x0,y,z)*Rot(0,90,0)*Cylinder(r,x1-x0,align=(Align.CENTER,Align.CENTER,Align.MIN))
HX, HY = 0.0, _P.COXA_HY                # coxa axis
KY, YE = _P.KNEE_Y, _P.COXA_END          # knee axis, far end of the flanges (y)
W = 13.0                                # flange half width = tab seat plane (X_TAB below): the +x face of the coxa (flange
                                        # edges, web edge, tab seats) is ONE plane, the face it lies on to be printed
# ---- flanges: half-round end around the axis, rounded corners ----
RB = W                                  # half-round end centered on the axis, tangent to the straight edges (no taper)
plate_g = SP([(-RB, HY), (-W, 14.0), (-W, YE), (W, YE), (W, 14.0), (RB, HY)]).union(Point(HX, HY).buffer(RB, 96))
plate_g = rnd(plate_g, 2.0)
pz = pts_of(plate_g)
BV = 1.6                                # bevel on the outer edges of the flanges (faceted look)
bev_top = prism(Plane.XZ, [(-W - 5, 25), (W + 5, 25), (W + 5 - (BV + 5), 30), (-W - 5 + (BV + 5), 30)], -50, 50, 'Y')
bev_bot = prism(Plane.XZ, [(-W - 5, -25), (W + 5, -25), (W + 5 - (BV + 5), -30), (-W - 5 + (BV + 5), -30)], -50, 50, 'Y')
def fix_y(p):
    bb = p.bounding_box(); return Pos(0, -50 - bb.min.Y, 0) * p
plates = (prism(Plane.XY, pz, 25, 30, 'Z') & fix_y(bev_top)) + (prism(Plane.XY, pz, -30, -25, 'Z') & fix_y(bev_bot))
# The knee servo comes in two versions of the part, same outside, same femur:
#   coxa         : SER0066 (manufacturer drawing, checked): case bottom -> underside of the tabs = 32; bottom -> top of
#                  the shaft = 47.4. Tab seat at x=13, in the plane of the flange edges.
#   coxa_ds3218  : DS3218MG, for a robot with one servo model only: bottom -> tabs 27.5, bottom -> top of the horn
#                  47.5 (20 above the tabs, like the ankle in femur.py): tab seat at x=10, so the horn top stays at x=30,
#                  flush with the femur arm. The cheek's outer face stays where the femur expects it (thicker cheek,
#                  6.5 like the femur's bearing wall).
CHEEK_OUT = 13.0 - _P.SER0066['bottom_to_tab'] - 5.0   # outer face of the cheek (bearing side), the same for both
def build(knee):
    if knee == 'SER0066':
        X_TAB = 13.0
        X_BOT = X_TAB - _P.SER0066['bottom_to_tab']    # servo bottom / tab seat face (horn flush with the femur arm at x=30)
        TAB_Z = 24.5                                   # tab screws 49 x 10 (drawing: not given, to check)
    else:
        X_TAB = 30.0 - (_P.DS3218['bottom_to_horn_top'] - _P.DS3218['bottom_to_tab'])
        X_BOT = X_TAB - _P.DS3218['bottom_to_tab']
        TAB_Z = 24.0                                   # DS3218 (STEP): holes 14.0 / 34.0 from the axis, 48 x 10
    # ---- femur servo tab seats (z +-20..25), rear web, side cheek ----
    tabs = Pos((X_BOT + X_TAB) / 2, KY, 22.5) * Box(X_TAB - X_BOT, 20, 5) + Pos((X_BOT + X_TAB) / 2, KY, -22.5) * Box(X_TAB - X_BOT, 20, 5)
    web = Pos((X_BOT + W) / 2, KY - 12.5, 0) * Box(W - X_BOT, 5, 50)
    # cheek: back wall of the servo pocket (YZ profile), beveled on the outer side
    cg = SP([(KY - 15, -25), (YE, -25), (YE, 25), (KY - 15, 25)])         # plain rectangle: it is the roof when the coxa is printed
    cg = rnd(cg, 1.5)
    # outer edge: a 45 deg chamfer, the profile shrunk by 2 mm, grown at 45 deg, cut to the full profile
    cheek_full = prism(Plane.YZ, pts_of(cg), CHEEK_OUT, -14.25, 'X')
    grow = extrude(Plane.YZ.offset(CHEEK_OUT) * Polygon(*pts_of(cg.buffer(-2.0, join_style=2)), align=None), amount=-14.25 - CHEEK_OUT, taper=-45)
    bb = grow.bounding_box()
    if bb.min.X < CHEEK_OUT - 1e-3: grow = Pos(CHEEK_OUT - bb.min.X, 0, 0) * grow
    cheek = cheek_full & grow
    body = plates + tabs + web + cheek
    # (DS3218 version: the tab seats are ceilings 3 mm under the bed when the coxa is printed on its +x face. A 1.6 mm
    # lip past the end of the servo was meant to close them as bridges, but it sat 0.4 mm away from everything: a loose
    # bar in the slicer. Removed 2026-12-18, the coxa printed fine without it)
    # ---- functional clearances ----
    body -= Pos((X_BOT + 60) / 2, KY, 0) * Box(60 - X_BOT, 20.0 + 2*_P.SERVO_CLR, 40.0 + 2*_P.SERVO_CLR)    # femur servo pocket (x > servo bottom)
    # clearance for the tab ears (SER0066: z +-27.25, DS3218: +-27.5, beyond the tab seat). Under the flange plane (DS3218),
    # only where the ears go: the outer 2.2 mm of the flanges stay, down to the bed
    if X_TAB < W - 0.5: body -= Pos((X_TAB + 20) / 2, KY, 0) * Box(20 - X_TAB, 20.8, 2 * 27.8)
    else: body -= Pos((X_TAB + 20) / 2, KY, 0) * Box(20 - X_TAB, 23, 60)
    # ---- coxa horn interface (upper flange) ----
    body -= cylz(HX, HY, 10.5, 27.3, 31)            # 21 mm horn disc, 2.7 deep
    body -= cylz(HX, HY, 4.5, 24, 31)               # 9 mm hub
    for a in range(4):
        dx, dy = 7 * np.cos(a * np.pi / 2), 7 * np.sin(a * np.pi / 2)
        body -= cylz(HX + dx, HY + dy, 1.0, 24, 31)                 # 2 mm screws
    # entry slot (2026-12-18): from the hub out through the round end of the flange, so the coxa slides onto the servo
    # spline without spreading the jaws; the horn goes on from the outside afterwards. It takes the screw hole on that
    # side: 3 horn screws left
    body -= Pos(HX, HY - (_P.COXA_SLOT['len']) / 2, 27.5) * Box(_P.COXA_SLOT['w'], _P.COXA_SLOT['len'], 7.2)
    # pivot: M5 screw tapped (4.2 mm) into the 695 bearing, outer boss chamfered at 45 deg
    body += Pos(HX, HY, -29.9) * Rot(180, 0, 0) * Cone(8.1, 6.0, 2.1, align=(Align.CENTER, Align.CENTER, Align.MIN))
    # inner shim like the femur and tibia: the flange stands 1 mm above the bearing in the base, this 0.8 mm cone (10 to 8 mm)
    # takes the place of a washer and bears on the inner race only
    body += Pos(HX, HY, -25.1) * Cone(5.0, 4.0, 0.9, align=(Align.CENTER, Align.CENTER, Align.MIN))
    body -= cylz(HX, HY, _P.PIVOT_TAP_D/2, -33, -24)
    # cable slot (axis side of the femur servo): a notch cut into the end edge of the flange and the tab seat (through z 19.9
    # to 31.1), 5 mm wide, running from the end of the coxa (YE) 14 mm toward the hip axis. It sits where the grommet is
    # (3.5 to 8 mm above the case bottom, 7 mm wide, on both servos), so the cable is laid in sideways once the servo is in.
    # The plate stays in one piece
    body -= Pos(X_BOT + 6.0, (KY - 4.0 + YE + 1.0) / 2, 25.5) * Box(5.0, YE + 1.0 - (KY - 4.0), 11.2)
    # ---- 695 bearing seat at the bottom of the femur servo: 13.1 mm, 4 deep from the outside, then 7 mm ----
    body -= cylx(KY, 10, _P.BEARING_SEAT_R, CHEEK_OUT - 1, CHEEK_OUT + _P.BEARING['w']) + cylx(KY, 10, 3.5, CHEEK_OUT - 1, X_BOT + 1)
    # ---- femur servo tab screws: 3 mm, 10 deep from the tab seat ----
    for yy in (KY - 5, KY + 5):
        for zz in (TAB_Z, -TAB_Z):
            body -= cylx(yy, zz, 1.5, X_TAB - 10, X_TAB + 1)
    # ---- clip of the cosmetic cap (leg_gloves.py): a 45 deg V groove along both side edges of the pivot flange (built
    # z < 0 here, mirrored to the top below). On the +x edge it is a channel in the bed face, on the -x edge in the top face
    C = _P.COXA_CLIP; zc, dp, e = -C['z'], C['depth'], 0.6
    for s in (1, -1):
        v = [(s * (W - dp), zc), (s * (W + e), zc - dp - e), (s * (W + e), zc + dp + e)]
        g = extrude(Plane.XZ * Polygon(*v, align=None), amount=C['y1'] - C['y0'] + 2.0)
        bb = g.bounding_box(); body -= Pos(0, C['y0'] - 1.0 - bb.min.Y, 0) * g
    # (the flanges are solid: triangular cut-outs between the hip axis and the rear web used to leave only two thin
    # diagonal struts to carry the leg load, the weakest spot of the coxa)
    return mirror(body, Plane.XY)   # flipped coxa servo: horn at the bottom, pivot at the top

for name, knee in (('coxa', 'SER0066'), ('coxa_ds3218', 'DS3218')):
    body = build(knee)
    print(name, 'volume cm3', round(body.volume / 1000, 1), body.bounding_box())
    export_stl(body, _P.part(name), tolerance=0.01, angular_tolerance=0.1)
    _m = trimesh.load(_P.part(name))
    if not _m.is_volume: trimesh.repair.fill_holes(_m); _m.export(_P.part(name))
    print(name + ':', _P.part(name))
    _P.export_right(name, [-1, 1, 1])   # right legs: mirror across the leg plane (x=0)
