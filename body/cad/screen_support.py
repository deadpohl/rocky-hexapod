# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Support of the round GC9A01 screen (1.28"), part of the base, on the front side (+X).
Continuous front wall (9x9 camera window) + tilted ring (axis AX) with a 38.4 mm pocket for the module,
chamfered 33 mm lip, notch for the ribbon/pins on the side (display turned by 90 deg), 2 M2 holes for clamps,
2 linking arms. Outputs: build/screen_support.stl, build/screen_frame.npy (screen frame, used by the shell)."""
import trimesh,numpy as np
B=trimesh.boolean
import params as P
CX,CY=P.CX,P.CY; YC=CY+0.2
AX=np.array([0.88,-0.01,0.47]); AX/=np.linalg.norm(AX)
VUP=np.array([-AX[2],0,AX[0]]); UY=np.cross(VUP,AX); UY/=np.linalg.norm(UY)
C0=np.array([CX+88.6,YC,62.8])+7.0*VUP          # screen center (raised by 7 mm in its plane)
T_VIS=5.8                                        # outer plane of the visor
T_FACE=T_VIS-2.2-1.0                             # front face of the ring: 1 mm BEHIND the visor skin (the shell goes on from above)
# --- module parameters ---
R_VIEW, R_POCKET, MOD_T = P.SCREEN['d_view']/2, P.SCREEN['d_pocket']/2, P.SCREEN['module_t']     # visible opening, pocket, module thickness (glass + PCB)
LIP=1.2; R_OUT=23.0; RING_BACK=T_FACE-LIP-MOD_T-1.0
TAB_W, TAB_L = 22.0, 9.0                        # ribbon notch, on the SIDE (display turned by 90 deg)
TAB_TMAX = 0.2                                   # the notch stops behind the glass: the ribbon (PCB level) passes under the visor skin
def frame(m,o):  # (UY,VUP,AX) frame -> world
    M=np.eye(4); M[:3,0]=UY; M[:3,1]=VUP; M[:3,2]=AX; M[:3,3]=o; m.apply_transform(M); return m
def cyl(r,t0,t1,n=96):
    m=trimesh.creation.cylinder(radius=r,height=t1-t0,sections=n); m.apply_translation([0,0,(t0+t1)/2]); return frame(m,C0)
def boxl(sx,sy,t0,t1,cx=0,cy=0):
    m=trimesh.creation.box([sx,sy,t1-t0]); m.apply_translation([cx,cy,(t0+t1)/2]); return frame(m,C0)
ring=cyl(R_OUT,RING_BACK,T_FACE)
cone=trimesh.creation.cone(radius=R_VIEW+LIP+0.8,height=LIP+0.8+0.01,sections=96)   # lip chamfer
cone.apply_transform(trimesh.transformations.rotation_matrix(np.pi,[1,0,0])); cone.apply_translation([0,0,T_FACE+0.01]); frame(cone,C0)
cuts=[cyl(R_VIEW,T_FACE-LIP-1,T_FACE+1), cone,
      cyl(R_POCKET,RING_BACK-1,T_FACE-LIP),
      boxl(R_OUT,TAB_W,RING_BACK-1,TAB_TMAX,cx=R_POCKET-2+R_OUT/2)]
for s in (1,-1):   # M2 holes (1.8 mm) for holding clamps, at 45 deg at the bottom
    a=np.radians(-90+s*55); h=trimesh.creation.cylinder(radius=0.9,height=8,sections=24)
    h.apply_translation([ (R_POCKET+1.9)*np.cos(a),(R_POCKET+1.9)*np.sin(a),RING_BACK+3]); cuts.append(frame(h,C0))
ring=B.difference([ring]+cuts,engine='manifold')
# --- continuous right wall (replaces the wall segments), 9x9 camera window ---
XO=98.6; WT=4.6; ZW0,ZW1=4.5,40.0
plate=trimesh.creation.box([WT,45.4,ZW1-ZW0]); plate.apply_translation([CX+XO-WT/2,YC,(ZW0+ZW1)/2])
Z_CAM=P.Z_CAM                                      # height of the camera window center
cam=trimesh.creation.box([20,9.0,9.0]); cam.apply_translation([CX+XO-WT/2,YC,Z_CAM])
plate=B.difference([plate,cam],engine='manifold')
# --- arms: from the top of the wall to the bottom of the ring (on both sides of the window) ---
arms=[]
for s in (1,-1):
    top=np.array([CX+XO-WT/2,YC+s*17,ZW1-2])
    a=np.radians(-90+s*42); pr=C0+UY*(R_OUT-3)*np.cos(a)+VUP*(R_OUT-3)*np.sin(a)
    pts=[]
    for p,d in ((top,np.array([WT/2,5,2])),):
        for dx in (-1,1):
            for dy in (-1,1):
                for dz in (-1,1): pts.append(p+np.array([dx*d[0],dy*d[1],dz*d[2]]))
    for du in (-4,4):
        for dt in (RING_BACK,RING_BACK+3):
            pts.append(pr+UY*du+AX*(dt-((pr-C0)@AX)))
    arms.append(trimesh.Trimesh(np.array(pts)).convex_hull)
# the arm must not enter the module pocket
pocket_clear=cyl(R_POCKET+0.2,RING_BACK-20,T_FACE)
arms=[B.difference([a,pocket_clear],engine='manifold') for a in arms]
SUP=B.union([ring,plate]+arms,engine='manifold')
print('support wt',SUP.is_watertight,'vol',round(SUP.volume/1000,1),SUP.bounds.round(1).tolist())
SUP.export(P.b('screen_support.stl'))
np.savez(P.b('screen_support.npz'),v=SUP.vertices,f=SUP.faces)   # exact copy (the float32 STL can lose watertightness)
np.save(P.b('screen_frame.npy'),np.vstack([C0,AX,VUP,UY,[T_FACE,R_OUT,T_VIS]]))
