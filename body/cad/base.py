# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Final base = base_core + screen support, merged. Inputs: build/base_core.stl, build/screen_support.npz. Output: build/base_raw.stl
(latches.py then cuts the clip seats and writes stl/base_vNN.stl)"""
import numpy as np, trimesh, manifold3d as mf
import params as P
core=trimesh.load(P.b('base_core.stl'))
if not core.is_volume: trimesh.repair.fill_holes(core)
_d=np.load(P.b('screen_support.npz')); sup=trimesh.Trimesh(_d['v'],_d['f'],process=False)
B=trimesh.boolean.union([core,sup],engine='manifold')
mm=mf.Manifold(mf.Mesh(vert_properties=np.asarray(B.vertices,np.float32),tri_verts=np.asarray(B.faces,np.uint32))).simplify(0.01).to_mesh()
B=trimesh.Trimesh(np.asarray(mm.vert_properties)[:,:3],np.asarray(mm.tri_verts),process=False)
B.export(P.b('base_raw.stl')); print('base (without latches):','watertight',trimesh.load(P.b('base_raw.stl')).is_volume,'vol cm3',round(B.volume/1000,1))
