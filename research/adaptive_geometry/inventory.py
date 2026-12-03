"""Header inventory; no triangle-pair scans. FBX geometry arrays stay compressed."""

from pathlib import Path
import csv
import json
import struct
import sys
from collections import Counter
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "research/material/real"), str(ROOT / "research/material")]
from asset_corpus import ROOT as ASSETS, MODELS, sha256
import importlib.util

spec = importlib.util.spec_from_file_location(
    "material_inventory", ROOT / "research/material/real/inventory.py"
)
mat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mat)


def fbx_meta(path):
    counts = Counter()
    arrays = Counter()
    coords = {}
    props = {}
    with path.open("rb") as f:
        if not f.read(23).startswith(b"Kaydara FBX Binary"):
            return {"status": "unsupported_ascii_fbx"}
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
