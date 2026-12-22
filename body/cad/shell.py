# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Final shell: screen window, camera window, U cut-out for the switch, cut-outs that follow the hip pockets.
The raised rim around the screen window is a separate part glued on the visor (any color; it was split off to print the
shell lying on its visor, which was tried and dropped: the facets beside the visor came out rough). Inputs: build/shell_roof.npz, build/screen_frame.npy. Outputs: build/shell_raw.stl (latches.py
then cuts the latch windows and writes stl/shell.stl), stl/shell_bezel.stl (printed flat side down)."""
import trimesh, numpy as np, manifold3d as mf
from shapely.geometry import box as sbox, Point, Polygon as SPg
import params as P
_d=np.load(P.b('shell_roof.npz')); C=trimesh.Trimesh(_d['v'],_d['f'],process=False)
C0,AX,VUP,UY,(T_FACE,R_OUT,T_VIS)=np.load(P.b('screen_frame.npy'))
R_WIN=17.2                     # shell window: 34.4 mm (visible area 32.4 mm), the shell acts as the bezel
CLR=P.SHELL_CLR
def frame(m,o):
    M=np.eye(4); M[:3,0]=UY; M[:3,1]=VUP; M[:3,2]=AX; M[:3,3]=o; m.apply_transform(M); return m
h=trimesh.creation.cylinder(radius=R_WIN,height=12,sections=128); h.apply_translation([0,0,T_VIS-6]); ring_hole=frame(h,C0)
# raised rim around the screen window (separate part, glued, its hole flush with the window): rounded profile,
# height BH, outer radius BR (24.5: it stays on the flat visor, whose lower edge is at 24.9), inner edge chamfered
# (cone of slope CH_K reaching CH_R at BH+0.3, as on the former one-piece shell). Revolved profile in the screen frame,
# flat side at z = 0 (assembly.py puts it on the visor plane, t = T_VIS).
BH, BR = 1.8, 24.5
R0, CH_R, CH_K = R_WIN+0.6, 19.2, 19.2/16.4
_a = np.linspace(0, np.pi/2, 400)
_top = np.c_[R0+(BR-R0)*np.sin(_a), BH*np.cos(_a)]                     # rounded top, from the inside to the outer foot
_top = _top[_top[:, 0] > CH_R-(BH+0.3-_top[:, 1])*CH_K][::8]            # the part left outside the chamfer
z_c = BH+0.3-(CH_R-R_WIN)/CH_K                                         # where the chamfer leaves the window wall
prof = np.vstack([[[R_WIN, 0], [R_WIN, z_c]], _top, [[BR, 0], [R_WIN, 0]]])   # closed
bezel = trimesh.creation.revolve(prof, sections=128); bezel.fix_normals()
bezel.export(P.part('shell_bezel')); print('bezel wt',bezel.is_volume,'vol cm3',round(bezel.volume/1000,2))
Z_CAM = P.Z_CAM                                                       # center of the camera window
cam=trimesh.creation.box([30,10.0,10.0]); cam.apply_translation([110,P.CY+0.2,Z_CAM])
wall=trimesh.creation.box([102.95-97.9,125-10,40.0+CLR]); wall.apply_translation([(97.9+102.95)/2,P.CY+0.1,(40.0+CLR)/2])
# U cut-out (open at the bottom) that follows the switch bulge of the base (+0.3)
SW_R=P.SWITCH_D/2+5.0+P.SHELL_CLR                                    # base bulge + clearance
ug=sbox(P.CY-SW_R,-5,P.CY+SW_R,23.0).union(Point(P.CY,23.0).buffer(SW_R,96))
hole=trimesh.creation.extrude_polygon(ug,20); hole.apply_transform(np.array([[0,0,1,-106],[1,0,0,0],[0,1,0,0],[0,0,0,1.]]))
# the shell follows each hip pocket (+0.8 mm)
Z_POCKET = P.POCKET_TOP_Z
def L2W(f,u,v):
    bb=np.array(f['b']); uu=np.array(f['u'],float); uu/=np.linalg.norm(uu); n=np.array([-uu[1],uu[0]]); return bb+uu*u+n*v
notches=[]
for f in P.POCKET_FRAMES:
    pg=SPg([L2W(f,-41,-13.1),L2W(f,30,-13.1),L2W(f,30,13.1),L2W(f,-41,13.1)]).intersection(Point(*f['b']).buffer(22.3,96).union(SPg([L2W(f,-80,-30),L2W(f,0,-30),L2W(f,0,30),L2W(f,-80,30)])))
    m=trimesh.creation.extrude_polygon(pg.buffer(0.8,join_style=1),Z_POCKET+0.8+1); m.apply_translation([0,0,-1]); notches.append(m)
R=trimesh.boolean.difference([C,ring_hole,cam,wall,hole]+notches,engine='manifold')
mm=mf.Manifold(mf.Mesh(vert_properties=np.asarray(R.vertices,np.float32),tri_verts=np.asarray(R.faces,np.uint32))).simplify(0.03).to_mesh()
R=trimesh.Trimesh(np.asarray(mm.vert_properties)[:,:3],np.asarray(mm.tri_verts),process=False)
R=max(R.split(only_watertight=False),key=lambda p:abs(p.volume))
R.export(P.b('shell_raw.stl')); print('shell (without windows) watertight',trimesh.load(P.b('shell_raw.stl')).is_volume,'vol cm3',round(R.volume/1000,1))
