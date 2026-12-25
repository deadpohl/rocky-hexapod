# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Draws assets/iris.jpg, the iris of the realistic eye skin (skins.py): entirely
generated, no photo. White around it, pupil in the middle.
Usage: python make_iris.py [seed]   (needs numpy and Pillow)"""
import os
import sys

import numpy as np
from PIL import Image

SIZE, SS = 554, 2                     # output size, supersampling
R_IRIS, R_PUPIL = 0.395, 0.135        # fractions of the image width


def ring_noise(rng, theta, r, n_theta, n_r):
    """Smooth noise, periodic in theta: n_theta cells around, n_r along the radius."""
    g = rng.random((n_r + 2, n_theta))
    a, b = (theta / (2 * np.pi) % 1.0) * n_theta, np.clip(r, 0, 1) * n_r
    i, j = np.floor(a).astype(int), np.floor(b).astype(int)
    u, v = a - i, b - j
    u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
    i0, i1 = i % n_theta, (i + 1) % n_theta
    return ((g[j, i0] * (1 - u) + g[j, i1] * u) * (1 - v) + (g[j + 1, i0] * (1 - u) + g[j + 1, i1] * u) * v)


def smooth(x, lo, hi):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def draw(seed=7):
    rng = np.random.default_rng(seed)
    n = SIZE * SS
    y, x = (np.mgrid[0:n, 0:n] + 0.5) / n - 0.5
    d, th = np.hypot(x, y), np.arctan2(y, x)
    r = (d - R_PUPIL) / (R_IRIS - R_PUPIL)                 # 0 = pupil edge, 1 = outer edge
    wav = th + 0.05 * (ring_noise(rng, th, r, 24, 4) - 0.5)
    fibres = (0.5 * ring_noise(rng, wav, r, 170, 3) + 0.3 * ring_noise(rng, wav, r, 340, 5)
              + 0.2 * ring_noise(rng, wav, r, 70, 2))
    fibres = smooth(fibres, 0.25, 0.75)
    # amber near the pupil, blue-grey outside, with an uneven border between them
    edge = 0.42 + 0.30 * (ring_noise(rng, th, r, 38, 1) - 0.5)
    k = smooth(r, edge - 0.17, edge + 0.17)[..., None]
    amber = np.array([96, 44, 12]) + fibres[..., None] * np.array([134, 92, 42])
    blue = np.array([38, 62, 84]) + fibres[..., None] * np.array([118, 122, 116])
    col = amber * (1 - k) + blue * k
    crypts = smooth(ring_noise(rng, th, r, 60, 7), 0.70, 0.92) * smooth(r, 0.12, 0.3) * (1 - smooth(r, 0.7, 0.9))
    col *= (1 - 0.55 * crypts)[..., None]
    col *= (0.45 + 0.55 * smooth(r, 0.0, 0.14))[..., None]          # darker at the pupil edge
    col *= (1 - 0.72 * smooth(r, 0.80, 1.0))[..., None]             # dark outer ring
    px = 1.5 / SIZE
    col *= smooth(d, R_PUPIL - px, R_PUPIL + px)[..., None]
    out = smooth(d, R_IRIS - 3 * px, R_IRIS + 3 * px)[..., None]
    col = col * (1 - out) + 255.0 * out
    hx, hy, hr = -0.145, -0.14, 0.032                               # highlight
    h = (1 - smooth(np.hypot(x - hx, y - hy), hr * 0.7, hr * 1.2))[..., None]
    col = col * (1 - h) + 252.0 * h
    im = Image.fromarray(np.clip(col, 0, 255).astype(np.uint8))
    return im.resize((SIZE, SIZE), Image.LANCZOS)


if __name__ == "__main__":
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "iris.jpg")
    draw(int(sys.argv[1]) if len(sys.argv) > 1 else 7).save(path, quality=92)
    print("iris:", path)
