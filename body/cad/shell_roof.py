# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Shell: skirt (z<44) + faceted roof, raised front as a visor in the plane of the screen.
Roof = convex hull of spheres placed on rings (base hexagon -> 12-gon -> hexagon turned by 30 deg):
flat facets, rounded edges (sphere radius). Cavity = the same body eroded by T. Vent grille on the top plateau.
Depends on shell_lib.py and shell_skirt.py (skirt). Writes build/shell_roof.npz."""
import numpy as np, trimesh
from scipy.spatial import ConvexHull, HalfspaceIntersection
from shapely.geometry import Polygon as SP, LineString, box
import manifold3d
from params import b
src=open('shell_lib.py', encoding='utf-8').read(); ns={}; exec(src,ns)
plan,stretch=ns['plan'],ns['stretch']
CX,CY,T,E=ns['CX'],ns['CY'],ns['T'],ns['ELONG_Y']
Z_DOME0,Z_TOP,CH0=ns['Z_DOME0'],ns['Z_TOP'],ns['CH0']
A_FLAT,OFF_DIAG,NX,NY=ns['A_FLAT'],ns['OFF_DIAG'],ns['NX'],ns['NY']
# ---- roof parameters ----
RING_R = 4.0                                     # fillet at the skirt / roof joint
B_Z, B_INSET, B_CHAMF, B_R = 62.0, 6.0, 26.0, 7.0    # middle ring (12 facets) + edge radius
C_RX, C_RY, C_R = 86.0, 88.0, 9.0                    # top plateau (hexagon turned by 30 deg) + edge radius
RIDGE_DROP, RIDGE_UP, RIDGE_L = 14.0, 10.0, 38.0       # roof not flat: central ridge along Y, sloped sides
# ---- vent grille ----
SLOT_W, SLOT_PITCH, N_SLOTS = 3.2, 7.0, 13           # width, pitch, number of slots (parallel to X)
SLOT_X0, SLOT_X1 = 9.0, 58.0                         # each half grille goes from |x|=9 to |x|=58 (solid central rib)

def hex12(d,c):
    a=A_FLAT-d; ya=(OFF_DIAG-d)/NY; yc=(OFF_DIAG-d-NX*a)/NY
    V=[np.array(p,float) for p in [(a,yc),(0,ya),(-a,yc),(-a,-yc),(0,-ya),(a,-yc)]]; out=[]
    for i,v in enumerate(V):
        for q in (V[i-1],V[(i+1)%6]): out.append(v+(q-v)/np.linalg.norm(q-v)*c)
    return np.array(stretch([tuple(p) for p in out]))
def hex_rot(rx,ry):                                  # hexagon turned by 30 deg (vertices on +-X), sides stretched by E
    h=E/2; k=np.sin(np.radians(60))
    return np.array([(rx,-h),(rx,h),(rx/2,ry*k+h),(-rx/2,ry*k+h),(-rx,h),(-rx,-h),(-rx/2,-ry*k-h),(rx/2,-ry*k-h)])
def inset(pts,r): return np.array(SP(pts).buffer(-r,join_style=2).exterior.coords)[:-1]
ico1=trimesh.creation.icosphere(subdivisions=1,radius=1.0).vertices
ico2=trimesh.creation.icosphere(subdivisions=2,radius=1.0).vertices
def spheres(xy,z,r,ico): return np.vstack([ico*r+np.array([x,y,z-r]) for x,y in inset(xy,r)])

P=np.vstack([spheres(np.array(plan(0,CH0)),Z_DOME0+RING_R,RING_R,ico1),
             spheres(hex12(B_INSET,B_CHAMF),B_Z,B_R,ico2),
             spheres(hex_rot(C_RX,C_RY),Z_TOP-RIDGE_DROP,C_R,ico2),
             np.vstack([ico2*C_R+np.array([0,sy*(RIDGE_L+E/2),Z_TOP+RIDGE_UP-C_R]) for sy in (1,-1)])])
# ---- raised front: 'visor' facet in the plane of the screen ring (local coordinates = world - (CX,CY)) ----
AXR=np.array([0.88,-0.01,0.47]); AXR/=np.linalg.norm(AXR)
VUP=np.array([-AXR[2],0,AXR[0]]); C0=np.array([92.8-CX,67.6-CY,62.8])+7.0*VUP; UY=np.cross(VUP,AXR); UY/=np.linalg.norm(UY)
V_R=4.0; T_FACE=5.8                  # edge radius of the visor; outer plane = front face of the ring + 0.3
V_W, V_B, V_T = 33.0, -24.0, 28.0    # half width, bottom and top of the visor (in the plane of the ring)
vis=[]
for u in (-V_W,V_W):
    for v in (V_B,V_T):
        cc=C0+AXR*(T_FACE-V_R)+UY*u*(1 if True else 0)+VUP*v
        vis.append(ico2*V_R+cc)
        if v==V_B:                       # extends the front face down to the bottom: no more recess under the visor
            cd=cc.copy(); cd[2]=ns['Z_BOT']+V_R; vis.append(ico2*V_R+cd)
P=np.vstack([P]+vis)
hull=ConvexHull(P); dome_out=trimesh.Trimesh(P,hull.simplices); dome_out.fix_normals()
eq=hull.equations; eq=eq[eq[:,2]>-0.95].copy(); eq[:,3]+=T
eq=np.vstack([eq,[0,0,-1,Z_DOME0-1.0]])
hs=HalfspaceIntersection(eq,np.array([0,0,63.0])); cav=ConvexHull(hs.intersections)
dome_in=trimesh.Trimesh(hs.intersections,cav.simplices); dome_in.fix_normals()

# grille slots (capsules), limited to the flat plateau
plateau=SP(inset(hex_rot(C_RX,C_RY),C_R+8))
slots=[]
for k in range(N_SLOTS):
    y=(k-(N_SLOTS-1)/2)*SLOT_PITCH
    for sgn in (1,-1):
        seg=LineString([(sgn*SLOT_X0,y),(sgn*SLOT_X1,y)]).buffer(SLOT_W/2).intersection(plateau)
        if seg.is_empty or seg.area<5: continue
        geoms=getattr(seg,'geoms',[seg])
        for g in geoms: slots.append(trimesh.creation.extrude_polygon(g,height=45).apply_translation([0,0,Z_TOP-30]))

L=trimesh.load
outer=trimesh.boolean.union([L(b('skirt_outer.stl')),dome_out],engine='manifold')
inner=trimesh.boolean.union([L(b('skirt_inner.stl')),dome_in],engine='manifold')
shell=trimesh.boolean.difference([outer,inner]+slots,engine='manifold')
shell.apply_translation([CX,CY,0])
import manifold3d as mf
mm=mf.Manifold(mf.Mesh(vert_properties=np.asarray(shell.vertices,np.float32),tri_verts=np.asarray(shell.faces,np.uint32))).simplify(0.02).to_mesh()
shell=trimesh.Trimesh(np.asarray(mm.vert_properties)[:,:3],np.asarray(mm.tri_verts),process=False)
np.savez(b('shell_roof.npz'),v=shell.vertices,f=shell.faces)
print('watertight',shell.is_watertight,'vol cm3',round(shell.volume/1000,1),'bounds',shell.bounds.round(1).tolist(),'slots',len(slots))
