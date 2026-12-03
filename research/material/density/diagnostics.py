"""Resolve each vetoed tap against a bounded native trace and a brute-force closest triangle oracle."""

import json, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
from analyze import effective, world
from oracle import Raw, read, save, linear
from check import DT, bary, MASK


def nearest(all_tri, p):
    a, b, c = all_tri.transpose(1, 0, 2)
    u = b - a
    v = c - a
    n = np.cross(u, v)
    den = (n * n).sum(1)
    s = (np.cross(p - a, v) * n).sum(1) / den
    t = (np.cross(u, p - a) * n).sum(1) / den
    d = np.linalg.norm(p - (a + s[:, None] * u + t[:, None] * v), axis=1)
    d[(s < 0) | (t < 0) | (s + t > 1)] = np.inf
    for x, y in ((a, b), (b, c), (c, a)):
        v = y - x
        f = np.clip(((p - x) * v).sum(1) / (v * v).sum(1), 0, 1)
        d = np.minimum(d, np.linalg.norm(p - (x + f[:, None] * v), axis=1))
    i = int(d.argmin())
    return i, float(d[i])


def breakdown(path):
    from fixtures import decode_glb
    import struct

    d, b = decode_glb(path)
    data = path.read_bytes()
    jslen = struct.unpack_from("<I", data, 12)[0]
    binsize = struct.unpack_from("<I", data, 20 + jslen)[0]
    views = d["bufferViews"]
    sem = {}
    pr = d["meshes"][0]["primitives"][0]
    for label, i in {**pr["attributes"], "indices": pr["indices"]}.items():
        a = d["accessors"][i]
        v = views[a["bufferView"]]
        sem[label] = dict(
            view=a["bufferView"],
            count=a["count"],
            component=a["componentType"],
            normalized=a.get("normalized", False),
            type=a["type"],
            stride=v.get("byteStride"),
            bytes=v["byteLength"],
        )
    images = [(im["bufferView"], views[im["bufferView"]]["byteLength"]) for im in d["images"]]
    used = {a["view"] for a in sem.values()} | {i for i, size in images}
    segments = sorted((v.get("byteOffset", 0), v.get("byteOffset", 0) + v["byteLength"]) for v in views)
    union = last = 0
    for start, end in segments:
        union += max(0, end - max(start, last))
        last = max(last, end)
    assert 28 + jslen + binsize == len(data)
    return dict(
        file=len(data),
        header_and_chunk_headers=28,
        json_chunk=jslen,
        bin_chunk=binsize,
        accessors=sem,
        views=[
            dict(id=i, offset=v.get("byteOffset", 0), bytes=v["byteLength"], consumed=i in used)
            for i, v in enumerate(views)
        ],
        images=images,
        unreferenced_views=sum(v["byteLength"] for i, v in enumerate(views) if i not in used),
        alignment_or_unclaimed=binsize - union,
    )


def run(src, dst, stage, report, work, native):
    import collections

    source, target, out = Raw(src), Raw(dst), Raw(stage / "diagnostic-only.glb")
    g = np.fromfile(stage / "p0.map", DT).reshape(512, 512)
    ch = read(stage / "p0.charts.json")
    a, uv, idx = effective(out)
    bitmap = out.image(idx)[0]
    xyz = world(source)
    suv = effective(source)[1]
    tri_pos = world(target)
    ids = np.where(np.isin(g["state"], [3, 4]))
    rr = g[ids]
    w = bary(rr, "tb", "tc")
    n = len(w)
    assert n == 49
    # Include the central witness, nearby edge and centroid, and valid taps from the witness.
    tests = [dict(id=int(id), bary=v.tolist(), diagnostic=True) for id, v in zip(rr["target"], w)]
    weights = np.array([0.1, 0.15, 0.75])
    q = weights @ uv[4113] * 512 - 0.5
    base = np.floor(q).astype(int)
    frac = q - base
    coords = np.array([base + [i, j] for j in (0, 1) for i in (0, 1)])
    rec = g[coords[:, 1], coords[:, 0]]
    tests.extend(
        [dict(id=4113, bary=z, diagnostic=True) for z in [weights.tolist(), [0.02, 0.49, 0.49], [1 / 3] * 3]]
    )
    tests.extend(
        dict(id=int(r["target"]), bary=bary(np.array([r]), "tb", "tc")[0].tolist(), diagnostic=True)
        for r in rec
    )
    save(work / "trace-requests.json", tests)
    rows = json.loads(
        subprocess.check_output([native, "trace", src, dst, work / "trace-requests.json"], timeout=60)
    )
    defects = read(dst.parent / "report.json")["intersections"]["original"]["details"]
    original_ix = source.primitive(0, 0)[0]
    edge_owners = collections.defaultdict(list)
    for f, verts in enumerate(xyz):
        for i, j in ((0, 1), (1, 2), (2, 0)):
            aa, bb = tuple(verts[i]), tuple(verts[j])
            order = (i, j) if aa <= bb else (j, i)
            edge_owners[tuple(sorted((aa, bb)))].append((f, tuple(original_ix[f, list(order)].tolist())))
    seams = set()
    neighbors = collections.defaultdict(set)
    for slots in edge_owners.values():
        if len(set(w for f, w in slots)) > 1:
            seams.update(f for f, _ in slots)
        for f, _ in slots:
            neighbors[f].update(k for k, _ in slots if k != f)
    diag = []
    for (y, x), r, z in zip(zip(*ids), rr, rows):
        p = np.array(z["world"])
        k, d = nearest(xyz, p)
        f = int(r["target"])
        mind = []
        for pair in defects:
            lo, hi = np.array(pair["world_overlap_aabb"])
            mind.append(float(np.linalg.norm(np.maximum(0, np.maximum(lo - p, p - hi)))))
        z.update(
            pixel=[int(x), int(y)],
            chart=int(r["chart"]),
            state=int(r["state"]),
            map_reason=int(r["reason"]),
            nearest_triangle=k,
            nearest_distance_m=d,
            nearest_on_uv_seam_face=k in seams,
            adjacent_triangles=sorted(neighbors[k]),
            nearest_defect_aabb_distance_m=min(mind),
            defect_aabb_pair=defects[int(np.argmin(mind))]["id"],
            exact_same_ordered_world_positions=bool(np.array_equal(tri_pos[f], xyz[k])),
        )
        diag.append(z)
    weights4 = np.array(
        [(frac[0] if i else 1 - frac[0]) * (frac[1] if j else 1 - frac[1]) for j in (0, 1) for i in (0, 1)]
    )
    taps = []
    color = np.zeros(4)
    for (x, y), wt, r, z in zip(coords, weights4, rec, rows[-4:]):
        byte = bitmap[y, x]
        val = byte / 255.0
        val[:3] = linear(val[:3])
        color += val * wt
        taps.append(
            dict(
                x=int(x),
                y=int(y),
                weight=float(wt),
                rgba8=byte.tolist(),
                state=int(r["state"]),
                chart=int(r["chart"]),
                padding=r["state"].item() == 5,
                trace=z,
            )
        )
    ref = target.color(0, 0, [4113], weights[None, :])[0]
    actual = out.color(0, 0, [4113], weights[None, :])[0]
    np.testing.assert_allclose(actual, color, atol=1e-12)
    assert abs(color[3] - 0.4113803782) < 1e-8
    # Distance from point to actual boundary of chart 9, in raster pixel units.
    edges = collections.Counter()
    for face in uv[np.array(ch) == 9] * 512:
        for i, j in ((0, 1), (1, 2), (2, 0)):
            edges[tuple(sorted((tuple(face[i]), tuple(face[j]))))] += 1
    seg = np.array([e for e, num in edges.items() if num == 1])
    u, v = seg[:, 0], seg[:, 1]
    v = v - u
    pt = q + 0.5
    t = np.clip(((pt - u) * v).sum(1) / np.maximum(1e-30, (v * v).sum(1)), 0, 1)
    sample = dict(
        triangle=4113,
        chart=9,
        bary=weights.tolist(),
        target_uv=(pt / 512).tolist(),
        pixel_edge_xy=pt.tolist(),
        distance_chart_edge_px=float(np.linalg.norm(pt - u - t[:, None] * v, axis=1).min()),
        distance_nearest_unknown_center_px=float(cKDTree(np.column_stack(ids[::-1]) + 0.5).query(pt)[0]),
        taps=taps,
        trace=rows[n],
        neighborhood_trace=rows[n + 1 : n + 3],
        reference=ref.tolist(),
        observed=actual.tolist(),
        source_sha=source.sha,
        target_sha=target.sha,
        artifact_sha=out.sha,
    )
    save(report / "reports/sample-4113.json", sample)
    save(report / "reports/spatial-vetoes.json", diag)
    save(report / "reports/glb-size.json", dict(source=breakdown(src), lod0=breakdown(dst)))
    pic = Image.fromarray(bitmap).crop((118, 225, 145, 252)).resize((432, 432), Image.Resampling.NEAREST)
    from PIL import ImageDraw

    dr = ImageDraw.Draw(pic)
    for x, y in coords:
        dr.rectangle(
            ((x - 118) * 16, (y - 225) * 16, (x - 117) * 16 - 1, (y - 224) * 16 - 1),
            outline="yellow",
            width=1,
        )
    pic.save(report / "comparisons/sample-4113.png")
    Image.fromarray(MASK[g["state"]]).crop((118, 225, 145, 252)).resize(
        (432, 432), Image.Resampling.NEAREST
    ).save(report / "comparisons/sample-states.png")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
