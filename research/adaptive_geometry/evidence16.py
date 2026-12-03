"""Summarize measured files and generate bounded read-only review witnesses."""

from pathlib import Path
import struct
import json
import sys
import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree
import trimesh
from bench import ROOT, WORK, MODELS, read, save, source, digest

sys.path[:0] = [
    str(ROOT / "research/material"),
    str(ROOT / "research/material/reliability"),
    str(ROOT / "research/geometry_benchmark"),
]
from oracle import Raw
from repair_metrics import surface
from reliability.evidence import plate


def layout(path):
    with path.open("rb") as f:
        f.seek(12)
        jl, kind = struct.unpack("<II", f.read(8))
        d = json.loads(f.read(jl))
        bl, kind = struct.unpack("<II", f.read(8))
    views = d["bufferViews"]
    uses = {}
    groups = []
    for mesh in d["meshes"]:
        for p in mesh["primitives"]:
            for key, idx in {
                **p["attributes"],
                **({"indices": p["indices"]} if "indices" in p else {}),
            }.items():
                a = d["accessors"][idx]
                i = a["bufferView"]
                uses.setdefault(i, set()).add(key)
                groups.append(
                    dict(
                        semantic=key,
                        component=a["componentType"],
                        normalized=a.get("normalized", False),
                        count=a["count"],
                        type=a["type"],
                        view=i,
                    )
                )
    images = d.get("images", [])
    textures = d.get("textures", [])
    materials = sorted({p["material"] for m in d["meshes"] for p in m["primitives"] if "material" in p})

    def bound(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k.lower().endswith("texture") and isinstance(v, dict) and "index" in v:
                    yield v["index"]
                yield from bound(v)
        if isinstance(node, list):
            for v in node:
                yield from bound(v)

    indices = {i for m in materials for i in bound(d["materials"][m])}
    active = {
        i
        for t in indices
        for i in [
            textures[t].get("source"),
            *(v.get("source") for v in textures[t].get("extensions", {}).values()),
        ]
        if i is not None
    }
    active_views = {images[i]["bufferView"] for i in active if "bufferView" in images[i]}
    resources = []
    with path.open("rb") as f:
        import hashlib

        for i in sorted(active_views):
            v = views[i]
            f.seek(28 + jl + v.get("byteOffset", 0))
            resources.append(hashlib.sha256(f.read(v["byteLength"])).hexdigest())
    return dict(
        file=path.stat().st_size,
        json=jl,
        bin=bl,
        geometry_view_bytes=sum(views[i]["byteLength"] for i in uses),
        active_image_bytes=sum(views[i]["byteLength"] for i in active_views),
        active_image_sha=resources,
        materials=d.get("materials", []),
        textures=textures,
        samplers=d.get("samplers", []),
        image_count=len(images),
        views=[dict(id=i, semantics=sorted(s), bytes=views[i]["byteLength"]) for i, s in uses.items()],
        accessors=groups,
    )


def candidate(d, method):
    return d / ("sdk/LOD0.glb" if method == "sdk" else "diagnostic.glb")


def xyz(path):
    v = surface(path)[0][0]
    Raw.acc.cache_clear()
    Raw.primitive.cache_clear()
    Raw.image.cache_clear()
    return v


def projected(tris, fields=None):
    # Oblique orthographic projection, depth-sorted; same camera for all panels.
    base = np.asarray(tris)
    pts = base @ np.array([[0.83, -0.3, 0.48], [0.55, 0.6, -0.58], [-0.12, 0.74, 0.65]])
    xy = pts[:, :, :2].copy()
    flat = xy.reshape(-1, 2)
    scale = 235 / max(1e-15, np.ptp(flat, axis=0).max())
    xy = (xy - (flat.max(0) + flat.min(0)) / 2) * scale
    xy[:, :, 0] += 128
    xy[:, :, 1] = 128 - xy[:, :, 1]
    img = Image.new("RGB", (256, 256), "#f2f1ed")
    draw = ImageDraw.Draw(img)
    for j in np.argsort(pts[:, :, 2].mean(1)):
        if fields is None:
            fill = (217, 227, 230)
            line = (51, 79, 91)
        else:
            t = np.clip(fields[j], 0, 1)
            fill = tuple(
                np.rint((1 - t) * np.array([34, 66, 118]) + t * np.array([255, 159, 44])).astype(int)
            )
            line = fill
        draw.polygon(list(map(tuple, xy[j])), fill=fill, outline=line)
    return img


def figure(archive):
    c = archive / "comparisons"
    frames = []
    wires = []
    professional = []
    for n in ("sphere", "cargo", "pet_bed", "metla"):
        refs = source(n)
        base = WORK / "cases" / n
        frame = next(iter(sorted(base.glob("*/visual/before/diagonal.png"))), None)
        if not frame:
            continue
        for m in (
            "original",
            "sdk",
            "decimate",
            "raw",
            *(("endpoints", "update") if n == "sphere" else ()),
        ):
            folder = base / (m + "-50")
            result = read(folder / "result.json") if m != "original" else None
            f = refs if m == "original" else candidate(folder, m)
            image = frame if m == "original" else next(folder.glob("visual/candidate-*/diagonal.png"), None)
            desc = n + " | " + m
            if result:
                desc += " " + ("fallback" if result.get("fallback") else result["status"])
            if not image:
                blank = Image.new("RGB", (256, 256), (241, 240, 237))
                ImageDraw.Draw(blank).text((40, 115), "No compatible output", fill="black")
                im = blank
            else:
                im = Image.open(image).convert("RGB")
            (frames if n == "sphere" else professional).append((desc, im))
            if f.is_file() and image:
                wires.append((desc, projected(xyz(f))))
    plate(c / "sphere-cycles.png", frames, 3)
    plate(c / "professional-cycles.png", professional, 4)
    plate(c / "wireframes.png", wires, 4)
    src = xyz(source("sphere"))
    up = xyz(WORK / "cases/sphere/update-50/diagnostic.glb")
    ep = xyz(WORK / "cases/sphere/endpoints-50/diagnostic.glb")
    assert up.shape == ep.shape
    # Both controls have identical output wedge ordering, independently check a one-to-one corner mapping.
    mapping = np.unique(np.concatenate((ep.reshape(-1, 3), up.reshape(-1, 3)), axis=1), axis=0)
    assert (
        len(mapping)
        == len(np.unique(ep.reshape(-1, 3), axis=0))
        == len(np.unique(up.reshape(-1, 3), axis=0))
    )
    displacement = np.linalg.norm(up - ep, axis=2).max(1)
    tree = cKDTree(src.mean(1))
    rad = np.linalg.norm(src - src.mean(1)[:, None], axis=2).max()

    def errors(mesh):
        pts = mesh.mean(1)
        dist, ids = tree.query(pts)
        candidates = tree.query_ball_point(pts, dist + rad + 1e-9)
        sizes = list(map(len, candidates))
        ids = np.concatenate(candidates)
        p = np.repeat(pts, sizes, axis=0)
        delta = trimesh.triangles.closest_point(src[ids], p) - p
        return np.minimum.reduceat(np.linalg.norm(delta, axis=1), np.r_[0, np.cumsum(sizes)[:-1]])

    diag = np.linalg.norm(np.ptp(src.reshape(-1, 3), axis=0))
    a = errors(ep) / diag
    b = errors(up) / diag
    plate(
        c / "placement-maps.png",
        [
            ("Movement | 0 to 0.012 diagonal", projected(up, displacement / (diag * 0.012))),
            ("Endpoints | center distance 0 to .0015", projected(ep, a / 0.0015)),
            ("Update | center distance 0 to .0015", projected(up, b / 0.0015)),
        ],
        3,
    )
    save(
        archive / "reports/map-samples.json",
        dict(
            diagonal=diag,
            count=len(up),
            max_displacement=float(displacement.max() / diag),
            endpoints_centroid_p95=float(np.percentile(a, 95)),
            update_centroid_p95=float(np.percentile(b, 95)),
            samples=[
                [j, float(displacement[j] / diag), float(a[j]), float(b[j])] for j in range(0, len(up), 37)
            ],
        ),
    )
    witnesses = []
    for j in range(0, len(up), 148):
        row = dict(
            index=j,
            endpoints=ep[j].tolist(),
            updated=up[j].tolist(),
            displacement_over_diagonal=float(displacement[j] / diag),
        )
        for key, mesh, expected in (("endpoint", ep, a), ("update", up, b)):
            point = mesh[j].mean(0)
            all_points = trimesh.triangles.closest_point(src, np.broadcast_to(point, (len(src), 3)))
            distance = np.linalg.norm(all_points - point, axis=1)
            i = int(np.argmin(distance))
            assert abs(distance[i] / diag - expected[j]) < 1e-12
            row[key + "_reference_face"] = src[i].tolist()
            row[key + "_closest_point"] = all_points[i].tolist()
            row[key + "_distance_over_diagonal"] = float(distance[i] / diag)
        witnesses.append(row)
    save(archive / "reports/displacement-witnesses.json", witnesses)
    from shutil import copyfile

    v = WORK / "cases/sphere/update-50/visual"
    copyfile(v / "before/diagonal.png", c / "sphere-original-diagonal.png")
    copyfile(next(v.glob("candidate-*/diagonal.png")), c / "sphere-update-diagonal.png")
    sets = [
        ("seam", "update-75"),
        ("torus", "update-75"),
        ("pet_bed", "sdk-50"),
        ("sheets", "sdk-50"),
        ("groups", "sdk-50"),
        ("damaged", "sdk-50"),
    ]
    panels = []
    for n, k in sets:
        d = WORK / "cases" / n / k / "visual"
        for title, f in (
            ("Reference", d / "before/diagonal.png"),
            (k, next(d.glob("candidate-*/diagonal.png"), None)),
        ):
            if f and f.exists():
                panels.append((n + " | " + title, Image.open(f).convert("RGB")))
    plate(c / "uv-lod-controls.png", panels, 4)


def collect(archive):
    byname = {}
    layouts = {}
    originals = {}
    for d in sorted((WORK / "cases").iterdir()):
        n = d.name
        src = source(n)
        z = layout(src)
        layouts[n] = {"original": z}
        cases = {}
        if (d / "input.json").exists():
            originals[n] = read(d / "input.json")
        for path in sorted(d.glob("*/result.json")):
            r = read(path)
            assert r["source_sha"] == digest(src)
            result = {k: v for k, v in r.items() if k != "reason"}
            if "reason" in r:
                result["reason"] = (
                    r["reason"].split("maximum resident set size")[0][:420].replace(str(ROOT), "<PROJECT>")
                )
            f = candidate(path.parent, r["method"])
            if "sha" in r:
                assert digest(f) == r["sha"]
                q = layout(f)
                layouts[n][path.parent.name] = q
                result["material_binding_identical"] = all(
                    q[k] == z[k] for k in ("materials", "textures", "samplers", "active_image_sha")
                )
                assert result["material_binding_identical"] or not r["pass_common"]
            rep = path.parent / "sdk/report.json"
            if rep.exists():
                data = read(rep)
                result["status_worker"] = data["status"]
                result["reasons_worker"] = data["errors"] + data["warnings"]
                result["repair_operations"] = data["repair"]["actions"]
                result["attempts"] = [
                    {
                        k: v
                        for k, v in a.items()
                        if k
                        in (
                            "strategy",
                            "target_triangles",
                            "triangles",
                            "locks",
                            "stop_reason",
                            "status",
                            "selection_reason",
                            "quality",
                        )
                    }
                    for c in data["lod_candidates"]
                    for p in c.get("primitives", [])
                    for a in p.get("attempts", [])
                ]
            cases[path.parent.name] = result
        byname[n] = cases
    prof = {n: rows for n, rows in byname.items() if (MODELS / (n + ".glb")).exists()}
    save(archive / "benchmarks/professional.json", prof)
    save(archive / "benchmarks/synthetic.json", {k: v for k, v in byname.items() if k not in prof})
    save(archive / "benchmarks/glb-bytes.json", layouts)
    save(archive / "reports/reference-scans.json", originals)
    save(
        archive / "benchmarks/selection.json",
        {d.parent.name: read(d) for d in (WORK / "select").glob("*/result.json")},
    )
    save(archive / "benchmarks/resources.json", read(WORK / "resources.json"))
    lods = {}
    for n, sub in (("pet_bed", "lods"), ("mauser", "lods-mauser")):
        lods[n] = {}
        for mode in ("independent", "staged"):
            d = WORK / sub / mode
            r = read(d / "report.json")
            lods[n][mode] = dict(
                lods=r["accepted_lods"],
                candidates=[
                    {
                        k: v
                        for k, v in q.items()
                        if k
                        in (
                            "lod",
                            "reason",
                            "status",
                            "working_surface",
                            "quality_reference",
                            "staged_skip_reason",
                            "metrics",
                            "decoded_quality",
                            "target_met",
                        )
                    }
                    for q in r["lod_candidates"]
                ],
                package_lod_bytes=sum(x["bytes"] for x in r["accepted_lods"]),
                performance=r["performance"],
                peak=r["resource_accounting"],
            )
    save(archive / "benchmarks/lods.json", lods)
    figure(archive)


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
