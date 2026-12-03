"""Header inventory; no triangle-pair scans. FBX geometry arrays stay compressed."""

from pathlib import Path
import csv
import json
import struct
import sys
from collections import Counter
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "research/material/real"), str(ROOT / "research/material")]
from asset_corpus import ROOT as ASSETS, sha256
import importlib.util

spec = importlib.util.spec_from_file_location(
    "material_inventory", ROOT / "research/material/real/inventory.py"
)
mat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mat)


def fbx_meta(path):
    counts = Counter()
    arrays = Counter()
    props = {}
    with path.open("rb") as f:
        if not f.read(23).startswith(b"Kaydara FBX Binary"):
            return ascii_meta(path)
        version = struct.unpack("<I", f.read(4))[0]
        fmt = "<QQQB" if version >= 7500 else "<IIIB"
        h = struct.calcsize(fmt)

        def visit(limit):
            while f.tell() + h <= limit:
                end, n, size, ln = struct.unpack(fmt, f.read(h))
                if end == 0:
                    return
                key = f.read(ln).decode("ascii", "replace")
                pos = f.tell()
                start = pos + size
                if not start <= end <= limit:
                    raise ValueError("invalid FBX node offset")
                counts[key] += 1
                if key in ("Vertices", "PolygonVertexIndex") and n:
                    tag = f.read(1)
                    if tag in (b"d", b"f", b"i", b"l"):
                        arrays[key] += struct.unpack("<I", f.read(4))[0]
                elif key == "P" and size < 2048:
                    raw = f.read(size)
                    for field in (b"UnitScaleFactor", b"UpAxis", b"FrontAxis", b"CoordAxis"):
                        if raw.startswith(b"S" + struct.pack("<I", len(field)) + field):
                            if raw[-9:-8] == b"D":
                                props[field.decode()] = struct.unpack("<d", raw[-8:])[0]
                            elif raw[-5:-4] == b"I":
                                props[field.decode()] = struct.unpack("<i", raw[-4:])[0]
                f.seek(start)
                if start + h <= end:
                    visit(end)
                f.seek(end)

        visit(path.stat().st_size)
    return dict(
        version=version,
        mesh_nodes=counts["Geometry"],
        objects=counts["Model"],
        vertices=arrays["Vertices"] // 3,
        polygon_corners=arrays["PolygonVertexIndex"],
        materials=counts["Material"],
        textures=counts["Texture"],
        embedded_content_records=counts["Content"],
        uv_layers=counts["LayerElementUV"],
        tangent_layers=counts["LayerElementTangent"],
        animation_stacks=counts["AnimationStack"],
        deformers=counts["Deformer"],
        transforms_units=props,
    )


def glb_meta(path):
    d, start = mat.descriptor(path)
    ps = [p for m in d.get("meshes", []) for p in m["primitives"]]
    acc = d["accessors"]
    attrs = sorted({k for p in ps for k in p["attributes"]})
    nodes = d.get("nodes", [])
    meshes = d.get("meshes", [])

    def faces(p):
        n = acc[p.get("indices", p["attributes"]["POSITION"])]["count"]
        mode = p.get("mode", 4)
        return n // 3 if mode == 4 else max(0, n - 2) if mode in (5, 6) else 0

    imgs = mat.image_info(path, d, start)
    for im, desc in zip(imgs, d.get("images", [])):
        if "dimensions" not in im and "bufferView" in desc:
            v = d["bufferViews"][desc["bufferView"]]
            with path.open("rb") as f:
                f.seek(start + v.get("byteOffset", 0))
                from PIL import ImageFile

                parser = ImageFile.Parser()
                for _ in range(min(32, (v["byteLength"] + 4095) // 4096)):
                    parser.feed(f.read(4096))
                    if parser.image:
                        im["dimensions"] = list(parser.image.size)
                        break
    return dict(
        mesh_count=len(meshes),
        object_count=len(nodes),
        instance_count=sum("mesh" in n for n in nodes),
        triangles=sum(map(faces, ps)),
        instance_triangles=sum(
            sum(map(faces, meshes[n["mesh"]]["primitives"])) for n in nodes if "mesh" in n
        ),
        render_vertex_entries=sum(acc[p["attributes"]["POSITION"]]["count"] for p in ps),
        geometry_vertices="NOT_MEASURED",
        components="NOT_MEASURED",
        units="glTF metres, right-handed Y-up",
        nodes=[
            {
                k: v
                for k, v in n.items()
                if k in ("mesh", "matrix", "translation", "scale", "rotation", "children", "skin")
            }
            for n in nodes
        ],
        local_bounds=[{k: acc[p["attributes"]["POSITION"]].get(k) for k in ("min", "max")} for p in ps],
        attributes=attrs,
        uv_sets=[k for k in attrs if k.startswith("TEXCOORD_")],
        materials=mat.material_slots(d),
        material_extensions=[sorted(m.get("extensions", {})) for m in d.get("materials", [])],
        texture_count=len(d.get("textures", [])),
        images=imgs,
        primitive_materials=[p.get("material") for p in ps],
        skins=len(d.get("skins", [])),
        animations=len(d.get("animations", [])),
        morph_targets=sum(len(p.get("targets", [])) for p in ps),
        required=d.get("extensionsRequired", []),
        primitive_count=len(ps),
        accessor_formats=[{k: acc[i]["componentType"] for k, i in p["attributes"].items()} for p in ps],
        classification="STRUCTURAL_ONLY",
    )


def cheap_topology(path):
    """Count exact coordinate equivalence and connected triangle islands, independently per primitive."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from oracle import Raw

    raw = Raw(path)
    rows = []
    try:
        for m in raw.d["meshes"]:
            for p in m["primitives"]:
                if p.get("mode", 4) != 4:
                    return {"topology_screen": "unsupported_primitive_mode"}
                pos = raw.acc(p["attributes"]["POSITION"])
                ix = (
                    raw.acc(p["indices"]).reshape(-1, 3)
                    if "indices" in p
                    else np.arange(len(pos)).reshape(-1, 3)
                )
                xyz, inv = np.unique(pos[ix.ravel()], axis=0, return_inverse=True)
                tri = inv.reshape(-1, 3)
                edge = np.sort(np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
                edge, count = np.unique(edge, axis=0, return_counts=True)
                g = coo_matrix((np.ones(len(edge), dtype="u1"), edge.T), shape=(len(xyz), len(xyz)))
                rows.append(
                    dict(
                        vertices=len(xyz),
                        components=int(connected_components(g, directed=False, return_labels=False)),
                        boundary=int(sum(count == 1)),
                        nonmanifold=int(sum(count > 2)),
                    )
                )
        world = []
        for i, matx in raw.world.items():
            node = raw.d["nodes"][i]
            if "mesh" not in node:
                continue
            for p in raw.d["meshes"][node["mesh"]]["primitives"]:
                v = raw.acc(p["attributes"]["POSITION"]) @ matx[:3, :3].T + matx[:3, 3]
                world.extend([v.min(0), v.max(0)])
        return dict(
            geometry_vertices=sum(x["vertices"] for x in rows),
            components=sum(x["components"] for x in rows),
            position_equivalence="exact per primitive, possible coincident independent parts",
            topology_screen=rows,
            bounds_world_m=[np.min(world, 0).tolist(), np.max(world, 0).tolist()] if world else None,
        )
    finally:
        raw.acc.cache_clear()


def ascii_meta(path):
    import re

    s = path.read_text(errors="replace")

    def records(k):
        return len(re.findall(r"^\s*" + k + r":", s, re.M))

    def lengths(k):
        return sum(map(int, re.findall(r"^\s*" + k + r":\s*\*(\d+)", s, re.M)))

    return dict(
        encoding="ASCII",
        version=int(re.search(r"FBXVersion:\s*(\d+)", s)[1]),
        objects=records("Model"),
        mesh_nodes=records("Geometry"),
        vertices=lengths("Vertices") // 3,
        polygon_corners=lengths("PolygonVertexIndex"),
        textures=records("Texture"),
        materials=records("Material"),
        uv_layers=records("LayerElementUV"),
        animation_stacks=records("AnimationStack"),
        deformers=records("Deformer"),
        embedded_content_records=records("Content"),
    )


def collect(dest):
    rows = []
    for f in sorted(ASSETS.rglob("*")):
        if f.suffix.casefold() not in (".glb", ".fbx"):
            continue
        key = f.relative_to(ASSETS)
        row = dict(
            path=key.as_posix(),
            category=key.parts[0],
            format=f.suffix.upper()[1:],
            bytes=f.stat().st_size,
            sha256=sha256(f),
        )
        row.update(
            glb_meta(f)
            if row["format"] == "GLB"
            else dict(fbx=fbx_meta(f), classification="EXTERNAL_IMPORT_REQUIRED")
        )
        if row["format"] == "GLB":
            heavy = key.parts[0] == "AI Models by Levels" and key.parts[1] != "Low level"
            row["decoded_rgba8_image_bytes"] = sum(
                np.prod(im.get("dimensions", [0]), dtype=np.int64).item() * 4 for im in row["images"]
            )
            if not heavy and row["triangles"] <= 65536 and row["bytes"] <= 96 * 1024**2:
                row.update(cheap_topology(f))
            else:
                row["topology_screen"] = "DEFERRED_metadata_only"
        rows.append(row)
    (dest / "reports/corpus-inventory.json").write_text(json.dumps(rows, indent=1) + "\n")
    with (dest / "benchmarks/corpus-summary.csv").open("w", newline="") as f:
        keys = (
            "path",
            "category",
            "format",
            "sha256",
            "bytes",
            "triangles",
            "render_vertex_entries",
            "mesh_count",
            "instance_count",
            "texture_count",
            "classification",
        )
        w = csv.DictWriter(f, keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(dict(Counter(r["category"] for r in rows)))
    for r in rows:
        if r["category"] == "Models":
            print(
                r["path"],
                r.get("triangles", r.get("fbx")),
                [(i.get("dimensions")) for i in r.get("images", [])],
            )


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
