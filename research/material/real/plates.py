"""Small derived evidence only. Labels distinguish an approved LOD from a veto artifact."""

import sys
from pathlib import Path
from collections import defaultdict
import numpy as np
from PIL import Image, ImageDraw
from inventory import Raw, material_slots
from oracle import read, save
from check import DT, MASK, bary
from reliability.evidence import plate


def uv_sheet(raw):
    _, a, mid = raw.primitive(0, 0)
    pos, uv = a["POSITION"], a["TEXCOORD_0"]
    slot = material_slots(raw.d)[mid]["bindings"]["baseColorTexture"]
    tr = slot["transform"]
    z = uv * tr.get("scale", [1, 1])
    c = np.cos(tr.get("rotation", 0))
    s = np.sin(tr.get("rotation", 0))
    uv = z @ np.array([[c, -s], [s, c]]) + tr.get("offset", [0, 0])
    pts = np.int32(np.clip(uv, 0, 1) * 253 + 1)
    canvas = Image.new("RGB", (256, 256), "#19202b")
    draw = ImageDraw.Draw(canvas)
    edges = defaultdict(list)
    for vertices, coords in zip(pos, pts):
        for i, j in ((0, 1), (1, 2), (2, 0)):
            a, b = tuple(vertices[i]), tuple(vertices[j])
            u, v = tuple(coords[i]), tuple(coords[j])
            edges[(a, b) if a < b else (b, a)].append((u, v) if a < b else (v, u))
    for members in edges.values():
        draw.line(members[0], fill="#466076")
    for members in edges.values():
        if len(members) == 1 or len(set(members)) > 1:
            for edge in members:
                draw.line(edge, fill="#f9a533")
    return canvas


def run(root, work, archive):
    output = archive / "comparisons"
    renders = []
    atlases = []
    masks = []
    for it in read(archive / "reports/selection.json"):
        n = it["id"]
        src = Raw(root / it["path"])
        base = work / "cast" / n / "new512"
        f = base / "stage/diagnostic-only.glb"
        candidate = Raw(f)
        render = base / "diagnostic-render"
        prod = work / "assessment" / n / "baseline-render"
        for caption, folder in [
            ("original", render / "before"),
            ("LOD0" + (" fallback" if n == "bottle-3" else ""), prod / "candidate-0-LOD0"),
            ("LOD diff", prod / "difference-candidate-0-LOD0"),
            ("new UV / veto", render / "candidate-0-diagnostic-only"),
            ("atlas diff", render / "difference-candidate-0-diagnostic-only"),
        ]:
            img = (
                Image.open(folder / "diagonal.png")
                if folder.exists()
                else Image.new("RGB", (256, 256), "#191c20")
            )
            renders.append((n + " | " + (caption if folder.exists() else "no accepted LOD"), img))
        for label, obj in [("source", src), ("new / veto", candidate)]:
            idx = material_slots(obj.d)[0]["bindings"]["baseColorTexture"]["image"]
            thumb = Image.fromarray(obj.image(idx)[0]).resize((160, 160), Image.Resampling.BOX)
            atlases.extend(
                [(n + " | " + label + " UV", uv_sheet(obj)), (n + " | " + label + " Base Color", thumb)]
            )
        d = work / "cast" / n / ("optimized512" if n == "rock-3" else "new512") / "stage"
        points = np.fromfile(d / "p0.map", DT).reshape(512, 512)
        masks.append(
            (
                n + " | " + ("projected" if n == "rock-3" else "exact") + " / veto",
                Image.fromarray(MASK[points["state"]]),
            )
        )
        for f in (Raw.acc, Raw.primitive, Raw.image):
            f.cache_clear()
    plate(output / "real-renders.png", renders, 5)
    plate(output / "uv-and-color.png", atlases, 4)
    plate(output / "correspondence.png", masks, 2)
    j = work / "pbr-validation/packed"
    result = Raw(j / "verified.glb")
    binding = result.d["materials"][0]["occlusionTexture"]["index"]
    image = result.d["textures"][binding]["source"]
    encoded = result.image(image)[1]
    (output / "pbr-linear-atlas.png").write_bytes(encoded)
    img = Image.fromarray(result.image(image)[0])
    panels = [
        (title, img.getchannel(c))
        for title, c in [("Occlusion / R", "R"), ("Roughness / G", "G"), ("Metallic / B", "B")]
    ]
    for rig in ("cycles", "light-rotated"):
        for group in ("before", "candidate-0-candidate", "difference-candidate-0-candidate"):
            panels.append((rig + " | " + group.split("-")[0], Image.open(j / rig / group / "front.png")))
    plate(output / "pbr.png", panels, 3)
    bounds = work / "pbr-dev/panel"
    raw = Raw(bounds / "verified.glb")
    panels = []
    for i in (0, 1):
        grid = np.fromfile(bounds / "stage" / f"p{i}.map", DT)
        n = int(np.sqrt(len(grid)))
        grid = grid.reshape(n, n)
        img = Image.new("RGB", (n, n))
        img.paste(
            ["#e38444", "#4792dd"][i], mask=Image.fromarray(((grid["target"] >= 0) * 255).astype(np.uint8))
        )
        panels.append((f"material {i} | atlas ownership", img))
    panels.append(("2 materials | render", Image.open(bounds / "cycles/candidate-0-candidate/front.png")))
    plate(output / "material-boundary.png", panels, 3)
    rr = work / "renderer-final"
    panels = []
    for model in ("TextureTransformTest.gltf", "TextureTransformMultiTest.gltf", "signed.glb"):
        for k, label in enumerate(("bound", "UV baked", "opposite", "scale after")):
            panels.append((model.split(".")[0] + " | " + label, Image.open(rr / f"{model}-{k}.png")))
    plate(output / "independent-renderer.png", panels, 4)
    # Independently re-evaluate the analytic holdout outside this repository using small records.
    grid = np.fromfile(j / "stage/p0.map", DT).reshape(imgsize := result.image(image)[0].shape[0], imgsize)
    yy, xx = np.where(grid["state"] == 1)
    indices = np.linspace(0, len(xx) - 1, 40, dtype=int)
    y, x = yy[indices], xx[indices]
    rec = grid[y, x]
    src = Raw(work / "pbr-validation/packed.glb")
    _, attrs, _ = src.primitive(0, 0)
    ids = [read(j / "stage/keys.json")["source"][idx]["triangle"] for idx in rec["source"]]
    uv = np.einsum("ij,ijk->ik", bary(rec, "sb", "sc"), attrs["TEXCOORD_0"][ids])
    save(
        archive / "reports/pbr-landmarks.json",
        [dict(pixel=[int(u), int(v)], uv=list(map(float, xy))) for u, v, xy in zip(x, y, uv)],
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
