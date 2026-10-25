# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Tool-free shell / base fastening: 2 push-button latches on the rear panels.
Put the shell on, it clicks in; press the 2 buttons (the hook tips, flush in the shell windows) and lift.
The latch is a SEPARATE CLIP (2 per robot), printed lying on its side: it bends in the plane of the layers, so it is strong.
It slides into the plate from below; its foot, seated under the plate, keeps it in when the shell pulls on it.
(A tongue built into the wall was ruled out: printed upright, it would bend across the layers and break.)
Inputs: build/base_raw.stl, build/shell_raw.stl.  Outputs: stl/base_vNN.stl, stl/shell_vNN.stl, stl/clip_vNN.stl, build/clips_placed.stl"""
import numpy as np, trimesh, manifold3d as mf
from shapely.geometry import Polygon as SP
import params as P

ns = {}; exec(open('shell_lib.py', encoding='utf-8').read(), ns)
WALL_T = 4.6
W = P.LATCH['width']                       # width of the clip (along the wall)
Z_HOOK, H_HOOK, Z_TIP = P.LATCH['z_hook'], 7.0, P.LATCH['z_hook'] + 8.0   # hook: flat locking face at the bottom, ramp on top
SHELL_OUT = ns['T'] + P.SHELL_CLR          # outer face of the shell, from the outer face of the wall (n = 0)
T_CLIP = 2.0                               # thickness of the separate clip
INNER_WALL = 7.0                           # inner low wall kept at the foot of the window (the clip only bends ~0.2 mm there)

# ---------- frames of the 2 latches: middle of the rear panels (outer face of the wall) ----------
pts = [(x + P.CX, y + P.CY) for x, y in ns['plan'](ns['T'] + P.SHELL_CLR, ns['CH0'])]
c = SP(pts).exterior.coords; frames = []
for i in range(len(c) - 1):
    a, b = np.array(c[i]), np.array(c[i + 1])
    if np.linalg.norm(b - a) > 60 and abs(b[1] - a[1]) > 20 and abs(b[0] - a[0]) > 20 and (a[0] + b[0]) / 2 < P.CX:      # rear panels (slanted)
        m = (a + b) / 2; t = (b - a) / np.linalg.norm(b - a); n = np.array([-t[1], t[0]])
        if np.dot(n, m - [P.CX, P.CY]) < 0: n = -n
        frames.append((m, t, n))
assert len(frames) == 2, len(frames)

def local(prof_nz, t0, t1, fr):
    """profile (n, z) extruded along the wall from t0 to t1, placed in the latch frame"""
    m0, t, n = fr
    g = SP(prof_nz)
    if g.exterior.is_ccw is False: g = SP(list(g.exterior.coords)[::-1])
    mesh = trimesh.creation.extrude_polygon(g, t1 - t0)          # x=n, y=z, z=t
    M = np.eye(4); M[:3, 0] = [n[0], n[1], 0]; M[:3, 1] = [0, 0, 1]; M[:3, 2] = [t[0], t[1], 0]; M[:3, 3] = [m0[0], m0[1], 0]
    mesh.apply_translation([0, 0, t0]); mesh.apply_transform(M)
    if mesh.volume < 0: mesh.invert()
    return mesh
def box(n0, n1, z0, z1, t0, t1, fr): return local([(n0, z0), (n1, z0), (n1, z1), (n0, z1)], t0, t1, fr)
def clean(m):
    mm = mf.Manifold(mf.Mesh(vert_properties=np.asarray(m.vertices, np.float32), tri_verts=np.asarray(m.faces, np.uint32))).simplify(0.01).to_mesh()
    return trimesh.Trimesh(np.asarray(mm.vert_properties)[:, :3], np.asarray(mm.tri_verts), process=False)
B = trimesh.boolean

base = trimesh.load(P.b('base_raw.stl')); shell = trimesh.load(P.b('shell_raw.stl'))

# ---------- shell: one window per latch (the hook is flush in it = button) ----------
win = [box(-1, SHELL_OUT + 1, Z_HOOK - 0.4, Z_HOOK + H_HOOK - 0.3, -W / 2 - 0.5, W / 2 + 0.5, f) for f in frames]
shell2 = clean(B.difference([shell] + win, engine='manifold'))

# ---------- separate clip: seats in the base ----------
cut = []
for f in frames:
    cut.append(box(-WALL_T - 0.2, 0.2, 5.0 + INNER_WALL, 40.0, -W / 2 - 0.4, W / 2 + 0.4, f))  # window in the wall, above the low wall
    cut.append(box(-T_CLIP - 0.6, 0.2, 4.9, 5.0 + INNER_WALL + 0.1, -W / 2 - 0.4, W / 2 + 0.4, f))  # behind the clip: inner low wall kept (0.6 clearance)
    cut.append(box(-T_CLIP - 0.15, 0.15, -1, 5.2, -W / 2 - 0.15, W / 2 + 0.15, f))     # passage through the plate (tight)
    cut.append(box(-6.3, 0.3, -1, 2.2, -W / 2 - 0.3, W / 2 + 0.3, f))                  # seat of the foot, under the plate
base2 = clean(B.difference([base] + cut, engine='manifold'))
# the clip alone, in its own (n, z) frame -> printed lying on this profile
clip_prof = [(-6, 0), (0, 0), (0, Z_HOOK), (SHELL_OUT, Z_HOOK), (SHELL_OUT, Z_HOOK + 3.5), (0, Z_HOOK + H_HOOK),
             (0, Z_TIP), (-T_CLIP, Z_TIP), (-T_CLIP, 2), (-6, 2)]
clip = trimesh.creation.extrude_polygon(SP(clip_prof).buffer(0.4, join_style=1).buffer(-0.4, join_style=1), W)
clips_placed = [local(list(SP(clip_prof).buffer(0.4, join_style=1).buffer(-0.4, join_style=1).exterior.coords)[:-1], -W / 2, W / 2, f) for f in frames]

base2.export(P.part('base')); shell2.export(P.part('shell')); clip.export(P.part('clip'))
trimesh.util.concatenate(clips_placed).export(P.b('clips_placed.stl'))
for nm, m in (('base', base2), ('shell', shell2), ('clip (x2)', clip)):
    print(nm, 'watertight', m.is_volume, round(m.volume / 1000, 2), 'cm3')
np.save(P.b('latch_frames.npy'), np.array([[*m, *t, *n] for m, t, n in frames]))
