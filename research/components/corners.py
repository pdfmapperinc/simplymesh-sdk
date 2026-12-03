"""Independent decoded corner witness, using the raw glTF accessor oracle."""

import hashlib
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "material"))
from oracle import Raw


def faces(asset, pi):
    p = asset.d["meshes"][0]["primitives"][pi]
    sem = sorted(p["attributes"])
    a = [asset.acc(p["attributes"][key]).astype("<f4") for key in sem]
    idx = (
        asset.acc(p["indices"]).reshape(-1, 3)
        if "indices" in p
        else np.arange(len(a[0])).reshape(-1, 3)
    )
    return sem, np.concatenate(a, axis=1)[idx], a[sem.index("POSITION")][idx]


def witness(source, candidate, report):
    a, b = Raw(source), Raw(candidate)
    assert a.d["nodes"] == b.d["nodes"] and a.d["scenes"] == b.d["scenes"]
    nodes = list(a.world)
    (mesh_node,) = [i for i in nodes if a.d["nodes"][i].get("mesh") == 0]
    mat = a.world[mesh_node]
    rows = []
    margin = report["graph"]["margin_world"]
    for pi in range(len(a.d["meshes"][0]["primitives"])):
        parts = [p for p in report["parts"] if p["primitive"] == pi]
        sx, src, xyz = faces(a, pi)
        sy, dst, dxyz = faces(b, pi)
        assert sx == sy
        owner = np.full(len(src), -1)
        for i, p in enumerate(parts):
            for start, num in p["source_face_runs"]:
                assert (owner[start : start + num] == -1).all()
                owner[start : start + num] = i
        assert (owner >= 0).all()
        total = 0
        src_hash = hashlib.sha256()
        dst_hash = hashlib.sha256()
        kept = 0
        for f, i in enumerate(owner):
            p = parts[i]
            if p["action"] == "preserve":
                src_hash.update(src[f].tobytes())
                dst_hash.update(dst[total].tobytes())
                kept += 1
                total += 1
            elif f == p["first_face"]:
                nf = p["after_triangles"]
                if p["protected_faces"]:
                    adjacent = set()
                    for edge in report["graph"]["edges"]:
                        if edge["a"] != edge["b"] and p["id"] in (edge["a"], edge["b"]):
                            adjacent.update([edge["a"], edge["b"]])
                    adjacent.discard(p["id"])

                    def near(triangles):
                        w = triangles.astype(float) @ mat[:3, :3].T + mat[:3, 3]
                        lo = w.min(axis=1)
                        hi = w.max(axis=1)
                        mask = np.zeros(len(w), dtype=bool)
                        for other in report["parts"]:
                            if other["id"] in adjacent:
                                delta = np.maximum(
                                    0,
                                    np.maximum(
                                        other["world_min"] - hi, lo - other["world_max"]
                                    ),
                                )
                                mask |= np.linalg.norm(delta, axis=1) <= margin
                        return mask

                    def oriented(tris):
                        return sorted(
                            min(np.roll(t, -j, axis=0).tobytes() for j in range(3))
                            for t in tris
                        )

                    old = oriented(src[owner == i][near(xyz[owner == i])])
                    new = oriented(
                        dst[total : total + nf][near(dxyz[total : total + nf])]
                    )
                    assert len(old) == p["protected_faces"] and old == new
                    for u, v in zip(old, new):
                        src_hash.update(u)
                        dst_hash.update(v)
                    kept += len(old)
                total += nf
        assert total == len(dst) and src_hash.digest() == dst_hash.digest()
        rows.append(
            dict(
                primitive=pi,
                unchanged_faces=kept,
                before=src_hash.hexdigest(),
                after=dst_hash.hexdigest(),
                streams=sx,
            )
        )
    return rows
