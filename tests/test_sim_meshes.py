# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Simulator meshes (sim/physics/meshes): faces must point outward, or the parts look inside out."""
import os

import numpy as np
import pytest

MESH_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sim", "physics", "meshes")


def signed_volume(name):
    """> 0 when the faces of a closed mesh point outward."""
    with open(os.path.join(MESH_DIR, name), encoding="utf-8") as f:
        rows = [line.split() for line in f]
    v = np.array([r[1:4] for r in rows if r and r[0] == "v"], float)
    t = v[np.array([[int(c.split("/")[0]) - 1 for c in r[1:4]] for r in rows if r and r[0] == "f"])]
    return np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6


@pytest.mark.parametrize("part", ["coxa", "femur", "tibia"])
def test_right_leg_mirrors_the_left_one_and_faces_outward(part):
    left, right = signed_volume(f"{part}_L.obj"), signed_volume(f"{part}_R.obj")
    assert left > 0
    assert right == pytest.approx(left, rel=1e-3)


def test_body_faces_outward():
    assert signed_volume("body_cad.obj") > 0
