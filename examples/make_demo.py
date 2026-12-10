"""Generate a demo torso with 'guts' (inner shell) and a small bump, as STL + OBJ."""
import sys
from pathlib import Path

import numpy as np
import trimesh


def torso(nt=60, nphi=72, height=500.0):
    t = np.linspace(0, 1, nt + 1)[1:-1]
    phi = np.linspace(0, 2 * np.pi, nphi, endpoint=False)
    f = np.sqrt(1 - np.abs(2 * t - 1) ** 6)
    s = 1 + 0.12 * np.exp(-((t - 0.68) / 0.1) ** 2) - 0.2 * np.exp(-((t - 0.4) / 0.09) ** 2)
    a, b = 95 * s * f, 65 * s * f
    R = np.stack([np.outer(a, np.cos(phi)), np.outer(b, np.sin(phi)), np.repeat((height * t)[:, None], nphi, 1)], -1)
    V = np.vstack([R.reshape(-1, 3), [[0, 0, 0]], [[0, 0, height]]])
    B, T = len(V) - 2, len(V) - 1
    ix = lambda i, j: i * nphi + (j % nphi)
    F = []
    for i in range(nt - 2):
        for j in range(nphi):
            F += [[ix(i, j), ix(i, j + 1), ix(i + 1, j)], [ix(i, j + 1), ix(i + 1, j + 1), ix(i + 1, j)]]
    for j in range(nphi):
        F += [[B, ix(0, j + 1), ix(0, j)], [T, ix(nt - 2, j), ix(nt - 2, j + 1)]]
    V = np.asarray(V, float)
    c = np.array([95.0, 0.0, 330.0])          # a small bump (a 'button') that would disturb the cutting
    d = np.linalg.norm(V - c, axis=1)
    n = V - np.array([0, 0, 0]) * 0
    n[:, 2] = 0
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-9)[:, None]
    V = V + n * (9 * np.exp(-(d / 9) ** 2))[:, None]
    return trimesh.Trimesh(V, F, process=False)


def main(out="examples"):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    body = torso()
    guts = trimesh.creation.icosphere(subdivisions=2, radius=40)
    guts.apply_translation([0, 0, 250])
    m = trimesh.util.concatenate([body, guts])
    m.export(out / "demo_torso.stl")
    m.export(out / "demo_torso.obj")
    print("wrote", out / "demo_torso.stl")


if __name__ == "__main__":
    main(*sys.argv[1:])
