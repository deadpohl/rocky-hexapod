# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Small test pieces cut from the REAL parts, to check the fits (servo pocket, bearing seat, screw holes,
clip, screen ring) in minutes instead of printing the whole base. They carry the exact geometry of the
final parts, with your current settings, so tuning a clearance here tunes it everywhere.
Usage: python test_pieces.py   (needs the parts: run build_all.py or the interface first)
Outputs: test_pieces/*.stl and test_pieces/CONTENTS.md"""
import os, sys, shutil, numpy as np, trimesh
import params as P

OUT_DIR = os.path.join(P.HERE, '..', 'test_pieces')

def frame(x, y, z, origin):
    """local -> world 4x4 matrix from three axes (right-handed) and an origin"""
    M = np.eye(4); M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = x, y, z, origin
    return M

def cut(mesh, M, lo, hi, cylinder=None):
    """part of `mesh` inside a box (or a cylinder along local z) given in the local frame M; returns it in local coordinates"""
    m = mesh.copy(); m.apply_transform(np.linalg.inv(M))
    lo, hi = np.array(lo, float), np.array(hi, float)
    if cylinder:
        b = trimesh.creation.cylinder(radius=cylinder, height=hi[2] - lo[2], sections=128)
        b.apply_translation([0, 0, (hi[2] + lo[2]) / 2])
    else:
        b = trimesh.creation.box(extents=hi - lo); b.apply_translation((hi + lo) / 2)
    r = trimesh.boolean.intersection([m, b], engine='manifold')
    parts = sorted(r.split(only_watertight=False), key=lambda p: -abs(p.volume))
    if not parts: raise RuntimeError('empty cut: is the part built?')
    for extra in parts[1:]:
        if abs(extra.volume) > 200:   # mm3: a real floating piece, not a sliver
            print(f'  warning: a floating piece of {abs(extra.volume)/1000:.2f} cm3 was dropped')
    return parts[0]

def on_bed(m, flip_x180=False):
    """rotate (optional), center on x/y and rest on z=0"""
    m = m.copy()
    if flip_x180: m.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [1, 0, 0]))
    m.apply_translation(-np.array([(m.bounds[0][0] + m.bounds[1][0]) / 2, (m.bounds[0][1] + m.bounds[1][1]) / 2, m.bounds[0][2]]))
    return m

def build(log=print):
    base_f, shell_f, clip_f = P.part('base'), P.part('shell'), P.part('clip')
    for f in (base_f, shell_f, clip_f, P.b('screen_frame.npy'), P.b('latch_frames.npy')):
        if not os.path.exists(f): raise SystemExit(f'missing {os.path.relpath(f, P.HERE)}: build the parts first (python build_all.py)')
    base, shell = trimesh.load(base_f), trimesh.load(shell_f)
    os.makedirs(OUT_DIR, exist_ok=True)
    for f in os.listdir(OUT_DIR):
        if f.endswith('.stl'): os.remove(os.path.join(OUT_DIR, f))
    made = []
    def save(name, m, note):
        path = os.path.join(OUT_DIR, name + '.stl'); m.export(path)
        log(f'  {name}.stl: {abs(m.volume)/1000:.1f} cm3, {np.ptp(m.vertices[:, 0]):.0f} x {np.ptp(m.vertices[:, 1]):.0f} x {np.ptp(m.vertices[:, 2]):.0f} mm')
        made.append((name, note, abs(m.volume) / 1000, m.bounds[1] - m.bounds[0]))

    # ---- 1. one hip pocket (rear middle one): servo seat, tab screws, bearing seat, cable slots ----
    f = P.POCKET_FRAMES[1]; u = np.array([*f['u'], 0.0]); u /= np.linalg.norm(u)
    M = frame(u, np.array([-u[1], u[0], 0.0]), np.array([0, 0, 1.0]), [*f['b'], 0.0])
    z_top = P.POCKET_TOP_Z
    pocket = cut(base, M, (-60, -17, -1), (34, 17, z_top + 1))
    save('test_hip_pocket', on_bed(pocket), 'hip_pocket')

    # ---- 2. the screen ring (printed lip down, opening up) ----
    C0, AX, VUP, UY, (t_face, r_out, t_vis) = np.load(P.b('screen_frame.npy'))
    M = frame(UY, VUP, AX, C0)
    ring_back = t_face - 1.2 - P.SCREEN['module_t'] - 5.0      # same as screen_support.py (LIP = 1.2, REAR = 5)
    ring = cut(base, M, (0, 0, ring_back - 0.05), (0, 0, t_face + 1.0), cylinder=r_out + 0.5)
    save('test_screen_ring', on_bed(ring, flip_x180=True), 'screen_ring')

    # ---- 3. one shell clip: seat in the base, matching bit of shell, the clip itself ----
    m0, t, n = [np.array(v) for v in np.load(P.b('latch_frames.npy'))[0].reshape(3, 2)]
    t3, ez = np.array([*t, 0.0]), np.array([0, 0, 1.0])
    n3 = np.array([*n, 0.0])
    if np.dot(np.cross(t3, ez), n3) < 0: t3 = -t3          # right-handed local frame: x = along the wall, y = up, z = outward
    M = frame(t3, ez, n3, [*m0, 0.0])
    seat = cut(base, M, (-16, -1, -14), (16, 36, 3))
    seat.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))    # height becomes up
    save('test_clip_seat', on_bed(seat), 'clip_seat')
    z_hook = P.LATCH['z_hook']
    panel = cut(shell, M, (-16, 4.9, -1), (16, z_hook + 13, 4.5))     # down to the shell's lower edge: it rests on the plate of the seat piece
    save('test_clip_shell_window', on_bed(panel), 'clip_window')
    clip = trimesh.load(clip_f); shutil.copy(clip_f, os.path.join(OUT_DIR, 'test_clip.stl'))
    log(f'  test_clip.stl: copy of {os.path.basename(clip_f)}')
    made.append(('test_clip', 'clip', abs(clip.volume) / 1000, clip.bounds[1] - clip.bounds[0]))

    write_contents(made)
    return [os.path.join(OUT_DIR, n + '.stl') for n, *_ in made]

NOTES = {
 'hip_pocket': ('Print it like the base: plate on the bed, supports in the pocket.',
                ['the DS3218 slides in **from below**, no force, no wobble (pocket 20.4 x 41 mm with the default clearance)',
                 'its 4 tab screws bite in the 2.5 mm pilot holes (M3, depth 10)',
                 'a 695ZZ bearing presses into the 13.1 mm seat from the top, and spins free',
                 'the servo shaft passes the 6.8 mm hole; the connector passes the open cable slot and the oblong slot in the plate']),
 'screen_ring': ('Printed lip down, the opening faces up.',
                 ['the GC9A01 module drops in from the back, glass against the lip, without play and without forcing',
                  'the ribbon sits in the side notch', 'the visible window is not cut by the lip',
                  'the screen plug (stl/screen_plug.stl, cut side toward the ribbon) pushes in behind the module and holds it']),
 'clip_seat': ('Printed upright, like the base.',
               ['the clip drops in from above, hook outward, into the blind slot just outside the low wall, down to its bottom',
                'it is a tight fit across its thickness (0.08 mm per side), that is what holds it: too tight, sand the clip lightly; too loose, a drop of glue',
                'across its width the clip is 0.5 mm narrower than the slot: printed on its side, its width comes out wide',
                'the low wall is flush with the slot and guides the clip in; pressing the hook flexes the blade above it and it springs back']),
 'clip_window': ('Printed flat.',
                 ['it goes down to the real lower edge of the shell: with the clip in the seat piece, slide it down outside the wall until it',
                  'rests on the plate; it clicks at the bottom and the hook shows through the window, flush',
                  'pressing the hook flexes it and it springs back']),
 'clip': ('Print it lying on its side (L profile flat on the bed), no support. Never upright.', []),
}

def write_contents(made):
    lines = ['# Test pieces', '',
             'Cut from the real parts with your current settings (`python cad/test_pieces.py`). Print them in minutes',
             'to check a fit before printing the base or the shell. Change a clearance in the generator, rebuild, regenerate.', '']
    for name, key, vol, ext in made:
        how, checks = NOTES[key]
        lines += [f'## {name}.stl', '', f'{vol:.1f} cm3, {ext[0]:.0f} x {ext[1]:.0f} x {ext[2]:.0f} mm. {how}', '']
        lines += [f'- {c}' for c in checks] + ([''] if checks else [])
    with open(os.path.join(OUT_DIR, 'CONTENTS.md'), 'w', encoding='utf-8', newline='\n') as fh: fh.write('\n'.join(lines))

if __name__ == '__main__':
    build()
