"""Deterministic compound surfaces. Ground truth is supplied only to the test runner."""

from pathlib import Path
import sys
import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research/material"))
from fixtures import accessor, png_bytes, save, view


def grid():
    n = 17
    points = [
        [i / (n - 1) * 2 - 1, j / (n - 1) * 2 - 1, 0.0]
        for i in range(n)
        for j in range(n)
    ]
    faces = []
    for i in range(n - 1):
        for j in range(n - 1):
            a = i * n + j
            faces.extend([[a, a + n, a + 1], [a + 1, a + n, a + n + 1]])
    return trimesh.Trimesh(points, faces, process=False)


def shift(mesh, offset):
    duplicate = mesh.copy()
    duplicate.apply_translation(offset)
    return duplicate


def emit(path, pieces, normal_index=None):
    d = dict(
        asset={"version": "2.0"},
        scenes=[{"nodes": [0]}],
        scene=0,
        nodes=[{"mesh": 0, "translation": [0.75, -0.5, 0.125]}],
        meshes=[{"primitives": []}],
        buffers=[{}],
        bufferViews=[],
        accessors=[],
    )
    b = bytearray()
    if normal_index is not None:
        d["materials"] = [
            {"pbrMetallicRoughness": {"baseColorFactor": [0.6, 0.3, 0.15, 1]}},
            {
                "normalTexture": {"index": 0},
                "pbrMetallicRoughness": {"baseColorFactor": [0.1, 0.4, 0.8, 1]},
            },
        ]
        pixels = np.zeros((4, 4, 4), dtype=np.uint8)
        pixels[:] = [142, 117, 250, 255]
        pixels[::2, ::2, :2] = [103, 153]
        d["textures"] = [{"source": 0}]
        d["images"] = [
            {"mimeType": "image/png", "bufferView": view(d, b, png_bytes(pixels))}
        ]
    for i, mesh in enumerate(pieces):
        attr = {"POSITION": accessor(d, b, mesh.vertices, position=True)}
        p = dict(
            attributes=attr,
            indices=accessor(d, b, mesh.faces.reshape(-1), indices=True),
        )
        if normal_index is not None:
            p["material"] = int(i == normal_index)
            if i == normal_index:
                attr["NORMAL"] = accessor(d, b, mesh.vertex_normals)
                attr["TEXCOORD_0"] = accessor(
                    d, b, np.asarray(mesh.vertices)[:, :2] * 0.3 + 0.5
                )
        d["meshes"][0]["primitives"].append(p)
    save(path, d, b)


def generate_frames(dest):
    """Post-freeze controls: clean per-face UV charts and explicit tangent handedness."""
    from fixtures import decode_glb

    for name, mapped in (
        ("normalframe", trimesh.creation.box().subdivide().subdivide().subdivide()),
        ("affineframe", grid()),
    ):
        path = dest / (name + ".glb")
        partner = (
            trimesh.creation.icosphere(subdivisions=4)
            if name == "normalframe"
            else trimesh.creation.box()
        )
        emit(path, [shift(partner, [3, 0, 0]), mapped], 1)
        doc, blob = decode_glb(path)
        blob = bytearray(blob)
        pr = doc["meshes"][0]["primitives"][1]
        pos = []
        normals = []
        uv = []
        tangent = []
        indices = []
        rows = {}
        for face, n in zip(mapped.faces, mapped.face_normals):
            axis = int(np.argmin(abs(n)))
            t = np.eye(3)[axis]
            v = np.cross(n, t)
            for idx in face:
                pt = mapped.vertices[idx]
                key = (int(idx), tuple(n))
                if key not in rows:
                    rows[key] = len(pos)
                    pos.append(pt)
                    normals.append(n)
                    tangent.append([*t, 1])
                    uv.append([np.dot(pt, t) * 0.25 + 0.5, np.dot(pt, v) * 0.25 + 0.5])
                indices.append(rows[key])
        pr["attributes"] = {
            k: accessor(doc, blob, a, position=k == "POSITION")
            for k, a in (
                ("POSITION", pos),
                ("NORMAL", normals),
                ("TEXCOORD_0", uv),
                ("TANGENT", tangent),
            )
        }
        pr["indices"] = accessor(doc, blob, indices, indices=True)
        save(path, doc, blob)


def generate(dest, probe_candidate):
    dest.mkdir(parents=True, exist_ok=True)
    generate_frames(dest)
    ball = trimesh.creation.icosphere(subdivisions=4)
    box = trimesh.creation.box()
    sheet = grid()
    together = trimesh.util.concatenate
    emit(dest / "closed.glb", [together([ball, shift(box, [3, 0, 0])])])
    emit(dest / "open.glb", [sheet, shift(ball, [3, 0, 0])])
    emit(dest / "gap.glb", [together([box, shift(box, [1.006, 0, 0])])])
    emit(dest / "touch.glb", [box, shift(box, [1.0, 0, 0])])
    emit(dest / "cross.glb", [box, shift(box, [0.74, 0.15, 0.21])])
    bad = box.copy()
    bad.faces = np.vstack([bad.faces, bad.faces[:1]])
    emit(dest / "damaged.glb", [bad, shift(ball, [3, 0.3, 0])])
    emit(dest / "materials.glb", [shift(ball, [3, 0, 0]), box], 1)
    wall = trimesh.creation.annulus(r_min=0.960, r_max=1.0, height=1.4, sections=48)
    pts = wall.vertices.copy()
    inner = np.linalg.norm(pts[:, :2], axis=1) < 0.98
    pts[inner, 0] += 0.035
    wall.vertices = pts
    emit(dest / "wall.glb", [wall, shift(ball, [-3, 0.2, 0])])
    # Probe travels through a moved candidate face but fits inside its distance from the source.
    # Query all source triangles for this single target point using a bounded naive reference.
    result = trimesh.load(probe_candidate, force="mesh", process=False)
    tri = result.triangles
    for i in range(0, len(tri), 7):
        center = tri[i].mean(axis=0)
        nearest = trimesh.triangles.closest_point(
            ball.triangles, np.broadcast_to(center, (len(ball.faces), 3))
        )
        dist = np.linalg.norm(nearest - center, axis=1).min()
        if dist < 0.001:
            continue
        n = result.face_normals[i]
        t = tri[i, 1] - tri[i, 0]
        t /= np.linalg.norm(t)
        half = dist * 0.20
        probe = trimesh.Trimesh(
            [center - half * (n + t), center + half * n, center - half * (n - t)],
            [[0, 1, 2]],
            process=False,
        )
        emit(dest / "probe.glb", [ball, probe])
        emit(dest / "unsafe-probe.glb", [result, probe])
        return
    raise ValueError("No separated witness")


if __name__ == "__main__":
    generate(Path(sys.argv[1]), Path(sys.argv[2]))
