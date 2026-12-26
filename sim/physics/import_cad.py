# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
import_cad.py -- imports the real parts of the body (body/) into the link frames of
the simulator.

Run from the repo root, after a full build of the body (it needs body/build/):
    python sim/physics/import_cad.py      -> writes sim/physics/meshes/

Source: the STLs of the generator (versions of body/cad/versions.json) and the transforms
of body/cad/assembly.py, replicated here without loading the full assembly.

Link frames (same conventions as urdf_gen.py, metres in the OBJ, mm everywhere else):
  body  : origin = body centre at the height of the femur axes (= underside of the plate),
          X = front, Y = left, Z = up. Base + shell + clips + bezel + the 6 hip servos.
  coxa  : origin = hip axis at the femur-axis height, X = outward along the leg, Z = up.
          Coxa part (coxa_ds3218) + femur servo.
  femur : origin = femur (knee) axis, X = toward the ankle axis (femur horizontal at 0),
          Z = up. Femur part + tibia servo.
  tibia : origin = ankle axis, X = along the straight line ankle -> foot BALL CENTRE (the
          kinematic tibia of ik.py), in the leg plane. Tibia part + TPU cap.
The right legs are the left ones mirrored (Y -> -Y in the link frame), like the CAD.

Reference pose of the CAD (= the horn mounting pose, see calibration/bringup.py):
femur horizontal, tibia blade at a right angle to the femur.
"""

import json
import os
import sys

import numpy as np
import trimesh
from trimesh.transformations import rotation_matrix as RM

HERE = os.path.dirname(os.path.abspath(__file__))
BODY_DIR = os.path.join(os.path.dirname(os.path.dirname(HERE)), "body")
OUT_DIR = os.path.join(HERE, "meshes")

# Masses (kg). Printed parts: volume x density x solid fraction (walls + infill), ESTIMATE.
# Servos: manufacturer weights. Electronics + battery: ESTIMATE, to replace by weighing.
PRINT_DENSITY_G_CM3 = 1.25
PRINT_SOLID_FRACTION = 0.6
DS3218_KG = 0.060
ELECTRONICS_KG = 0.55      # Pi + ESP32 + 2 PCA9685 + buck + screen + camera + battery + wiring (estimate)


def _cad():
    sys.path.insert(0, os.path.join(BODY_DIR, "cad"))
    import params as P          # noqa: E402  (generator parameters, read-only)
    return P


def _T(R3=np.eye(3), t=(0, 0, 0)):
    M = np.eye(4)
    M[:3, :3] = R3
    M[:3, 3] = t
    return M


def leg_chain(P, phi=0.0, psi=0.0):
    """Transforms of assembly.py for the front-left leg (pocket 4, L1) at femur lift phi and
    knee bend psi (deg). Returns the part matrices (CAD world) and the joint points."""
    A_TIB = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1.]])
    Rz180 = RM(np.pi, [0, 0, 1])
    HY, ZC = getattr(P, "COXA_HY", -8.05), P.COXA_Z
    KY = getattr(P, "KNEE_Y", 30.0)   # knee axis in the coxa frame
    Y_P = 18.5
    Y_T = Y_P - P.FEMUR_LENGTH
    f = P.POCKET_FRAMES[4]
    b = np.array(f["b"], float)
    U = np.array(f["u"], float)
    U /= np.linalg.norm(U)
    N = np.array([-U[1], U[0]])
    a = np.arctan2(U[1], U[0]) - np.pi / 2
    M_coxa = _T(t=[b[0], b[1], ZC]) @ RM(a, [0, 0, 1]) @ _T(t=[0, -HY, 0])
    M_fem = M_coxa @ _T(t=[0, KY, -10]) @ RM(np.radians(phi), [1, 0, 0]) @ Rz180 @ _T(t=[0, -Y_P, 0])
    M_tib = M_fem @ _T(t=[0, Y_T, 0]) @ RM(np.radians(psi), [1, 0, 0]) @ _T(A_TIB)
    M_s_coxa = _T(np.c_[[N[0], N[1], 0.], [0, 0, -1.], [-U[0], -U[1], 0.]], [b[0], b[1], 0])
    M_s_fem = M_coxa @ _T(np.c_[[0, -1, 0.], [1, 0, 0], [0, 0, 1]], [10.0, KY, -10])   # tab seat of coxa_ds3218
    M_s_tib = M_fem @ _T(np.c_[[0, 0, 1.], [1, 0, 0], [0, 1, 0]], [10.0, Y_T, 0])
    pt = lambda M, v: (M @ np.r_[v, 1.0])[:3]
    return dict(U=U, hip=np.r_[b, 0.0], knee=pt(M_coxa, [0, KY, -10]), ankle=pt(M_fem, [0, Y_T, 0]),
                M_coxa=M_coxa, M_fem=M_fem, M_tib=M_tib,
                M_s_coxa=M_s_coxa, M_s_fem=M_s_fem, M_s_tib=M_s_tib)


def foot_geometry(P):
    """Foot ball centre in the CAD tibia frame and its radius (tibia_geom.py: FOOT_X, FOOT_R,
    Z_TIP; params.CAP: TPU wall + sensor clearance)."""
    sys.path.insert(0, os.path.join(BODY_DIR, "cad"))
    import tibia_geom as TG     # noqa: E402
    ball_x = float(TG.FOOT_X)                       # -50: the foot is offset OUTWARD (the hook)
    ball_z = float(TG.Z_TIP + TG.FOOT_R)            # -155
    radius = float(TG.FOOT_R + P.CAP["sensor_clr"] + P.CAP["wall"])   # 10 + 0.5 + 2 = 12.5
    return ball_x, ball_z, radius


def link_frames(P, ch, ball_tib_cad):
    """World (CAD) matrices of the coxa / femur / tibia link frames at the reference pose."""
    angU = np.arctan2(ch["U"][1], ch["U"][0])
    Rz = RM(angU, [0, 0, 1])
    L_coxa = _T(t=ch["hip"]) @ Rz
    L_fem = _T(t=ch["knee"]) @ Rz
    ball_w = (ch["M_tib"] @ np.r_[ball_tib_cad, 1.0])[:3]
    d = ball_w - ch["ankle"]
    down = np.arctan2(-d[2], float(np.dot(d[:2], ch["U"])))       # line below the horizontal
    L_tib = _T(t=ch["ankle"]) @ Rz @ RM(down, [0, 1, 0])           # +rot about Y tips X down
    return L_coxa, L_fem, L_tib, ball_w, float(np.degrees(down))


def link_meshes(simplify_mm=0.0):
    """Left-leg links + body as trimesh objects in their link frames (mm). simplify_mm > 0
    decimates with manifold3d (0 = exact meshes, for the collision sweeps)."""
    P = _cad()
    L = lambda name: trimesh.load(P.part(name))
    ch = leg_chain(P)
    bx, bz, radius = foot_geometry(P)
    L_coxa, L_fem, L_tib, ball_w, down_deg = link_frames(P, ch, np.array([bx, 0.0, bz]))
    inv = np.linalg.inv
    ds = trimesh.load(P.b("servo_ds3218.stl"))

    def placed(m, M):
        g = m.copy()
        g.apply_transform(M)
        return g

    parts = {
        "coxa": [placed(L("coxa_ds3218"), inv(L_coxa) @ ch["M_coxa"]), placed(ds, inv(L_coxa) @ ch["M_s_fem"])],
        "femur": [placed(L("femur"), inv(L_fem) @ ch["M_fem"]), placed(ds, inv(L_fem) @ ch["M_s_tib"])],
        "tibia": [placed(L("tibia"), inv(L_tib) @ ch["M_tib"]), placed(L("cap_tpu"), inv(L_tib) @ ch["M_tib"])],
    }
    # body: base + shell + clips + bezel + the 6 hip servos, centred on (CX, CY)
    to_body = _T(t=[-P.CX, -P.CY, 0.0])
    body = [placed(L("base"), to_body), placed(L("shell"), to_body),
            placed(trimesh.load(P.b("clips_placed.stl")), to_body)]
    for i, f in enumerate(P.POCKET_FRAMES):
        b = np.array(f["b"], float)
        U = np.array(f["u"], float)
        U /= np.linalg.norm(U)
        N = np.array([-U[1], U[0]])
        M_s = _T(np.c_[[N[0], N[1], 0.], [0, 0, -1.], [-U[0], -U[1], 0.]], [b[0], b[1], 0])
        body.append(placed(ds, to_body @ M_s))
    parts["body"] = body

    masses = {
        "body": sum(m.volume for m in body[:3]) * 1e-6 * PRINT_DENSITY_G_CM3 * PRINT_SOLID_FRACTION
                + 6 * DS3218_KG + ELECTRONICS_KG,
        "coxa": parts["coxa"][0].volume * 1e-6 * PRINT_DENSITY_G_CM3 * PRINT_SOLID_FRACTION + DS3218_KG,
        "femur": parts["femur"][0].volume * 1e-6 * PRINT_DENSITY_G_CM3 * PRINT_SOLID_FRACTION + DS3218_KG,
        "tibia": sum(m.volume for m in parts["tibia"]) * 1e-6 * PRINT_DENSITY_G_CM3 * PRINT_SOLID_FRACTION,
    }
    meshes = {k: trimesh.util.concatenate(v) for k, v in parts.items()}
    if simplify_mm > 0:
        import manifold3d as mf
        for k, m in meshes.items():
            out = []
            for piece in parts[k]:
                mm = mf.Manifold(mf.Mesh(vert_properties=np.asarray(piece.vertices, np.float32),
                                         tri_verts=np.asarray(piece.faces, np.uint32)))
                s = mm.simplify(simplify_mm).to_mesh()
                out.append(trimesh.Trimesh(np.asarray(s.vert_properties)[:, :3], np.asarray(s.tri_verts)))
            meshes[k] = trimesh.util.concatenate(out)

    # Hip mounts in the IK frame (X front, Z left): from the CAD pockets, body-centred
    mounts = {}
    for f, label in zip(P.POCKET_FRAMES, ("R3", "R2", "L2", "R1", "L1", "L3")):
        b = np.array(f["b"], float) - [P.CX, P.CY]
        mounts[label] = [round(float(b[0]), 3), round(float(b[1]), 3),
                         round(float(np.degrees(np.arctan2(f["u"][1], f["u"][0]))), 3)]
    ball_tib = (inv(L_tib) @ np.r_[ball_w, 1.0])[:3]
    info = {
        "source": {"versions": {k: P.VERSIONS[k] for k in
                                                      ("base", "shell", "coxa_ds3218", "femur", "tibia", "cap_tpu")}},
        "coxa_length": float(np.dot(ch["knee"][:2] - ch["hip"][:2], ch["U"])),
        "femur_length": float(np.linalg.norm(ch["ankle"] - ch["knee"])),
        "tibia_blade": float(P.TIBIA_LENGTH),
        "foot_ball_tibia_cad": [bx, bz],
        "foot_radius": radius,
        "tibia_length_to_ball": float(np.linalg.norm(ball_w - ch["ankle"])),
        "tibia_line_offset_deg": float(np.degrees(np.arctan2(-bx, -bz))),
        "tibia_line_down_at_ref_deg": down_deg,
        "ball_in_tibia_link": [round(float(v), 4) for v in ball_tib],
        "mounts_ik": mounts,
        "masses_kg": {k: round(v, 4) for k, v in masses.items()},
        "com_mm": {k: [round(float(c), 2) for c in meshes[k].center_mass] if meshes[k].is_volume
                   else [round(float(c), 2) for c in meshes[k].centroid] for k in meshes},
    }
    return meshes, info


def _export_obj(mesh_mm, path, mirror_y=False):
    m = mesh_mm.copy()
    if mirror_y:
        m.apply_transform(np.diag([1.0, -1.0, 1.0, 1.0]))
        if m.volume < 0:                # recent trimesh versions already fix the winding of a reflection
            m.invert()                  # outward normals
    m.apply_scale(1e-3)                 # URDF works in metres
    m.export(path)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    meshes, info = link_meshes(simplify_mm=0.15)
    for k in ("coxa", "femur", "tibia"):
        _export_obj(meshes[k], os.path.join(OUT_DIR, f"{k}_L.obj"))
        _export_obj(meshes[k], os.path.join(OUT_DIR, f"{k}_R.obj"), mirror_y=True)
    _export_obj(meshes["body"], os.path.join(OUT_DIR, "body_cad.obj"))
    # Collision of the body in convex pieces (V-HACD of PyBullet), see urdf_gen.py
    import pybullet as p
    cid = p.connect(p.DIRECT)
    p.vhacd(os.path.join(OUT_DIR, "body_cad.obj"), os.path.join(OUT_DIR, "body_cad_col.obj"),
            os.path.join(OUT_DIR, "vhacd.log"), resolution=400000, maxNumVerticesPerCH=64, concavity=0.002)
    p.disconnect(cid)
    with open(os.path.join(OUT_DIR, "cad_info.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    for k, m in meshes.items():
        print(f"{k:6} {len(m.faces):6} faces  mass {info['masses_kg'][k]:.3f} kg")
    print(json.dumps({k: v for k, v in info.items() if k not in ("com_mm",)}, indent=1))


if __name__ == "__main__":
    main()
