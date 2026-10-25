# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Small renderer (z-buffer, numpy) for previews without a graphics card.
Usage: python render.py  -> stl/preview_assembly.png"""
import numpy as np, trimesh, sys
from PIL import Image
def look(eye,target,up=(0,0,1)):
    f=np.array(target,float)-eye; f/=np.linalg.norm(f); r=np.cross(f,up); r/=np.linalg.norm(r); u=np.cross(r,f); return r,u,f
def render(meshes,eye,target,W=700,Hh=600,scale=None,out='r.png'):
    eye=np.array(eye,float); r,u,f=look(eye,target)
    Z=np.full((Hh,W),np.inf); img=np.ones((Hh,W,3))*0.93
    allv=np.vstack([m.vertices for m,_ in meshes]); rel=allv-target
    if scale is None: scale=0.9*min(W,Hh)/2/np.abs(np.c_[rel@r,rel@u]).max()
    L=-f+0.6*u+0.3*r; L/=np.linalg.norm(L)
    for m,col in meshes:
        V=m.vertices-target; X=V@r*scale+W/2; Y=Hh/2-V@u*scale; D=(m.vertices-eye)@f
        n=m.face_normals; sh=0.35+0.65*np.abs(n@L)
        for i,fc in enumerate(m.faces):
            xs,ys,ds=X[fc],Y[fc],D[fc]
            x0,x1=int(max(0,np.floor(xs.min()))),int(min(W-1,np.ceil(xs.max()))); y0,y1=int(max(0,np.floor(ys.min()))),int(min(Hh-1,np.ceil(ys.max())))
            if x1<x0 or y1<y0: continue
            gx,gy=np.meshgrid(np.arange(x0,x1+1)+.5,np.arange(y0,y1+1)+.5)
            (ax_,bx,cx),(ay,by,cy)=xs,ys
            den=(by-cy)*(ax_-cx)+(cx-bx)*(ay-cy)
            if abs(den)<1e-12: continue
            w1=((by-cy)*(gx-cx)+(cx-bx)*(gy-cy))/den; w2=((cy-ay)*(gx-cx)+(ax_-cx)*(gy-cy))/den; w3=1-w1-w2
            ins=(w1>=-1e-6)&(w2>=-1e-6)&(w3>=-1e-6)
            if not ins.any(): continue
            d=w1*ds[0]+w2*ds[1]+w3*ds[2]
            sub=Z[y0:y1+1,x0:x1+1]; upd=ins&(d<sub)
            sub[upd]=d[upd]; img[y0:y1+1,x0:x1+1][upd]=np.array(col)*sh[i]
    Image.fromarray((img*255).astype(np.uint8)).save(out)
if __name__=='__main__':
    import params as P
    sc=trimesh.load(P.o(f"Rocky_assembly_v{P.VERSIONS['assembly']}.glb")); parts=[]
    for n,g in sc.geometry.items():
        c=g.visual.face_colors[0][:3]/255.0
        g=g.copy(); g.apply_transform(trimesh.transformations.rotation_matrix(np.pi/2,[1,0,0]))   # glTF (Y up) -> Z up
        parts.append((g,tuple(c)))
    ctr=np.vstack([g.vertices for g,c in parts]).mean(0)
    render(parts,ctr+np.array([350,-550,350]),ctr,W=900,Hh=700,scale=1.5,out=P.o('preview_assembly.png'))
    print('preview:',P.o('preview_assembly.png'))
