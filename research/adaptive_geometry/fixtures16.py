"""Independent deterministic validation surfaces; no owner data."""

import sys
import trimesh
import numpy as np
from bench import WORK, ROOT

sys.path[:0] = [str(ROOT / "research/reconstruction"), str(ROOT / "research/material")]
from mesh_io import write
from fixtures import accessor, decode_glb, save
from fixture import grid


def textured(path):
    # Duplicate UV endpoints on both toroidal cycles, retaining exact positions.
    grid(path, size=2)
    d, blob = decode_glb(path)
    b = bytearray(blob)
    xyz = []
    uv = []
    norm = []
    tri = []
    n, m = 64, 32
    for i in range(n + 1):
        for j in range(m + 1):
            t = 2 * np.pi * (i % n) / n
            p = 2 * np.pi * (j % m) / m
            u = np.array([np.cos(t), np.sin(t), 0.0])
            v = u * np.cos(p) + [0, 0, np.sin(p)]
            xyz.append(u + 0.3 * v)
            norm.append(v)
            uv.append([i / n, j / m])
            if i < n and j < m:
                a = i * (m + 1) + j
                c = a + m + 1
                tri.extend([a, c, c + 1, a, c + 1, a + 1])
    pr = dict(
        attributes=dict(
            POSITION=accessor(d, b, xyz, position=True),
            NORMAL=accessor(d, b, norm),
            TEXCOORD_0=accessor(d, b, uv),
        ),
        indices=accessor(d, b, tri, indices=True),
        material=0,
    )
    d["meshes"][0]["primitives"] = [pr]
    save(path, d, b)


def historic_fixture(name, path):
    if name == "sphere":
        write(path, trimesh.creation.icosphere(subdivisions=4))
    else:
        grid(path, size=32, curvature=0.09 if name == "relief" else 0, seam=name == "relief")


def generate():
    dest = WORK / "fixtures"
    dest.mkdir(parents=True, exist_ok=True)
    ell = trimesh.creation.icosphere(subdivisions=4)
    ell.apply_scale([1.22, 0.89, 0.75])
    write(dest / "ellipsoid.glb", ell)
    ring = trimesh.creation.torus(major_radius=1, minor_radius=0.30, major_sections=64, minor_sections=32)
    write(dest / "torus.glb", ring)
    curved = ell.copy()
    x, y, z = curved.vertices.T
    curved.vertices = curved.vertices * (1 + 0.13 * np.cos(3 * x) * np.sin(4 * y + z))[:, None]
    write(dest / "curvature.glb", curved)
    box = trimesh.creation.box()
    box = box.subdivide().subdivide().subdivide()
    write(dest / "hard.glb", box)
    thin = trimesh.creation.box(extents=[1, 1, 0.002])
    write(dest / "thin.glb", thin)
    partner = thin.copy()
    partner.apply_translation([0, 0, 0.00205])
    write(dest / "sheets.glb", trimesh.util.concatenate([thin, partner]))
    faulty = ell.copy()
    faulty.faces = np.vstack([ell.faces, ell.faces[:1]])
    write(dest / "damaged.glb", faulty)
    grid(dest / "groups.glb", size=16, two_materials=True, seam=True)
    textured(dest / "seam.glb")


if __name__ == "__main__":
    generate()
