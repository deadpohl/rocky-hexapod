# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Blade tibia + TPU cap. Frame: ankle axis = origin, rotation axis // Y, Z up, foot toward -Z.
Fork (horn on the -Y side, M5 pivot on the +Y side), tapered blade with complementary triangular cut-outs,
20 mm half-cylinder foot (the pressure sensor wraps around it), TPU cap screwed on the side (M3).
Outputs: stl/tibia_vNN.stl, stl/cap_tpu_vNN.stl"""
from build123d import *
import numpy as np
from shapely.geometry import Polygon as SPoly, LineString
import params as P
if not 140 <= P.TIBIA_LENGTH <= 200: print('WARNING: TIBIA_LENGTH outside the tested range (145-195 mm), check the cut-outs')

# ---------- parameters ----------
ARM_T, GAP = 5.0, 50.0
OUT = GAP/2 + ARM_T                 # 30
NOTCH_Z = -43.0                     # bottom of the fork
HORN_R = 7.0
# Y half thickness of the blade: tip -> top (convex curve), then flaring toward the fork
Y_TIP, Y_TOP, Z_TIP, Z_TOP, POW = 10.0, 22.0, -P.TIBIA_LENGTH, -60.0, 1.5   # length set in params.py
Z_FLARE_END = -45.0
# XZ outline with a fillet radius per vertex: (x, z, r)
OUTLINE = [(-60,Z_TIP,1.5),(-64,-24,18),(-38,12,14),(15,15,12),(15,-16,12),(-27,-16,14),(-40,Z_TIP,1.5)]
MARGIN, STRUT, HOLE_R = 4.5, 5.0, 1.5   # cut-outs: minimum edge, diagonal strut, corner fillet
HOLE_Z = (-60.0, Z_TIP + 31.0)

def yh(z):
    if z <= Z_TOP:  return Y_TIP + (Y_TOP-Y_TIP)*((z-Z_TIP)/(Z_TOP-Z_TIP))**POW
    if z >= Z_FLARE_END: return OUT
    return Y_TOP + (OUT-Y_TOP)*(z-Z_TOP)/(Z_FLARE_END-Z_TOP)

def rounded(pts, n=14):
    out=[]; N=len(pts)
    for i,(x,z,r) in enumerate(pts):
        p=np.array([x,z],float); a=np.array(pts[i-1][:2],float)-p; b=np.array(pts[(i+1)%N][:2],float)-p
        la,lb=np.linalg.norm(a),np.linalg.norm(b); a/=la; b/=lb
        th=np.arccos(np.clip(a@b,-1,1)); d=r/np.tan(th/2); d=min(d,la*0.49,lb*0.49); r_=d*np.tan(th/2)
        t1,t2=p+a*d,p+b*d; bis=(a+b); bis/=np.linalg.norm(bis); c=p+bis*(r_/np.sin(th/2))
        a1=np.arctan2(*(t1-c)[::-1]); a2=np.arctan2(*(t2-c)[::-1])
        da=(a2-a1+np.pi)%(2*np.pi)-np.pi
        out+= [tuple(c+r_*np.array([np.cos(a1+da*k/n),np.sin(a1+da*k/n)])) for k in range(n+1)]
    return out

def edge_x(z):
    (xl0,zl0,_),(xl1,zl1,_)=OUTLINE[0],OUTLINE[1]; (xr0,zr0,_),(xr1,zr1,_)=OUTLINE[6],OUTLINE[5]
    return xl0+(z-zl0)/(zl1-zl0)*(xl1-xl0), xr0+(z-zr0)/(zr1-zr0)*(xr1-xr0)

def prism_xz(pts, half):
    with BuildPart() as b:
        with BuildSketch(Plane.XZ): Polygon(*pts, align=None)
        extrude(amount=half, both=True)
    return b.part
def prism_yz(pts, half=100):
    with BuildPart() as b:
        with BuildSketch(Plane.YZ): Polygon(*pts, align=None)
        extrude(amount=half, both=True)
    return b.part

# XZ outline: the bottom is replaced by a hull tangent to the foot's half cylinder (no step at the joint)
FOOT_X, FOOT_R = -50.0, 10.0          # x center of the foot and radius seen from the front
_sil = SPoly(rounded(OUTLINE)); _zc = Z_TIP + FOOT_R
from shapely.geometry import Point as _Pt, box as _box
_band = _sil.intersection(_box(-200, _zc, 200, _zc + 40)).union(_Pt(FOOT_X, _zc).buffer(FOOT_R, 128)).convex_hull
_sil = _sil.intersection(_box(-200, _zc + 39, 200, 200)).union(_band).buffer(0.01).buffer(-0.01)
body = prism_xz(list(_sil.exterior.coords)[:-1], OUT+1)
zs = list(np.linspace(Z_TIP-5, Z_FLARE_END, 40))
right=[(yh(max(z,Z_TIP)),z) for z in zs]+[(OUT,40)]
prof = [(-y,z) for y,z in right] + [(y,z) for y,z in reversed(right)]
body = body & prism_yz(prof)
g=GAP/2
body = body - prism_yz([(-g,40),(-g,NOTCH_Z+4),(-g+4,NOTCH_Z),(g-4,NOTCH_Z),(g,NOTCH_Z+4),(g,40)])

# two complementary cut-outs: the usable trapezoid split by a diagonal strut -> 2 triangles
zt,zb=HOLE_Z; xl_t,xr_t=edge_x(zt); xl_b,xr_b=edge_x(zb)
TL,TR,BL,BR=(xl_t+MARGIN,zt),(xr_t-MARGIN,zt),(xl_b+MARGIN,zb),(xr_b-MARGIN,zb)
trap=SPoly([TL,TR,BR,BL])
d=np.array(BL)-np.array(TR); d/=np.linalg.norm(d)
strip=LineString([tuple(np.array(TR)-d*20),tuple(np.array(BL)+d*20)]).buffer(STRUT/2,cap_style=2)
print("TL,TR,BL,BR",TL,TR,BL,BR)
res=trap.difference(strip); print(res.geom_type)
for piece in getattr(res,"geoms",[res]):
    piece=piece.buffer(-HOLE_R).buffer(HOLE_R)
    body = body - prism_xz(list(piece.exterior.coords)[:-1], 60)

# side cut-out: triangle (point down) through along X, seen from the side
ZT2, ZA2, M2 = -68.0, Z_TIP + 47.0, 8.0
hw = yh(ZT2)-M2
tri = SPoly([(-hw,ZT2),(hw,ZT2),(0,ZA2)]).buffer(-HOLE_R).buffer(HOLE_R)
body = body - prism_yz(list(tri.exterior.coords)[:-1], 80)

# rounded foot: half circle in the leg plane (XZ) and across the thickness (YZ)
zc1 = Z_TIP+FOOT_R
m1 = Pos(0,0,(zc1+60)/2)*Box(300,300,60-zc1) + Pos(FOOT_X,0,zc1)*Rot(X=90)*Cylinder(FOOT_R,300)
zc2 = Z_TIP+Y_TIP
m2 = Pos(0,0,(zc2+60)/2)*Box(300,300,60-zc2) + Pos(0,0,zc2)*Rot(Y=90)*Cylinder(Y_TIP,300)
# HALF-CYLINDER foot (axis // Y): already in the outline, tangent to the sides

# servo interface
def cyl(dm,y0,y1,x=0,z=0): return Pos(x,(y0+y1)/2,z)*Rot(X=90)*Cylinder(dm/2,abs(y1-y0))
# -Y side: horn (21 mm counterbore, 9 mm hub, 4 x 2 mm screws)
body = body - cyl(21,-OUT-0.01,-OUT+2.5) - cyl(9,-OUT-0.01,-GAP/2+0.01)
for dx,dz in [(HORN_R,0),(-HORN_R,0),(0,HORN_R),(0,-HORN_R)]:
    body = body - cyl(2.0,-OUT+2.5-0.01,-GAP/2+0.01,dx,dz)
# +Y side: pivot = M5 screw (tapped 4.2 mm); chamfered outer boss + 2.5 mm inner spacer
body = body + Pos(0,OUT-0.1,0)*Rot(X=-90)*Cone(8.0,6.0,2.1,align=(Align.CENTER,Align.CENTER,Align.MIN))
body = body + Pos(0,GAP/2+0.1,0)*Rot(X=90)*Cone(5.0,3.5,2.6,align=(Align.CENTER,Align.CENTER,Align.MIN))
body = body - cyl(P.PIVOT_TAP_D,GAP/2-4,OUT+4)
bb=body.bounding_box()
print('volume cm3',round(body.volume/1000,1),'bbox',bb.min,bb.max,'valid',body.is_valid)
# ---------- side screw of the TPU cap (pilot hole in the tibia, +Y side) ----------
H_CAP = P.CAP['height']
Z_SCREW = Z_TIP + H_CAP - P.CAP['screw_from_top']
body -= Pos(FOOT_X, 0, Z_SCREW) * Rot(X=-90) * Cylinder(P.SERVO_PILOT_D/2, 40, align=(Align.CENTER,Align.CENTER,Align.MIN))   # 2.5 mm for an M3 screw
export_stl(body,P.part('tibia'))
print('tibia:',P.part('tibia'))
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
hole=trimesh.creation.cylinder(radius=1.65,height=40); hole.apply_transform(trimesh.transformations.rotation_matrix(np.pi/2,[1,0,0])); hole.apply_translation([FOOT_X,20,Z_SCREW])
cap=trimesh.boolean.difference([cap,hole],engine='manifold')
cap.export(P.part('cap_tpu')); print('cap', cap.is_volume, round(cap.volume/1000,2),'cm3', cap.bounds.round(1).tolist())
