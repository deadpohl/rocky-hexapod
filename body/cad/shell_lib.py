# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Base geometry of the shell (elongated hexagonal plan, skirt, profiles), build123d.
Body center at (CX, CY), the shell sits on the plate (z=5). 2.2 mm walls."""
from build123d import *
import numpy as np
from params import CX, CY, SHELL_T
T = SHELL_T
Z_BOT, Z_DOME0, Z_TOP = 5.0, 44.0, 82.5
A_FLAT, OFF_DIAG = 101.0, 91.9            # sides x=+-A; slanted panels: n.p = OFF  with n=(sin24.9 deg, cos24.9 deg)
NX, NY = 0.4219, 0.9066
INSET_TOP, POW_IN = 14.5, 1.6             # inset at the top and dome curvature
CH0, CH1, CH_POW, R_CH = 4.0, 12.0, 1.2, 6.0   # corner chamfers (facets): from CH0 to CH1; edge fillet R_CH
ELONG_Y = 10.0                                  # body stretch along Y (the two halves moved apart by ELONG_Y/2 each)

def rounded(pts, n=6):
    out=[]; N=len(pts)
    for i,(x,z,r) in enumerate(pts):
        p=np.array([x,z],float); a=np.array(pts[i-1][:2],float)-p; b=np.array(pts[(i+1)%N][:2],float)-p
        la,lb=np.linalg.norm(a),np.linalg.norm(b); a/=la; b/=lb
        th=np.arccos(np.clip(a@b,-1,1)); d=min(r/np.tan(th/2),la*0.49,lb*0.49); r_=d*np.tan(th/2)
        t1,t2=p+a*d,p+b*d; bis=a+b; bis/=np.linalg.norm(bis); c=p+bis*(r_/np.sin(th/2))
        a1=np.arctan2(*(t1-c)[::-1]); a2=np.arctan2(*(t2-c)[::-1]); da=(a2-a1+np.pi)%(2*np.pi)-np.pi
        out+=[tuple(c+r_*np.array([np.cos(a1+da*k/n),np.sin(a1+da*k/n)])) for k in range(n+1)]
    return out

def stretch(pts):
    """moves the two halves (y>0 / y<0) apart by ELONG_Y/2 each: the sides get longer, the rest is translated"""
    return [(x, y+(ELONG_Y/2 if y>0 else -ELONG_Y/2)) for x,y in pts]

def plan(d, c, r=R_CH):
    """hexagon inset by d, corners chamfered by c then rounded (12 vertices, always in the same order)"""
    a=A_FLAT-d; ya=(OFF_DIAG-d)/NY; yc=(OFF_DIAG-d-NX*a)/NY
    H=[(a,yc),(0,ya),(-a,yc),(-a,-yc),(0,-ya),(a,-yc)]
    V=[np.array(h,float) for h in H]; out=[]
    for i,v in enumerate(V):
        p,nx=V[i-1],V[(i+1)%6]
        for q in (p,nx):
            u=(q-v)/np.linalg.norm(q-v); w=v+u*c; out.append((w[0],w[1],r))
    return stretch(rounded(out))

TS=[0,0.15,0.3,0.45,0.6,0.8,1.0]
def inner_inset_fn():
    """inset of the inner face as a function of z: outer curve offset by T along the normal"""
    t=np.linspace(0,1,801); I=INSET_TOP*t**POW_IN; Z=Z_DOME0+(Z_TOP-Z_DOME0)*t
    dI=np.gradient(I,t); dZ=np.gradient(Z,t); n=np.hypot(dI,dZ)
    Ii=I+T*dZ/n; Zi=Z-T*dI/n
    return lambda z: float(np.interp(z,Zi,Ii))
def dome_outer():
    with BuildPart() as p:
        for t in TS:
            z=Z_DOME0+(Z_TOP-Z_DOME0)*t; d=INSET_TOP*t**POW_IN; c=CH0+(CH1-CH0)*t**CH_POW
            with BuildSketch(Plane.XY.offset(z)): Polygon(*plan(d,c), align=None)
        loft(ruled=False)
    return p.part
def dome_inner():
    f=inner_inset_fn(); zt=Z_TOP-T
    with BuildPart() as p:
        for t in TS:
            z=Z_DOME0+(zt-Z_DOME0)*t; tout=(z-Z_DOME0)/(Z_TOP-Z_DOME0); c=CH0+(CH1-CH0)*tout**CH_POW
            with BuildSketch(Plane.XY.offset(z)): Polygon(*plan(f(z),c), align=None)
        loft(ruled=False)
    return p.part
def prism(d,z0,z1):
    with BuildPart() as p:
        with BuildSketch(Plane.XY.offset(z0)): Polygon(*plan(d,CH0), align=None)
        extrude(amount=z1-z0)
    return p.part

