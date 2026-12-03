"""Compare world-space faces and per-corner attributes independently of Blender or SDK vertex IDs."""

from collections import Counter
from itertools import permutations
import sys
import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from common import BASE, ROOT, ai_sources, native, read, save, digest

sys.path.insert(0, str(ROOT / "research/material"))
from oracle import Raw


def surface(path):
    model = Raw(path)
    xyz = []
    norm = []
    uv = []
    material = []
    for node, world in model.world.items():
        if "mesh" not in model.d["nodes"][node]:
            continue
        m = model.d["nodes"][node]["mesh"]
        for j, p in enumerate(model.d["meshes"][m]["primitives"]):
            p.setdefault("material", -1)
            _, a, mi = model.primitive(m, j)
            t = a["POSITION"]
            xyz.append(t @ world[:3, :3].T + world[:3, 3])
            normals = a.get("NORMAL", np.full_like(t, np.nan)) @ np.linalg.inv(world[:3, :3])
            norm.append(normals / np.maximum(1e-30, np.linalg.norm(normals, axis=-1, keepdims=True)))
            uv.append(a.get("TEXCOORD_0", np.full((*t.shape[:2], 2), np.nan)))
            material.extend([mi] * len(t))
    return tuple(map(np.concatenate, (xyz, uv, norm))), np.array(material)


def changes(first, second, tol):
    (old, uv, norm), m = surface(first)
    (new, v, n), mm = surface(second)
    d, idx = cKDTree(new.mean(1)).query(old.mean(1), k=2)
    reverse, source_for = cKDTree(old.mean(1)).query(new.mean(1), k=2)
    unique = (
        (d[:, 0] <= tol)
        & (d[:, 1] > tol)
        & (reverse[idx[:, 0], 1] > tol)
        & (source_for[idx[:, 0], 0] == np.arange(len(old)))
    )
    sid = np.where(unique)[0]
    dst = idx[sid, 0]
    if not len(sid):
        return dict(source=len(old), target=len(new), unique=0, unresolved=len(old))
    orders = np.array(list(permutations(range(3))))
    err = np.stack([np.linalg.norm(old[sid] - new[dst][:, perm], axis=2).max(1) for perm in orders], axis=1)
    which = np.argmin(err, axis=1)
    used = err[np.arange(len(sid)), which] <= tol
    sid, dst, which = sid[used], dst[used], which[used]
    perm = orders[which]

    def reordered(a):
        return a[dst[:, None], perm]

    uv_dist = np.linalg.norm(uv[sid] - reordered(v), axis=2)
    normal_dist = np.arccos(np.clip((norm[sid] * reordered(n)).sum(2), -1, 1)) * 180 / np.pi

    def measured(a, threshold):
        valid = a[np.isfinite(a)]
        return dict(
            count=len(valid),
            above=int(sum(valid > threshold)),
            max=float(valid.max()) if len(valid) else None,
            p95=float(np.quantile(valid, 0.95)) if len(valid) else None,
        )

    return dict(
        source=len(old),
        target=len(new),
        unique=len(sid),
        unresolved=len(old) - len(sid),
        tolerance_world=tol,
        world_corner=measured(np.linalg.norm(old[sid] - reordered(new), axis=2), 1e-6),
        uv0_corner=measured(uv_dist, 1e-5),
        shading_angle_deg=measured(normal_dist, 0.1),
        orientation_flips=int(np.isin(which, [1, 2, 5]).sum()),
        material_index_changes=int(sum(m[sid] != mm[dst])),
        missing_normals_before=bool(np.isnan(norm).all()),
        missing_normals_after=bool(np.isnan(n).all()),
    )


def clusters(a):
    xyz = a["local"]
    faces = a["triangles"]
    n = len(xyz)
    edges = np.column_stack((faces.ravel(), faces[:, [1, 2, 0]].ravel()))
    graph = coo_matrix((np.ones(len(edges)), edges.T), shape=(n, n)).tocsr()
    nc, label = connected_components(graph, directed=False)
    pairs = cKDTree(xyz).query_pairs(1e-4, output_type="ndarray")
    idx = np.unique(xyz, axis=0, return_inverse=True)[1]
    signatures = [set() for _ in xyz]
    norms = [set() for _ in xyz]
    mats = [set() for _ in xyz]
    uv = a["uv"]
    split = a["normal"]
    slots = a["material"]
    for f, tri in enumerate(faces):
        for j, v in enumerate(tri):
            signatures[v].add(tuple(uv[:, f, j].ravel()))
            norms[v].add(tuple(np.round(split[f, j], 5)))
            mats[v].add(int(slots[f]))
    equal = idx[pairs[:, 0]] == idx[pairs[:, 1]]

    def different(seq):
        return sum(seq[x] != seq[y] for x, y in pairs)

    return dict(
        components=nc,
        vertices=n,
        unique_exact_positions=len(set(idx)),
        candidate_pairs=len(pairs),
        exact_pairs=int(sum(equal)),
        near_nonexact_pairs=int(sum(~equal)),
        across_import_components=int(sum(label[pairs[:, 0]] != label[pairs[:, 1]])),
        differing_uv_sets=different(signatures),
        differing_shading_sets=different(norms),
        differing_material_sets=different(mats),
    )


def compact_scan(s):
    return {
        k: s[k]
        for k in (
            "status",
            "complete",
            "confirmed",
            "semantic_unknown",
            "degenerate_faces",
            "remaining_source_forbidden",
            "numerically_ambiguous",
            "new_forbidden",
            "new_uncertain",
            "types",
        )
    }


def diagnostic(source, variant):
    ins = native("inspect", variant)
    scan = native("intersections", variant)["original"]
    try:
        q = native("quality", source, variant)
    except ValueError as e:
        q = {"unavailable": str(e)}
    return dict(
        sha=digest(variant),
        size=variant.stat().st_size,
        stats=ins["metrics"],
        analysis=[{k: v for k, v in p.items() if k != "boundary_regions"} for p in ins["analysis"]],
        intersections=compact_scan(scan),
        native_quality=q,
    )


def collect():
    sources = ai_sources()
    sources.update({n: BASE / "negative" / (n + ".glb") for n in ("gap", "layers")})
    results = {}
    for name, src in sources.items():
        d = BASE / "repair" / name
        meta = read(d / "blender.json")
        paths = {"A": src, **{k: d / (k + ".glb") for k in "BCD"}}
        e = BASE / "ai" / name / "independent/source_repaired.glb"
        if not e.exists():
            from common import CLI, run

            if not (d / "negative-sdk/report.json").exists():
                run(
                    [CLI, "optimize", src, "--levels", "1", "--out", d / "negative-sdk"],
                    d / "negative-sdk.log",
                    codes=(0, 2, 4),
                )
            e = d / "negative-sdk/source_repaired.glb"
        paths["E"] = e
        local = np.load(d / "B-0.npz")
        scale = np.linalg.svd(np.array(meta["objects"][0]["matrix_world"])[:3, :3], compute_uv=False)
        tol = max(1e-6, 0.00011 * max(scale))
        job = dict(
            blender=meta,
            world_distance_range_m=(0.0001 * scale[[2, 0]] * meta["scale_length"]).tolist(),
            pairs=clusters(local),
            stages={k: diagnostic(src, v) for k, v in paths.items()},
            transitions={x + y: changes(paths[x], paths[y], tol) for x, y in ("AB", "BC", "CD", "AE")},
            downstream={},
        )
        job["memory_topology"] = {}
        for tag in "BCD":
            a = np.load(d / f"{tag}-0.npz")
            tri = a["triangles"]
            pos = a["world"]
            slots = a["material"]
            edges = np.sort(np.column_stack([tri.ravel(), tri[:, [1, 2, 0]].ravel()]), axis=1)
            unique_edges, occ = np.unique(edges, axis=0, return_counts=True)
            graph = coo_matrix((np.ones(len(edges)), edges.T), shape=(len(pos), len(pos))).tocsr()
            classes = np.unique(slots)
            gap = None
            if len(classes) == 2:
                left = pos[np.unique(tri[slots == classes[0]])]
                right = pos[np.unique(tri[slots == classes[1]])]
                gap = float(cKDTree(left).query(right)[0].min())
            job["memory_topology"][tag] = dict(
                connected=connected_components(graph, directed=False, return_labels=False),
                boundary=int(sum(occ == 1)),
                nonmanifold=int(sum(occ > 2)),
                material_faces={str(k): int(sum(slots == k)) for k in classes},
                nearest_vertices_across_material_m=gap,
            )
        for k in "BCDE":
            pack = d / ("sdk-" + k)
            if not (pack / "report.json").is_file():
                continue
            r = read(pack / "report.json")
            pr = read(pack / "protection.json") if (pack / "protection.json").exists() else {}
            job["downstream"][k] = dict(
                status=r["status"],
                lods=r["accepted_lods"],
                repair=r["repair"]["actions"],
                protection={
                    f: pr.get(f)
                    for f in (
                        "replay_supported",
                        "protected_area_fraction",
                        "protected_faces",
                        "protected_vertices",
                        "fully_locked_faces",
                    )
                },
                warnings=r["warnings"],
                timing=read(pack.with_suffix(".timing.json")),
            )
        if (d / "visual/visual_report.json").exists():
            job["visual"] = read(d / "visual/visual_report.json")["comparisons"]
        results[name] = job
        print(name, job["pairs"], flush=True)
    save(BASE / "repair-results.json", results)


if __name__ == "__main__":
    collect()
