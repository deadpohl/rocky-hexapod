# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Full Rocky assembly: base + shell + 6 legs (coxa, femur, tibia) + 18 servos, standing on the ground.
Usage: python assembly.py [femur_lift_deg] [knee_bend_deg] [--3parts]   (default 45 55, one-piece base)
Outputs: stl/rocky_assembly.3mf (one part per object, for the slicer) and .glb (colors)."""
import trimesh, numpy as np, json, sys
from trimesh.transformations import rotation_matrix as RM
import params as P
L=trimesh.load
BASE, SHELL = L(P.part('base')), L(P.part('shell'))
COXA, FEMUR, TIBIA, CAP = L(P.part('coxa')), L(P.part('femur')), L(P.part('tibia')), L(P.part('cap_tpu'))
DS, SER = L(P.b('servo_ds3218.stl')), L(P.b('servo_ser0066.stl'))
TSHELL = L(P.part('tibia_shell'))   # clip-on cosmetic shell, symmetric: the same on the left and the mirrored right tibias
FGLOVE, CCAP = L(P.part('femur_glove')), L(P.part('coxa_cap'))   # clip-on gloves (leg_gloves.py); right legs: mirrored here
FR=P.POCKET_FRAMES
HY, ZC = P.COXA_HY, P.COXA_Z         # coxa axis (coxa frame); world z of the coxa center
KY = P.KNEE_Y                        # knee axis (coxa frame)
Y_P = 18.5; Y_T = Y_P - P.FEMUR_LENGTH   # femur pivot / tibia axis (femur frame)
ARGS=[a for a in sys.argv[1:] if not a.startswith('--')]
PHI = float(ARGS[0]) if len(ARGS)>0 else P.POSE['femur']     # femur lift (deg)
PSI = float(ARGS[1]) if len(ARGS)>1 else P.POSE['knee']   # knee bend (deg)
def T(R3=np.eye(3),t=(0,0,0)):
    M=np.eye(4); M[:3,:3]=R3; M[:3,3]=t; return M
def place(m,M,name,col): g=m.copy(); g.apply_transform(M); g.visual.face_colors=col; return (name,g)
A_TIB=np.array([[0,-1,0],[1,0,0],[0,0,1.]])            # tibia -> femur
Rz180=RM(np.pi,[0,0,1])
SPLIT_BASE = '--3parts' in sys.argv          # default: one-piece base
if SPLIT_BASE:
    parts=[place(L(P.part(n)),np.eye(4),n,c) for n,c in (('base_a',[60,140,220,255]),('base_b',[80,160,235,255]),('base_c',[40,120,200,255]))]
    parts+=[place(g,np.eye(4),f'splice_{k+1}',[30,30,30,255]) for k,g in enumerate(L(P.part('splice')).split(only_watertight=False))]
else:
    parts=[place(BASE,np.eye(4),'base',[60,140,220,255])]
parts+=[place(g,np.eye(4),f'clip_{k+1}',[240,160,50,255]) for k,g in enumerate(L(P.b('clips_placed.stl')).split(only_watertight=False))]
parts+=[place(SHELL,np.eye(4),'shell',[220,60,60,255])]
C0,AX,VUP,UY,(T_FACE,R_OUT,T_VIS)=np.load(P.b('screen_frame.npy'))        # screen bezel, flat side on the visor
M_BEZEL=np.eye(4); M_BEZEL[:3,0],M_BEZEL[:3,1],M_BEZEL[:3,2],M_BEZEL[:3,3]=UY,VUP,AX,C0+AX*T_VIS
parts+=[place(L(P.part('shell_bezel')),M_BEZEL,'shell_bezel',[220,60,60,255])]
MIRROR_Y = T(t=[0,P.CY,0]) @ np.diag([1.,-1.,1.,1.]) @ T(t=[0,-P.CY,0])   # left side (y > CY) -> right side
for i,f in enumerate(FR):
    right = f['b'][1] < P.CY          # right legs = left legs mirrored: built on the mirror frame, then reflected
    if right: f = dict(b=[f['b'][0], 2*P.CY-f['b'][1]], u=[f['u'][0], -f['u'][1]])
    S = MIRROR_Y if right else np.eye(4)
    b=np.array(f['b']); U=np.array(f['u'],float); U/=np.linalg.norm(U); N=np.array([-U[1],U[0]])
    a=np.arctan2(U[1],U[0])-np.pi/2
    M_coxa = T(t=[b[0],b[1],ZC]) @ RM(a,[0,0,1]) @ T(t=[0,-HY,0])
    M_fem  = M_coxa @ T(t=[0,KY,-10]) @ RM(np.radians(PHI),[1,0,0]) @ Rz180 @ T(t=[0,-Y_P,0])
    M_tib  = M_fem @ T(t=[0,Y_T,0]) @ RM(np.radians(PSI),[1,0,0]) @ T(A_TIB)   # tibia centered on the femur (femur.py X_TAB)
    # servos
    M_s_coxa = T(np.c_[[N[0],N[1],0.], [0,0,-1.], [-U[0],-U[1],0.]] ,[b[0],b[1],0])       # x_s->N, y_s->-z, z_s->-U
    M_s_fem  = M_coxa @ T(np.c_[[0,-1,0.],[1,0,0],[0,0,1]],[13,KY,-10])
    M_s_tib  = M_fem  @ T(np.c_[[0,0,1.],[1,0,0],[0,1,0]],[10.0,Y_T,0])
    parts += [place(COXA,S@M_coxa,f'coxa_{i+1}',[240,210,40,255]), place(FEMUR,S@M_fem,f'femur_{i+1}',[60,180,80,255]),
              place(TIBIA,S@M_tib,f'tibia_{i+1}',[240,120,40,255]), place(CAP,S@M_tib,f'foot_cap_{i+1}',[90,90,100,255]),
              place(TSHELL,S@M_tib,f'tibia_shell_{i+1}',[90,200,170,255]),
              place(FGLOVE,S@M_fem,f'femur_glove_{i+1}',[90,200,170,255]), place(CCAP,S@M_coxa,f'coxa_cap_{i+1}',[90,200,170,255]),
              place(DS,S@M_s_coxa,f'servo_coxa_{i+1}',[35,35,35,255]), place(SER,S@M_s_fem,f'servo_femur_{i+1}',[35,35,35,255]),
              place(DS,S@M_s_tib,f'servo_tibia_{i+1}',[35,35,35,255])]
zmin=min(g.bounds[0][2] for n,g in parts)
for n,g in parts: g.apply_translation([0,0,-zmin])
feet=[g.bounds for n,g in parts if n.startswith('foot_cap')]
print('ground clearance (under the plate):',round(-zmin,1),'mm | footprint',np.round(np.ptp(np.vstack([g.vertices for n,g in parts]),axis=0),0))
# presentation: robot centered on the origin and turned by -90 deg to face the default camera (screen toward -Y)
FACE = RM(-np.pi/2,[0,0,1]) @ T(t=[-P.CX,-P.CY,0])
for n,g in parts: g.apply_transform(FACE)
NAME=P.ASSEMBLY + ('_3parts' if SPLIT_BASE else '')
sc=trimesh.Scene()
for n,g in parts: sc.add_geometry(g,node_name=n,geom_name=n)
sc.export(P.o(NAME+'.3mf'))                                   # 3MF: Z up (slicers, 3D Builder)
sc_y=trimesh.Scene()                                          # glTF: Y up -> rotation baked into the vertices
for n,g in parts: h=g.copy(); h.apply_transform(RM(-np.pi/2,[1,0,0])); sc_y.add_geometry(h,node_name=n,geom_name=n)
sc_y.export(P.o(NAME+'.glb')); print('->',P.o(NAME+'.3mf'))
print('assembly ok (femur %.0f deg, knee %.0f deg)'%(PHI,PSI))
