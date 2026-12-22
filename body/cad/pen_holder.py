# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Pen holder: Rocky becomes a pen plotter (Fabien, 2026-11-22). Feet on the ground, body crouched close to the
sheet, he draws by moving his body. The pen stands just in front of the front face, on his right of the screen,
held LOW (it only sticks out a few cm under the holder: no lever, no wobble); its upper part goes up along the
face, out of the camera's view (too far to the side). The holder itself stays under the level of the plate.

- pen_mount: a flange screwed under the front of the plate (2 x M3 through holes you drill using the flange as a
  template; the lip against the front edge of the plate places it), and in front of the plate, a square guide, open
  at the top and the bottom, with a slot in its front wall (open at the top) and a hook under it;
- pen_carriage: a short block sliding in the guide. The pen goes through it and two M3 screws (from the front,
  through the slot, nuts slid in from the side) press it into a 90 deg V: any pen up to PEN['d_max'], always on
  the same line. Its ear goes out through the slot and rests on the bottom of the slot (down stop); a rubber band
  from the ear down to the hook pulls it down. When the pen touches the paper and the body goes lower, the carriage
  rises against the band (the pressure), PEN['travel'] at most (no up stop: the software never asks for more).

The pen is lifted by raising the body (no servo). Frame: the body frame of the other parts (params.py), plate
underside at z = 0. Assemble: carriage into the guide from the top (ear in the slot), screws through the slot,
pen through the carriage from above, then screw the mount under the plate.
Outputs: stl/pen_mount.stl, stl/pen_carriage.stl (assembly frame), stl/print/*_print.stl."""
from build123d import *
import numpy as np
import params as PRM

PEN = PRM.PEN
D_MAX, Y_PEN, TRAVEL, GUIDE, CLR = PEN['d_max'], PEN['y'], PEN['travel'], PEN['guide'], PEN['clr']
PLATE_FRONT = 102.0          # front edge of the base plate (shell flat at 101 + the 1 mm skirt margin, base_core)
WALL = 3.0                   # guide walls
CAR_X, CAR_Y = 30.0, 22.0    # carriage section: depth (forward) x width
BORE = D_MAX + 1.0           # side of the V bore (a square turned 45 deg): any pen up to d_max sits in its back corner
G_X0 = PLATE_FRONT + 0.3     # back face of the guide, just in front of the plate edge
GB_X, GB_Y = CAR_X + 2 * CLR, CAR_Y + 2 * CLR            # guide bore
G_X1 = G_X0 + 2 * WALL + GB_X                            # front face of the guide
X_B = G_X0 + WALL + GB_X / 2                             # bore (and carriage) center
Z_TOP, Z_BOT = 0.0, -GUIDE                               # guide: under the level of the plate (camera)
SLOT_W, SLOT_BAR = 7.0, 3.0                              # front slot (screw heads, ear), bar at its bottom
Z_SLOT_BOT = Z_BOT + SLOT_BAR
EAR_H, EAR_OUT = 5.0, 6.0                                # ear: height, how far it sticks out of the guide
CAR_H = GUIDE - SLOT_BAR - TRAVEL                        # carriage height: its top reaches the guide top at full travel
SCREW_D, NUT_AF, NUT_T = 3.4, 5.5 + 0.4, 2.4 + 0.4
HOOK_DROP = 12.0                                         # the band hook hangs this far under the guide
FL_T, FL_X0 = 4.0, 70.0                                  # flange under the plate: thickness, back end
HOLES_X = (76.0, 88.0)       # 2 x 2 M3 holes (the nuts stay clear of the base's wall ring, x 94 inside)
HOLES_Y = (-31.0, -19.0)     # plate solid and nothing above it there (further right: the cable slot of the front leg)
FL_Y1 = -12.0                # the flange goes this far toward the axis (room around the holes)
FL_Y0 = -40.0                # ... and no further to the right: the case of the front hip servo hangs under the plate
BORE_BACK = 3.0              # wall behind the V: the pen as close to the face as possible (camera)


XV = X_B - CAR_X / 2 + BORE_BACK + BORE / np.sqrt(2)     # center of the V bore (moved back in the carriage)


def box(x0, x1, y0, y1, z0, z1):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)


def cyl_z(x, y, r, z0, z1):
    return Pos(x, y, z0) * Cylinder(r, z1 - z0, align=(Align.CENTER, Align.CENTER, Align.MIN))


def cyl_x(y, z, r, x0, x1):
    return Pos(x0, y, z) * Rot(0, 90, 0) * Cylinder(r, x1 - x0, align=(Align.CENTER, Align.CENTER, Align.MIN))


def screw_heights(z_car_bot):
    """Heights of the two clamp screws on a carriage whose bottom is at z_car_bot (above the ear)."""
    top = z_car_bot + CAR_H
    return top - 4.0, top - 4.0 - 7.5


def mount():
    y0, y1 = Y_PEN - GB_Y / 2 - WALL, Y_PEN + GB_Y / 2 + WALL
    g = box(G_X0, G_X1, y0, y1, Z_BOT, Z_TOP)
    g -= box(X_B - GB_X / 2, X_B + GB_X / 2, Y_PEN - GB_Y / 2, Y_PEN + GB_Y / 2, Z_BOT - 1, Z_TOP + 1)
    g -= box(G_X1 - WALL - 1, G_X1 + 1, Y_PEN - SLOT_W / 2, Y_PEN + SLOT_W / 2, Z_SLOT_BOT, Z_TOP + 1)
    g += box(G_X0, G_X0 + 2.0, max(y0, FL_Y0), y1, Z_TOP - 0.01, 4.0)     # lip against the (straight) front edge
    fl = box(FL_X0, G_X0 + 0.01, max(y0, FL_Y0), max(y1, FL_Y1), -FL_T, 0.0)   # flange under the plate
    for x in HOLES_X:
        for y in HOLES_Y:
            fl -= cyl_z(x, y, SCREW_D / 2, -FL_T - 1, 1)
    # gusset under the flange, against the back of the guide (stiff against the pull of the pen)
    gus = box(G_X0 - 14.0, G_X0 + 0.01, y0, y1, -FL_T - 14.0, -FL_T + 0.01)
    gus -= Pos(G_X0 - 14.0, Y_PEN, -FL_T - 14.0) * Rot(0, 45, 0) * Box(14.0 * np.sqrt(2), y1 - y0 + 2, 14.0 * np.sqrt(2))
    m = g + fl + gus
    # hook for the band, under the front wall: a bar, then a lip so the band stays on it
    m += box(G_X1 - WALL, G_X1, Y_PEN - 4.0, Y_PEN + 4.0, Z_BOT - HOOK_DROP, Z_BOT + 0.01)
    m += box(G_X1 - WALL, G_X1 + 4.0, Y_PEN - 4.0, Y_PEN + 4.0, Z_BOT - HOOK_DROP, Z_BOT - HOOK_DROP + 2.5)
    return m


def carriage():
    zb, zt = Z_SLOT_BOT, Z_SLOT_BOT + CAR_H                 # at rest: the ear on the bottom of the slot
    t = box(X_B - CAR_X / 2, X_B + CAR_X / 2, Y_PEN - CAR_Y / 2, Y_PEN + CAR_Y / 2, zb, zt)
    ear_x1 = G_X1 + EAR_OUT
    t += box(X_B + CAR_X / 2 - 0.01, ear_x1, Y_PEN - SLOT_W / 2 + 0.4, Y_PEN + SLOT_W / 2 - 0.4, zb, zb + EAR_H)
    t -= box(ear_x1 - 3.0, ear_x1 - 1.0, Y_PEN - SLOT_W, Y_PEN + SLOT_W, zb + EAR_H - 1.2, zb + EAR_H + 1)   # groove
    t -= Pos(XV, Y_PEN, (zb + zt) / 2) * Rot(0, 0, 45) * Box(BORE, BORE, CAR_H + 2)
    apex = XV + BORE / np.sqrt(2)                           # bore corner on the screw side (front)
    nx = (apex + X_B + CAR_X / 2) / 2                       # nut slot between the bore and the front face
    for z in screw_heights(zb):
        t -= cyl_x(Y_PEN, z, SCREW_D / 2, apex - 1, X_B + CAR_X / 2 + 1)
        t -= box(nx - NUT_T / 2, nx + NUT_T / 2, Y_PEN - NUT_AF / 2 - 0.4, Y_PEN + CAR_Y, z - NUT_AF / 2, z + NUT_AF / 2)
    return t


def pen_axis(d):
    """(x, y) of the axis of a pen of diameter d, body frame: pressed into the back corner of the V."""
    return PRM.CX + XV - BORE / np.sqrt(2) + d / 2 * np.sqrt(2), PRM.CY + Y_PEN


if __name__ == '__main__':
    place = Pos(PRM.CX, PRM.CY, 0)
    m, c = place * mount(), place * carriage()
    for name, part in (('pen_mount', m), ('pen_carriage', c)):
        export_stl(part, PRM.part(name), tolerance=0.01, angular_tolerance=0.1)
        bb = part.bounding_box()
        print(f'{name}: {bb.size.X:.1f} x {bb.size.Y:.1f} x {bb.size.Z:.1f} mm, {part.volume / 1000:.1f} cm3')
    print(f'guide z {Z_TOP:.0f}..{Z_BOT:.0f}, carriage bottom at rest z {Z_SLOT_BOT:.0f} (under the plate), '
          f'height {CAR_H:.0f}')
    for d in (8.0, 11.0):
        x, y = pen_axis(d)
        print(f'pen {d:g} mm: axis {x - PRM.CX:.1f} mm forward, {y - PRM.CY:+.1f} mm to the left of the body center')
