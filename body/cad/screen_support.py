# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Support of the round GC9A01 screen (1.28"), part of the base, on the front side (+X).
Continuous front wall (9x9 camera window) + tilted ring (axis AX) with a 38.4 mm pocket for the module,
chamfered 33 mm lip, notch for the ribbon/pins on the side (display turned by 90 deg: the camera is under it),
a solid web linking the wall to the ring, and a plug that holds the module from behind (friction fit, after the
hamster wheel's cap). Outputs: build/screen_support.stl, build/screen_frame.npy (screen frame, used by the shell),
stl/screen_plug.stl (printed flange down)."""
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
REAR=5.0                                         # depth of the pocket behind the module: where the plug grips
LIP=1.2; R_OUT=23.0; RING_BACK=T_FACE-LIP-MOD_T-REAR    # (test_pieces.py uses the same formula)
TAB_W, TAB_L = 25.0, 9.0                        # ribbon notch, on the SIDE (display turned by 90 deg); 22 was too narrow for the PCB tab
TAB_TMAX = 0.2                                   # the notch stops behind the glass: the ribbon (PCB level) passes under the visor skin
def frame(m,o):  # (UY,VUP,AX) frame -> world
    M=np.eye(4); M[:3,0]=UY; M[:3,1]=VUP; M[:3,2]=AX; M[:3,3]=o; m.apply_transform(M); return m
def cyl(r,t0,t1,n=96):
    m=trimesh.creation.cylinder(radius=r,height=t1-t0,sections=n); m.apply_translation([0,0,(t0+t1)/2]); return frame(m,C0)
def boxl(sx,sy,t0,t1,cx=0,cy=0):
    m=trimesh.creation.box([sx,sy,t1-t0]); m.apply_translation([cx,cy,(t0+t1)/2]); return frame(m,C0)
def hull_local(uv, t0, t1):   # prism of the convex hull of (u,v) points, between t0 and t1 along AX
    return frame(trimesh.Trimesh(np.array([(u, v, t) for u, v in uv for t in (t0, t1)])).convex_hull, C0)
def circle(r, a0=0, a1=2*np.pi, n=96): return [(r*np.cos(a), r*np.sin(a)) for a in np.linspace(a0, a1, n)]
# Printed with the base, plate down: the ring leans back (axis AX 28 deg above the horizon). All of it is hidden behind
# the visor, so its shape follows the print: no face looking down at less than 45 deg from the horizontal.
R_TOP = 28.5                                       # the ring rises to a point at the top (room for the pocket's roof;
                                                   # higher, it would touch the shell above the visor)
ring=hull_local(circle(R_OUT)+[(-4,R_TOP),(4,R_TOP)],RING_BACK,T_FACE)
cone=trimesh.creation.cone(radius=R_VIEW+LIP+0.8,height=LIP+0.8+0.01,sections=96)   # lip chamfer
cone.apply_transform(trimesh.transformations.rotation_matrix(np.pi,[1,0,0])); cone.apply_translation([0,0,T_FACE+0.01]); frame(cone,C0)
_tip=R_POCKET*np.sqrt(2)
# Ribbon notch, out through the side behind the glass, from the middle of the pocket. Its top starts at the glass
# (TAB_W/2) and rises toward the back at NOTCH_DEG from the horizontal once printed: the ring above it then grows
# from the part already printed in front, nothing starts in the air (a flat top left a corner hanging at the back).
# Steeper prints cleaner but takes away more of the ring behind the module.
NOTCH_DEG = 30.0
_d = np.array([-np.cos(np.radians(NOTCH_DEG)), 0, np.sin(np.radians(NOTCH_DEG))])   # backward and up, in the world
_k = (_d @ VUP) / -(_d @ AX)                                   # rise of the top (v) per mm toward the back (-t)
_t0 = RING_BACK - 1
_notch = frame(trimesh.Trimesh(np.array([(u, v, t) for u in (0, 60) for v, t in
          ((-TAB_W/2, _t0), (-TAB_W/2, TAB_TMAX), (TAB_W/2, TAB_TMAX), (TAB_W/2 + _k*(TAB_TMAX - _t0), _t0))])).convex_hull, C0)
# view opening: a teardrop too (its top would be a 33 mm arch in a 1.2 mm lip); the shell's 17.2 mm window is the
# bezel, so only a 0.7 mm sliver of the point shows, at the top of the window
cuts=[hull_local(circle(R_VIEW)+[(0,R_VIEW*np.sqrt(2))],T_FACE-LIP-1,T_FACE+1), cone,
      hull_local(circle(R_POCKET)+[(0,_tip)],RING_BACK-1,T_FACE-LIP),   # pocket with a 45 deg roof (teardrop)
      _notch]
# --- continuous right wall (replaces the wall segments), 9x9 camera window ---
XO=98.6; WT=4.6; ZW0,ZW1=4.5,40.0
plate=trimesh.creation.box([WT,45.4,ZW1-ZW0]); plate.apply_translation([CX+XO-WT/2,YC,(ZW0+ZW1)/2])
Z_CAM=P.Z_CAM                                      # height of the camera window center
cam=trimesh.creation.box([20,9.0,9.0]); cam.apply_translation([CX+XO-WT/2,YC,Z_CAM])
plate=B.difference([plate,cam],engine='manifold')
# --- web: one solid block from the top of the wall to the whole lower half of the ring (the ring's underside never
# hangs in the air); it stops at the back plane of the ring (the plug's flange sits there) ---
pts=[]
for s in (1,-1):
    top=np.array([CX+XO-WT/2,YC+s*17,ZW1-2])
    for dx in (-1,1):
        for dy in (-1,1):
            for dz in (-1,1): pts.append(top+np.array([dx*WT/2,dy*5,dz*2]))
for u,v in circle(R_OUT,np.pi,2*np.pi,48):
    for t in (RING_BACK,T_FACE): pts.append(C0+UY*u+VUP*v+AX*t)
web=trimesh.Trimesh(np.array(pts)).convex_hull
web=B.intersection([web,boxl(300,300,RING_BACK,RING_BACK+300)],engine='manifold')
# above the camera window the web stays off the inside of the wall (the camera board sits there): cut back from just
# under the top of the wall (the board's top edge is about Z_CAM + 12), rising at 50 deg toward the back: what is
# left never hangs and still carries the bottom of the ring
X_IN, Z_CB = CX+XO-WT, ZW1-2.5
_s = np.tan(np.radians(50))
cb = trimesh.Trimesh(np.array([(x, y, z) for x, z in ((X_IN, -10), (X_IN, Z_CB), (X_IN-60, Z_CB+60*_s), (X_IN-60, -10))
                               for y in (YC-14, YC+14)])).convex_hull
web=B.difference([web,cb],engine='manifold')
ring=B.difference([B.union([ring,web],engine='manifold')]+cuts,engine='manifold')   # (the module still goes in from behind)
SUP=B.union([ring,plate],engine='manifold')
print('support wt',SUP.is_watertight,'vol',round(SUP.volume/1000,1),SUP.bounds.round(1).tolist())
SUP.export(P.b('screen_support.stl'))
np.savez(P.b('screen_support.npz'),v=SUP.vertices,f=SUP.faces)   # exact copy (the float32 STL can lose watertightness)
np.save(P.b('screen_frame.npy'),np.vstack([C0,AX,VUP,UY,[T_FACE,R_OUT,T_VIS]]))

# --- plug: presses the module against the lip from behind, held by friction (sizes from the hamster wheel's cap,
# tested on the same GC9A01 module). A tube on the rim of the PCB (the parts in the middle stay free), a flange on
# the back of the ring, two small ribs that press into the pocket wall, face to face (the notch side of the pocket
# is open behind the module, nothing to grip there). Cut away in front of the tab and its pins. Too loose: tape or a
# dot of glue. Built flange down, as printed: x = u, y = v, z toward the module. ---
PLUG_PRESS, PLUG_GRIP, PLUG_FL = 0.15, 0.15, 1.5      # radial clearance of the tube, rib press, flange thickness
R_TUBE, R_TUBE_IN, R_FLANGE = R_POCKET-PLUG_PRESS, 15.0, R_POCKET+2.5
def zcyl(r, z0, z1, n=96):
    m = trimesh.creation.cylinder(radius=r, height=z1-z0, sections=n); m.apply_translation([0, 0, (z0+z1)/2]); return m
plug = [zcyl(R_FLANGE, 0, PLUG_FL), zcyl(R_TUBE, PLUG_FL-0.01, PLUG_FL+REAR)]
for a in np.radians([115, 295]):                       # ribs: cones narrow at the module end, they guide the plug in
    rc = R_POCKET + PLUG_GRIP - 1.0
    rib = trimesh.creation.cone(radius=1.0, height=REAR*2.5, sections=24)   # cut to length: 1.0 at the flange, 0.6 at the end
    rib = B.intersection([rib, zcyl(5, 0, REAR)], engine='manifold'); rib.apply_translation([rc*np.cos(a), rc*np.sin(a), PLUG_FL])
    plug.append(rib)
plug = B.union(plug, engine='manifold')
tab = trimesh.creation.box([40, TAB_W+1, 40]); tab.apply_translation([12+20, 0, 0])
plug = B.difference([plug, zcyl(R_TUBE_IN, -1, PLUG_FL+REAR+1), tab], engine='manifold')
plug.export(P.part('screen_plug'))
print('plug wt', plug.is_volume, 'vol', round(plug.volume/1000, 2), plug.bounds.round(1).tolist())
