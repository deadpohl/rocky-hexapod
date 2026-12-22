# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Base (body): plate (z 0..5) + 6 hip pockets. The hip servos (DS3218) are flipped: they go in from
below, tabs screwed under the plate, output shaft pointing down; the top of the pocket is closed and holds the 695 bearing.
Closed ring of walls (z 5..33), 20 mm switch bulge in the rear wall, vent slots, cable passages.
The shell sits on the plate (z=5). Output: build/base_core.stl (base.py adds the screen support)."""
from build123d import *
import numpy as np, trimesh
import params as PRM
from shapely.geometry import Polygon as SP, Point, box as sbox
from shapely.ops import unary_union
from shapely.geometry.polygon import orient
src=open('shell_lib.py', encoding='utf-8').read(); ns={}; exec(src,ns)
plan, CX, CY, CH0, T = ns['plan'], ns['CX'], ns['CY'], ns['CH0'], ns['T']
def P(d): return SP([(x+CX,y+CY) for x,y in plan(d,CH0)])
def pts_of(g): return [tuple(p) for p in list(orient(g,1.0).exterior.coords)[:-1]]
def xy_prism(g, z0, z1):
    p = extrude(Plane.XY.offset(z0) * Polygon(*pts_of(g), align=None), amount=z1 - z0)
    bb = p.bounding_box()
    return Pos(0,0,z0-bb.min.Z) * p if bb.min.Z < z0-1e-3 else p
def cylz(x,y,r,z0,z1): return Pos(x,y,z0)*Cylinder(r,z1-z0,align=(Align.CENTER,Align.CENTER,Align.MIN))
# ---------- parameters ----------
PLATE = 5.0
ARM_HW = 13.1              # half width of the arms = half width of the pocket
WALL_T, WALL_Z1, WALL_CLR = 4.6, 33.0, PRM.SHELL_CLR
FR = PRM.POCKET_FRAMES
FR=[dict(b=np.array(f['b']),u=np.array(f['u'])/np.linalg.norm(f['u'])) for f in FR]
def L2W(f,u,v):            # pocket frame -> world (u outward, v to the left)
    n=np.array([-f['u'][1],f['u'][0]]); return f['b']+f['u']*u+n*v
# ---------- plate outline ----------
foot = P(0).buffer(1.0, join_style=1)                       # 1 mm beyond the shell skirt
# ---------- pockets (on the plate, flipped servo) ----------
BOT2TAB = PRM.DS3218['bottom_to_tab']   # case bottom -> underside of the tabs
Z_TAB = 0.0               # the tabs are screwed directly under the plate
Z_CAP0 = Z_TAB + BOT2TAB  # underside of the cap = servo bottom
Z_TOP = Z_CAP0 + 6.5      # 6.5 cap (bearing 4 + 2.5): horn (47.5 from the bottom) flush with the outer face of the coxa's lower flange
U_IN, R_COXA = -41.0, 22.3
def pocket_g(f, grow=0.0):
    g = SP([L2W(f,U_IN-grow,-ARM_HW-grow),L2W(f,30,-ARM_HW-grow),L2W(f,30,ARM_HW+grow),L2W(f,U_IN-grow,ARM_HW+grow)])
    return g.intersection(Point(*f['b']).buffer(R_COXA+grow,96).union(SP([L2W(f,-80,-30),L2W(f,0,-30),L2W(f,0,30),L2W(f,-80,30)])))
arms=[pocket_g(f) for f in FR]
plate_g = unary_union([foot]+arms)
plate_g = plate_g.buffer(12,join_style=1).buffer(-12,join_style=1)   # large fillets between the arms and the body
plate_g = plate_g.buffer(-1.5,join_style=1).buffer(1.5,join_style=1)
body = xy_prism(plate_g, 0, PLATE)
# ---------- closed ring of walls (just inside the skirt) ----------
ring_o = P(T+WALL_CLR); ring = ring_o.difference(ring_o.buffer(-WALL_T, join_style=2))
ring = ring.difference(sbox(CX+90, 44.9, CX+120, 90.3))     # room for the screen support wall
ring = ring.difference(sbox(CX-120, 27.0, CX-90, 107.8))    # room for the switch block
for g in getattr(ring,'geoms',[ring]): body += xy_prism(g, PLATE-0.5, WALL_Z1)
# switch block, 20 mm switch
bx0 = CX-98.6+0.1
blk = Pos(bx0+4.35, CY, (PLATE-0.5+WALL_Z1)/2) * Box(8.7, 80.8, WALL_Z1-PLATE+0.5)
# switch bulge: a 'tombstone' that goes through the skirt and is flush with the outer face of the shell
SW_W, SW_ZC, X_SHELL_OUT = PRM.SWITCH_D/2 + 5.0, 23.0, CX-101.0   # bulge = switch + 5 mm wall
boss_g = sbox(CY-SW_W, PLATE-0.5, CY+SW_W, SW_ZC).union(Point(CY, SW_ZC).buffer(SW_W, 96))
boss = extrude(Plane.YZ.offset(X_SHELL_OUT) * Polygon(*pts_of(boss_g), align=None), amount=bx0 + 1 - X_SHELL_OUT)
bb = boss.bounding_box()
if bb.min.X < X_SHELL_OUT - 1e-3: boss = Pos(X_SHELL_OUT - bb.min.X, 0, 0) * boss
blk += boss
blk -= Pos(X_SHELL_OUT-1, CY, 20.4) * Rot(0,90,0) * Cylinder(PRM.SWITCH_D/2, 15, align=(Align.CENTER,Align.CENTER,Align.MIN))
body += blk
def loc_box(f,u0,u1,v0,v1,z0,z1):
    g=SP([L2W(f,u0,v0),L2W(f,u1,v0),L2W(f,u1,v1),L2W(f,u0,v1)]); return xy_prism(g,z0,z1)
for f in FR:
    bx,by = f['b']
    pk = xy_prism(pocket_g(f), PLATE-0.5, Z_TOP)
    try: pk = fillet(pk.edges().filter_by(Axis.Z), 2.5)
    except Exception as e: pass
    try: pk = chamfer(pk.edges().group_by(Axis.Z)[-1], 1.5)
    except Exception as e: pass
    body += pk
for f in FR:
    bx,by = f['b']
    body -= loc_box(f,-30.55,10.45,-10.2,10.2,-1,Z_CAP0)           # servo case seat (goes through the plate)
    body -= cylz(bx,by,PRM.BEARING_SEAT_R,Z_TOP-PRM.BEARING['w'],Z_TOP+1)                     # 5x13x4 bearing from the top
    body -= cylz(bx,by,3.4,Z_CAP0-1,Z_TOP+1)                       # 6.8 mm passage
    body -= loc_box(f,9.5,24.0,-4.0,4.0,-1,Z_CAP0)                 # full-height cable slot (horn side) to slide the cable in, 8 mm all along
                                                                   # (DS3218 grommet: 7 mm; a narrower bottom part caught the cable)
    for (u,v) in ((-34.0,5),(-34.0,-5),(14.0,5),(14.0,-5)):        # tab screws: 2.5 mm, 10 deep, upward (DS3218 STEP: 14.0 / 34.0 from the axis, 48 apart)
        x,y = L2W(f,u,v); body -= cylz(x,y,PRM.SERVO_PILOT_D/2,Z_TAB-0.1,Z_TAB+10)
# ---------- cable passage: the cable leaves the bottom of the servo (horn side), under the plate;
#            an oblong hole in the plate, at the foot of each pocket on the inner side, brings it into the body ----------
inner_free = P(T+WALL_CLR).buffer(-WALL_T-1.5)              # area inside the ring of walls
CS_L, CS_W = PRM.CABLE_SLOT                                  # long (tangential) x wide (radial)
vents = unary_union([sbox(CX+min(sx*12,sx*52)-2, CY-27-1.6-2, CX+max(sx*12,sx*52)+2, CY+27+1.6+2) for sx in (1,-1)])
for f in FR:
    pk_zone = pocket_g(f).buffer(1.5)
    for u in np.arange(-41 - CS_W/2, -90, -0.5):
        slot = SP([L2W(f,u-CS_W/2,-CS_L/2),L2W(f,u+CS_W/2,-CS_L/2),L2W(f,u+CS_W/2,CS_L/2),L2W(f,u-CS_W/2,CS_L/2)])
        if inner_free.contains(slot.buffer(1.5)) and not slot.intersects(pk_zone) and not slot.intersects(vents): break
    else: raise RuntimeError('cable slot: no room')
    r = min(CS_W, CS_L)/2 - 0.1
    slot = slot.buffer(-r, join_style=1).buffer(r, join_style=1)        # oblong with rounded ends
    body -= xy_prism(slot,-1,PLATE+1)
    print(f'cable slot {CS_L:g} x {CS_W:g} at u = {u}')
# ---------- ventilation: slots in the plate (same style as the roof grille) ----------
_S = PRM.SPLIT
seam_band = sbox(_S['x']-_S['band'], -500, _S['x']+_S['band'], 500).union(sbox(-500, _S['y']-_S['band'], _S['x'], _S['y']+_S['band']))
for k in range(7):
    y = CY + (k-3)*9.0
    for sx in (1,-1):
        g = SP([(CX+sx*12,y-1.6),(CX+sx*52,y-1.6),(CX+sx*52,y+1.6),(CX+sx*12,y+1.6)])
        g = g.difference(seam_band)                                   # no slot under the splice plates of the 3-part base
        for gg in getattr(g,'geoms',[g]):
            if gg.is_empty or gg.bounds[2]-gg.bounds[0] < 10: continue
            gg = gg.buffer(-1.55,join_style=1).buffer(1.55,join_style=1)
            if gg.geom_type != 'Polygon' or gg.area < 20: continue
            body -= xy_prism(gg,-1,PLATE+1)
print('plate + walls volume cm3', round(body.volume/1000,1))
export_stl(body,PRM.b('base_core.stl'), tolerance=0.01, angular_tolerance=0.1)
