"""Read-only inventory for static GLB research. Full intersection scans are a separate pilot."""

import argparse
import csv
import hashlib
import io
import json
import struct
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from oracle import Raw, cross, save


CHANNELS = {
    "baseColorTexture": "BaseColor RGB/sRGB, A/linear",
    "metallicRoughnessTexture": "G roughness; B metallic; linear",
    "normalTexture": "normal XYZ linear",
    "occlusionTexture": "R occlusion linear",
    "emissiveTexture": "emissive RGB/sRGB",
}
EXTENSIONS = {"EXT_texture_webp", "KHR_mesh_quantization", "KHR_texture_transform"}


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for piece in iter(lambda: f.read(1048576), b""):
            h.update(piece)
    return h.hexdigest()


def descriptor(path):
    with path.open("rb") as f:
        header = f.read(20)
        magic, version, length, n, kind = struct.unpack("<4s4I", header)
        if (
            (magic, version, kind) != (b"glTF", 2, 0x4E4F534A)
            or length != path.stat().st_size
            or n > min(length - 20, 8 * 1024 * 1024)
        ):
            raise ValueError("invalid_or_oversize_GLB_header")
        return json.loads(f.read(n)), 28 + n


def material_slots(d):
    rows = []
    for i, mat in enumerate(d.get("materials", [])):
        pbr = mat.get("pbrMetallicRoughness", {})
        row = dict(
            index=i,
            alpha=mat.get("alphaMode", "OPAQUE"),
            double_sided=mat.get("doubleSided", False),
            factors={
                k: pbr.get(k, default)
                for k, default in (
                    ("baseColorFactor", [1] * 4),
                    ("metallicFactor", 1),
                    ("roughnessFactor", 1),
                )
            },
            emissive_factor=mat.get("emissiveFactor", [0, 0, 0]),
            alpha_cutoff=mat.get("alphaCutoff", 0.5),
            bindings={},
        )
        for key, sem in CHANNELS.items():
            slot = pbr.get(key) if key in ("baseColorTexture", "metallicRoughnessTexture") else mat.get(key)
            if slot is None:
                continue
            t = d["textures"][slot["index"]]
            tr = slot.get("extensions", {}).get("KHR_texture_transform", {})
            row["bindings"][key] = dict(
                semantic=sem,
                texture=slot["index"],
                image=t.get("extensions", {}).get("EXT_texture_webp", {}).get("source", t.get("source")),
                fallback=t.get("source"),
                sampler=t.get("sampler"),
                texcoord=tr.get("texCoord", slot.get("texCoord", 0)),
                transform=tr,
                scale=slot.get("scale", 1),
                strength=slot.get("strength", 1),
            )
        rows.append(row)
    return rows


def image_info(path, d, bin_start):
    rows = []
    with path.open("rb") as f:
        for i, im in enumerate(d.get("images", [])):
            row = dict(index=i, mime=im.get("mimeType"), embedded="bufferView" in im)
            if row["embedded"]:
                v = d["bufferViews"][im["bufferView"]]
                offset = bin_start + v.get("byteOffset", 0)
                size = v["byteLength"]
                if v["buffer"] != 0 or offset + size > path.stat().st_size:
                    raise ValueError("image span")
                f.seek(offset)
                data = f.read(size) if size <= 16 * 1024 * 1024 else None
                row["bytes"] = size
                if data is not None:
                    row["sha256"] = hashlib.sha256(data).hexdigest()
                    with Image.open(io.BytesIO(data)) as pic:
                        row.update(dimensions=list(pic.size), format=pic.format)
            else:
                row["uri_type"] = "data" if im.get("uri", "").startswith("data:") else "external"
            rows.append(row)
    return rows


def edges_and_seams(tri, attrs, gt):
    edges = np.stack([gt[:, [0, 1]], gt[:, [1, 2]], gt[:, [2, 0]]]).reshape(-1, 2)
    corner = np.stack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]).reshape(-1, 2)
    rev = edges[:, 0] > edges[:, 1]
    edges[rev] = edges[rev, ::-1]
    corner[rev] = corner[rev, ::-1]
    order = np.lexsort((edges[:, 1], edges[:, 0]))
    ids, first, count = np.unique(edges[order], axis=0, return_index=True, return_counts=True)
    adj = first[count == 2]
    left, right = corner[order[adj]], corner[order[adj + 1]]
    seams = {
        key: int(np.any(a[left] != a[right], axis=(1, 2)).sum())
        for key, a in attrs.items()
        if key.startswith("TEXCOORD_") or key == "NORMAL"
    }
    graph = coo_matrix((np.ones(len(ids)), (ids[:, 0], ids[:, 1])), shape=(int(gt.max()) + 1,) * 2)
    return dict(
        components=int(connected_components(graph, directed=False, return_labels=False)),
        boundary_edges=int((count == 1).sum()),
        nonmanifold_edges=int((count > 2).sum()),
        seam_edges=seams,
    )


def overlap_screen(uv):
    # Bound the cheap screen by 24 spread-out anchors, independently of texel resolution.
    low, high = uv.min(1), uv.max(1)
    anchors = np.unique(np.linspace(0, len(uv) - 1, min(24, len(uv)), dtype=int))
    for i in anchors:
        cand = np.flatnonzero(np.all(high > low[i] + 1e-12, axis=1) & np.all(low < high[i] - 1e-12, axis=1))
        cand = cand[cand != i]
        if not len(cand):
            continue
        a, b = np.broadcast_to(uv[i], uv[cand].shape), uv[cand]
        edges = np.concatenate([np.roll(a, 1, axis=1) - a, np.roll(b, 1, axis=1) - b], axis=1)
        axes = np.stack([-edges[:, :, 1], edges[:, :, 0]], axis=-1)
        u, v = np.einsum("nac,nbc->nab", axes, a), np.einsum("nac,nbc->nab", axes, b)
        hits = np.flatnonzero(
            np.all(np.minimum(u.max(2), v.max(2)) - np.maximum(u.min(2), v.min(2)) > 1e-12, axis=1)
        )
        if len(hits):
            return {"anchors": len(anchors), "witness": [int(i), int(cand[hits[0]])]}
    return {"anchors": len(anchors), "witness": None}


def primitive(raw, m, k, p):
    idx, a, _ = raw.primitive(m, k)
    attrs = {name: raw.acc(i) for name, i in p["attributes"].items()}
    pos = a["POSITION"]
    unique, inverse = np.unique(pos.reshape(-1, 3), axis=0, return_inverse=True)
    gt = inverse.reshape(-1, 3)
    area = np.linalg.norm(np.cross(pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0]), axis=1)
    uv = {}
    for name, points in a.items():
        if not name.startswith("TEXCOORD_"):
            continue
        signed = cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
        uv[name] = dict(
            min=points.min(axis=(0, 1)).tolist(),
            max=points.max(axis=(0, 1)).tolist(),
            tiling=bool(((points < 0) | (points > 1)).any()),
            negative_winding_faces=int((signed < 0).sum()),
            zero_area_faces=int((signed == 0).sum()),
            positive_overlap_pairs="NOT_MEASURED",
            bounded_overlap=overlap_screen(points),
        )
    return dict(
        mesh=m,
        primitive=k,
        material=p.get("material"),
        triangles=len(gt),
        geometry_vertices=len(unique),
        render_vertices=len(attrs["POSITION"]),
        attributes=sorted(attrs),
        degenerate_triangles=int((area == 0).sum()),
        uv=uv,
        **edges_and_seams(idx, attrs, gt),
    )


def inventory(path, root):
    d, start = descriptor(path)
    images = image_info(path, d, start)
    materials = material_slots(d)
    prims = [
        (m, k, p)
        for m, mesh in enumerate(d.get("meshes", []))
        for k, p in enumerate(mesh.get("primitives", []))
    ]
    row = dict(
        path=path.relative_to(root).as_posix(),
        sha256=sha(path),
        format="GLB 2",
        bytes=path.stat().st_size,
        extensions=d.get("extensionsUsed", []),
        required_extensions=d.get("extensionsRequired", []),
        images=images,
        materials=materials,
        textures=d.get("textures", []),
        samplers=d.get("samplers", []),
        mesh_count=len(d.get("meshes", [])),
        primitive_count=len(prims),
        material_count=len(materials),
        image_count=len(images),
        texture_count=len(d.get("textures", [])),
        intersection_scan="NOT_TESTED",
    )
    by_mesh = Counter()
    semantics = []
    limits = []
    reuse = []
    for m, k, p in prims:
        acc = d["accessors"][p.get("indices", p["attributes"]["POSITION"])]
        if p.get("mode", 4) != 4:
            semantics.append("non_triangles")
        by_mesh[m] += acc["count"] // 3
        if "TANGENT" in p["attributes"]:
            reuse.append("requires_new_tangent_basis")
    if len(prims) > 8:
        limits.append("primitive_limit")
    if len(prims) > 1:
        row["atlas_above_128"] = "RESOURCE_LIMIT"
    counts = Counter(p.get("material") for _, _, p in prims)
    if any(n > 1 for n in counts.values()):
        semantics.append("shared_material_atlas")
    if row["bytes"] >= 32 * 1024**2:
        limits.append("file_limit")
    for im in images:
        if not im["embedded"]:
            semantics.append("external_image")
        if im.get("format") not in ("PNG", "WEBP"):
            semantics.append("unverified_image_codec")
        if max(im.get("dimensions", [0])) > 2048:
            limits.append("image_dimension_limit")
    for i, mat in enumerate(materials):
        if mat["alpha"] not in ("OPAQUE", "MASK"):
            semantics.append("unsupported_alpha")
        if set(mat["bindings"]) - {"baseColorTexture"}:
            semantics.append("additional_active_material_channel")
        if d["materials"][i].get("extensions"):
            semantics.append("material_extensions")
    if set(row["extensions"]) - EXTENSIONS:
        semantics.append("unknown_extension")
    for t in row["textures"]:
        if set(t.get("extensions", {})) - {"EXT_texture_webp"}:
            semantics.append("unknown_texture_extension")
    for s in row["samplers"]:
        if (
            s.get("extensions")
            or s.get("magFilter", 9729) != s.get("minFilter", 9729)
            or s.get("minFilter", 9729) not in (9728, 9729)
        ):
            semantics.append("unknown_mip_or_mixed_filter")
    if (
        row["bytes"] < 32 * 1024**2
        and sum(by_mesh.values()) <= 32768
        and not semantics.count("non_triangles")
        and not any("uri" in b for b in d["buffers"])
    ):
        raw = Raw(path)
        sizes = []
        nodes = []
        bounds = []
        for i, world in raw.world.items():
            node = d["nodes"][i]
            if "mesh" not in node:
                continue
            mesh = node["mesh"]
            sizes.append(by_mesh[mesh])
            nodes.append(dict(node=i, mesh=mesh, negative_scale=bool(np.linalg.det(world[:3, :3]) < 0)))
            for p in d["meshes"][mesh]["primitives"]:
                xyz = raw.acc(p["attributes"]["POSITION"]) @ world[:3, :3].T + world[:3, 3]
                bounds.extend([xyz.min(0), xyz.max(0)])
        details = [primitive(raw, m, k, p) for m, k, p in prims]
        row.update(
            primitives=details,
            instances=nodes,
            instance_count=len(nodes),
            bounds_m=[np.min(bounds, 0).tolist(), np.max(bounds, 0).tolist()] if bounds else None,
            triangles=sum(by_mesh.values()),
            instance_triangles=sum(sizes),
        )
        for name in (
            "geometry_vertices",
            "render_vertices",
            "components",
            "boundary_edges",
            "nonmanifold_edges",
            "degenerate_triangles",
        ):
            row[name] = sum(p[name] for p in details)
        if row["instance_triangles"] > 8192:
            limits.append("source_face_limit")
        if row["degenerate_triangles"]:
            semantics.append("degenerate_geometry")
        if len(nodes) > len({n["mesh"] for n in nodes}):
            reuse.append("projected_instances_unsupported")
        # The cache lives on the method; release snapshots between assets.
        for method in (raw.acc, raw.primitive, raw.image):
            method.cache_clear()
    else:
        row["triangles"] = sum(by_mesh.values())
        limits.append("structural_scan_deferred")
    flags = dict(
        semantic=sorted(set(semantics)), resources=sorted(set(limits)), strategy=sorted(set(reuse))
    )
    row["reuse_raster_observations"] = []
    for prim in row.get("primitives", []):
        uv0 = prim["uv"].get("TEXCOORD_0")
        if uv0 is None:
            row["reuse_raster_observations"].append("missing_uv0")
        elif uv0["zero_area_faces"]:
            row["reuse_raster_observations"].append("degenerate_uv_in_original_layout")
        if uv0 and uv0["bounded_overlap"]["witness"] is not None:
            row["reuse_raster_observations"].append("positive_overlap_witness")
    row["admission_v12"] = dict(
        status="UNSUPPORTED_CONFIGURATION"
        if semantics
        else "RESOURCE_LIMIT"
        if limits
        else "SUPPORTED_WITH_REUSE_ONLY"
        if reuse
        else "SUPPORTED",
        reasons=flags,
        meaning="structural eligibility; candidate acceptance is measured separately",
    )
    return row


def run(root, report, table):
    rows = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() == ".glb":
            rows.append(inventory(path, root))
    if not rows:
        raise ValueError("empty GLB corpus")
    save(
        report,
        dict(
            schema=1,
            structural_scope="active-scene instances, primitive-local topology welded by exact position; no heavy intersection scan",
            models=rows,
        ),
    )
    with table.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "path",
                "sha256",
                "bytes",
                "triangles",
                "geometry_vertices",
                "render_vertices",
                "components",
                "materials",
                "textures",
                "v12_admission",
                "reasons",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    r.get(k)
                    for k in (
                        "path",
                        "sha256",
                        "bytes",
                        "triangles",
                        "geometry_vertices",
                        "render_vertices",
                        "components",
                        "material_count",
                        "texture_count",
                    )
                ]
                + [r["admission_v12"]["status"], "|".join(sum(r["admission_v12"]["reasons"].values(), []))]
            )
    print(len(rows), "read-only inventories", Counter(r["admission_v12"]["status"] for r in rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("report", type=Path)
    p.add_argument("csv", type=Path)
    args = p.parse_args()
    run(args.root, args.report, args.csv)
