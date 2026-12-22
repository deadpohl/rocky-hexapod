# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Femur outlines (shapely, no CAD kernel), shared by femur.py and leg_gloves.py.
Frame: knee pivot = X axis at (y=Y_P, z=0); ankle axis = X axis at (y=Y_T, z=0)."""
import numpy as np
from shapely.geometry import Polygon as SP, Point, box as sbox
import params as _P
def rnd(g,r):  # rounds every corner (convex and concave)
    return g.buffer(r,join_style=1).buffer(-2*r,join_style=1).buffer(r,join_style=1)
# ---------- parameters ----------
Y_P       = 18.5                    # femur pivot
Y_T       = Y_P - _P.FEMUR_LENGTH   # tibia axis (axis distance set in params.py)
H         = 14.25                   # half height (z) at the servo
ARM_X0, ARM_X1 = 25.0, 30.0         # fork arms (5 thick)
TOP_TO_TAB = _P.DS3218['bottom_to_tab']   # case bottom -> underside of the tabs (DS3218)
X_TAB     = 10.0                    # tab seat face: puts the horn top (X_TOP + 47.5) at x=30, the outer face of the tibia's
                                    # horn arm, so the tibia is centered on the femur (x=0): the leg is planar
X_TOP     = X_TAB - TOP_TO_TAB      # inner face of the wall = servo bottom (bearing)
WALL      = 6.5                     # bearing wall: puts the bearing face 1 mm from the tibia's pivot arm, like the knee and
                                    # the hip, so all 18 pivot screws are M5 x 12
SERVO_L, SERVO_W = 40.0 + 2*_P.SERVO_CLR + 0.2, 20.0 + 2*_P.SERVO_CLR   # pocket (SERVO_CLR per side, +0.2 lengthwise)
SPLINE_OFF = 10.05                    # shaft 9.7 mm from the case center, on the -Y side
TAB_SPACING, TAB_PAIR = 48.0, 10.0   # DS3218 (STEP): holes 14.0 and 34.0 from the axis, 48 apart, 10 across
Y_SC      = Y_T + SPLINE_OFF        # servo case center
Y_TABS    = Y_T + 10.0              # center of the tab holes: 10 mm from the axis, not SPLINE_OFF
Y_BOX0, Y_BOX1 = Y_SC - 27.5, Y_SC + 30.5    # servo block (with tab seats)
U_BOTTOM  = -25.0                   # bottom of the U between the arms (coxa clearance: >= 43.5 from the pivot)
SWEEP_R   = 12.0                    # arms flowing into the block (outer corners rounded, top view)
END_R     = 9.0                     # far corner of the block, bearing side (top view)
R_FAR     = 6.0                     # far corners of the block (side view; the tab holes are at |z| <= 6.5)
DROP      = (U_BOTTOM + 13.0, 7.0, Y_P - 17.0, 3.0)   # arm window: y and radius of the round end, y and radius of the point

# ---------- top view outline (XY) ----------
xb0, xb1 = X_TOP - WALL, X_TAB
top = [(-ARM_X1, Y_P + 12), (-ARM_X1, U_BOTTOM + 4), (xb0, Y_BOX1 - 2), (xb0, Y_BOX0 + 3), (xb0 + 4, Y_BOX0),
       (xb1, Y_BOX0), (xb1, Y_BOX1 - 2), (ARM_X1, U_BOTTOM + 4), (ARM_X1, Y_P + 12),
       (ARM_X0, Y_P + 12), (ARM_X0, U_BOTTOM + 7), (ARM_X0 - 6, U_BOTTOM), (-ARM_X0 + 6, U_BOTTOM),
       (-ARM_X0, U_BOTTOM + 7), (-ARM_X0, Y_P + 12)]
# organic look (like the tibia): the arms flow into the block in wide curves (a wishbone) and the far corner on the
# bearing side is round; the inside of the fork (coxa clearance) stays exact
_u_inside = SP([(-ARM_X0, Y_P + 40), (-ARM_X0, U_BOTTOM + 7), (-ARM_X0 + 6, U_BOTTOM), (ARM_X0 - 6, U_BOTTOM),
                (ARM_X0, U_BOTTOM + 7), (ARM_X0, Y_P + 40)])
_top = SP(top).buffer(SWEEP_R, 64).buffer(-SWEEP_R, 64)        # closing: the hollow outer corners get round
_corner = sbox(xb0, Y_BOX0, xb0 + END_R, Y_BOX0 + END_R).difference(Point(xb0 + END_R, Y_BOX0 + END_R).buffer(END_R, 64))
_top = SP(top).union(_top).difference(_u_inside).difference(_corner)
# the tab seat stays flat and square to the end of the block (the outer tab hole is 2 mm from the end, the tab overhangs it)
TOP_G = rnd(_top, 1.6).union(sbox(xb1 - 4, Y_BOX0, xb1, Y_BOX0 + 4)).simplify(0.05)
# ---------- side profile (YZ): blade tapering toward the pivot, rounded pointed end ----------
HP = H                                      # half height at the pivot: the arms keep the same height to the end (a taper
                                            # is a shallow slope that prints as visible steps)
R_END = H                                   # rounded end centered on the pivot, tangent to the arm edges
side_g = SP([(Y_P, HP), (Y_P - 12, HP), (U_BOTTOM - 2, H), (Y_BOX0, H), (Y_BOX0, -H),
        (U_BOTTOM - 2, -H), (Y_P - 12, -HP), (Y_P, -HP)]).union(Point(Y_P, 0).buffer(R_END, 64))
side_g = rnd(side_g, 4.0)
for _zs in (1, -1):                         # far end of the block: round corners in the side view too
    _zc = _zs * (H - R_FAR)
    _box = sbox(Y_BOX0 - 1, min(_zc, _zs * (H + 1)), Y_BOX0 + R_FAR, max(_zc, _zs * (H + 1)))
    side_g = side_g.difference(_box.difference(Point(Y_BOX0 + R_FAR, _zc).buffer(R_FAR, 64)))
SIDE_G = side_g.simplify(0.05)
DROP_G = Point(DROP[0], 0).buffer(DROP[1], 64).union(Point(DROP[2], 0).buffer(DROP[3], 64)).convex_hull   # (y, z)
