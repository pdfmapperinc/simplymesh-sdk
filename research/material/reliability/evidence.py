"""Collect compact evidence from measured jobs without transferring private model files."""

import hashlib
import json
import shutil
import sys
from pathlib import Path

from ab import Raw, save, digest
from oracle import linear
import numpy as np
from PIL import Image, ImageDraw


def read(p):
    return json.loads(p.read_text())


def plate(path, panels, cols=3):
    width, height = 256, 282
    canvas = Image.new("RGB", (width * cols, height * ((len(panels) + cols - 1) // cols)), "#181b20")
    draw = ImageDraw.Draw(canvas)
    for k, (name, im) in enumerate(panels):
        im = im.convert("RGBA").resize((width, width), Image.Resampling.NEAREST)
        x, y = k % cols * width, k // cols * height
        canvas.paste(im, (x, y), im.getchannel("A"))
        draw.text((x + 7, y + width + 5), name, fill="white")
    canvas.save(path, optimize=True)


def measure_render(a, b):
    x = np.asarray(a.convert("RGBA"))
    y = np.asarray(b.convert("RGBA"))
    mask = (x[:, :, 3] == 255) & (y[:, :, 3] == 255)
    diff = np.abs(x[mask, :3].astype(float) - y[mask, :3])
    return dict(
        interior_pixels=int(mask.sum()),
        different=int(np.any(diff != 0, axis=1).sum()),
        max_rgb8=float(diff.max()),
        mean_rgb8=float(diff.mean()),
        mae_linear=float(np.abs(linear(x[mask, :3] / 255.0) - linear(y[mask, :3] / 255.0)).mean()),
        all_rgba_equal=bool(np.array_equal(x, y)),
    )


def describe(path):
    raw = Raw(path)
    ix, a, _ = raw.primitive(0, 0)
    p = raw.d["materials"][0]["pbrMetallicRoughness"]
    binding = p["baseColorTexture"]
    tr = binding.get("extensions", {}).get("KHR_texture_transform", {})
    uv = a["TEXCOORD_" + str(tr.get("texCoord", binding.get("texCoord", 0)))]
    tex = raw.d["textures"][binding["index"]]
    idx = tex.get("extensions", {}).get("EXT_texture_webp", {}).get("source", tex.get("source"))
    pic, compressed = raw.image(idx)
    # Area is invariant under rotation. Count the multiplicity of repeated triangles before wrap/clamp.
    scaled = uv * tr.get("scale", [1, 1]) * np.array(pic.shape[1::-1])
    node = next(i for i, n in enumerate(raw.d["nodes"]) if n.get("mesh") == 0)
    pos = a["POSITION"] @ raw.world[node][:3, :3].T
    world_area = np.linalg.norm(np.cross(pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0]), axis=1).sum() / 2
    tex_area = abs(np.cross(scaled[:, 1] - scaled[:, 0], scaled[:, 2] - scaled[:, 0])).sum() / 2
    return dict(
        file_sha256=digest(path),
        material=raw.d["materials"],
        textures=raw.d["textures"],
        samplers=raw.d.get("samplers", []),
        extensions=raw.d.get("extensionsUsed", []),
        attributes=sorted(a),
        triangles=len(ix),
        world_area_m2=world_area,
        texels_per_m_pre_wrap=float(np.sqrt(tex_area / world_area)),
        uv_range=[uv.min(axis=(0, 1)).tolist(), uv.max(axis=(0, 1)).tolist()],
        rgba_sha256=hashlib.sha256(pic.tobytes()).hexdigest(),
        active_image_sha256=hashlib.sha256(compressed).hexdigest(),
        world_corners_sha256=hashlib.sha256(
            np.ascontiguousarray(
                a["POSITION"] @ raw.world[node][:3, :3].T + raw.world[node][:3, 3]
            ).tobytes()
        ).hexdigest(),
        factor=p.get("baseColorFactor", [1] * 4),
        vertex_color="COLOR_0" in a,
    )


def run(w, d):
    c, r, b = d / "comparisons", d / "reports", d / "benchmarks"
    source = w / "regress/webp/webp.glb"
    target = w / "regress/webp/result/LOD0.glb"
    history = w / "historical/runs/validation/webp"
    variants = w / "variants"
    clean = w / "final-checks/cleanup"
    for name, path in {
        "uv-legacy": "analytic-before/results",
        "uv-development": "analytic-fixed/results",
        "uv-holdout": "holdout-extra/results",
        "samples": "samples",
        "sheets": "final-checks/sheets/results",
        "admission": "admission/results",
        "filter-order": "filter/filter-order",
        "v11-controls": "final-checks/controls/validation/results",
        "ab-materials": "ab/variants",
    }.items():
        shutil.copyfile(w / (path + ".json"), r / (name + ".json"))
    for sub in ("unlit-current", "unlit-lts", "corrected-current", "corrected-lts"):
        shutil.copyfile(w / sub / "graphs.json", r / (sub + "-graphs.json"))
    rend = {}
    for ver in ("current", "lts"):
        ss = {}
        for group, ref in (("unlit", "baseline"), ("corrected", "original")):
            folder = w / (group + "-" + ver)
            base = Image.open(folder / (ref + ".png"))
            ss[group] = {p.stem: measure_render(base, Image.open(p)) for p in sorted(folder.glob("*.png"))}
        rend[ver] = ss
    save(r / "renderer.json", rend)
    jobs = {"v11": history, **{k: variants / k for k in read(variants / "summary.json")}}
    for k in ("C", "B", "A", "mask", "triangle", "islands"):
        jobs["regression_" + k] = w / "runs/validation" / k
    jobs["cube"] = w / "cube"
    for p in sorted((w / "holdout").glob("*/result.json")):
        jobs["holdout_" + p.parent.name] = p.parent
    measures = {}
    assess = {}
    for name, job in jobs.items():
        q = read(job / "result.json")
        mat = q["material"]["primitives"]
        native = q["cast"]["primitives"]
        errors = [
            x["masked_rgb_mae_linear"]
            for table in q["cycles"]["original_vs_atlas"].values()
            for x in table["views"]
            if x["masked_rgb_mae_linear"] is not None
        ]
        measures[name] = {
            k: q[k]
            for k in (
                "plan",
                "geometry",
                "published",
                "violations",
                "peak_native_rss_bytes",
                "source_bytes",
                "target_bytes",
                "candidate_bytes",
                "material_qa_ms",
                "visual_ms",
            )
        }
        measures[name].update(
            cycles_max=max(errors),
            iou_min=min(v["worst_iou"] for v in q["cycles"]["original_vs_atlas"].values()),
            native=q["cast"],
            surface=[m["surface_rgb"] for m in mat],
        )
        assess[name] = dict(material=q["material"], limits=q["limits"], views=q["cycles"])
    save(b / "experiments.json", measures)
    save(r / "quality.json", assess)
    obj = read(clean / "result.json")
    save(r / "resource-graph.json", {k: v for k, v in obj.items() if k not in ("material", "visual")})
    save(
        r / "cleanup-qa.json",
        {k: obj[k] for k in ("quality", "material", "visual", "validator", "intersection")},
    )
    save(
        r / "bindings.json",
        {
            k: describe(v)
            for k, v in {
                "original": source,
                "A": target,
                "legacy": history / "stage/candidate.glb",
                "B": variants / "projected512/verified.glb",
                "C": clean / "verified.glb",
            }.items()
        },
    )
    arr, data = Raw(source).image(0)
    (c / "original.webp").write_bytes(data)
    Image.fromarray(arr).save(c / "original.png")
    shutil.copyfile(history / "stage/p0.png", c / "atlas-v11.png")
    shutil.copyfile(variants / "projected512/stage/p0.png", c / "atlas-v12.png")
    stage = variants / "projected512/cycles"
    old = history / "cycles"
    view = "front.png"

    def pic(folder):
        return Image.open(folder / view)

    orig = np.array(pic(stage / "before").convert("RGB"), dtype=int)

    def delta(folder):
        return Image.fromarray(
            np.uint8(np.minimum(255, abs(np.array(pic(folder).convert("RGB"), dtype=int) - orig) * 3))
        )

    plate(
        c / "cycles.png",
        [
            ("original", pic(stage / "before")),
            ("v11 rejected", pic(old / "candidate-0-candidate")),
            ("v11 absolute difference x3", delta(old / "candidate-0-candidate")),
            ("v12 128, local veto", pic(variants / "projected128/cycles/candidate-0-candidate")),
            ("v12 512, accepted", pic(stage / "candidate-0-candidate")),
            ("v12 absolute difference x3", delta(stage / "candidate-0-candidate")),
        ],
    )
    panels = []
    for ver in ("current", "lts"):
        for group, name in (
            ("unlit", "baseline"),
            ("unlit", "flat_ccw"),
            ("unlit", "flat_opposite"),
            ("corrected", "fixed512"),
        ):
            panels.append((ver + " / " + name, Image.open(w / (group + "-" + ver) / (name + ".png"))))
    plate(c / "unlit.png", panels, 4)
    img = Image.open(w / "corrected-current/original.png").copy()
    draw = ImageDraw.Draw(img)
    for i, row in enumerate(read(w / "samples.json"), 1):
        x, y = next(iter(row["renderer"].values()))["pixel"]
        draw.ellipse((x - 3, y - 3, x + 3, y + 3), outline="lime")
        draw.text((x + 4, y - 9), str(i), fill="white")
    img.save(c / "sample-points.png")
    palette = np.array(
        [
            [20, 20, 20],
            [85, 170, 241],
            [40, 157, 119],
            [239, 173, 55],
            [200, 70, 85],
            [93, 94, 99],
            [170, 70, 200],
        ],
        dtype="uint8",
    )
    panels = [
        (p.parent.name, Image.fromarray(palette[np.asarray(Image.open(p))]))
        for p in sorted((w / "final-checks/sheets").glob("*/mask.png"))
    ]
    plate(c / "sheet-states.png", panels, 4)
    plate(
        c / "uv-landmarks.png",
        [
            (k, Image.open(w / path / "landmarks.png"))
            for k, path in [("development", "analytic-fixed"), ("post-freeze", "holdout-extra")]
        ],
        2,
    )

    # Keep the freeze profile (used by sample traces) separate from the final strict CMake profile.
    final = w / "final-grid"
    strict = read(final / "variants/projected512/result.json")
    summary = read(final / "variants/summary.json")
    cleanup = read(final / "cleanup/result.json")
    save(b / "strict-resolution.json", summary)
    save(r / "strict-512.json", strict)
    save(r / "strict-cleanup.json", cleanup)
    save(
        r / "strict-bindings.json",
        {
            k: describe(f)
            for k, f in {
                "A": target,
                "B": final / "variants/projected512/verified.glb",
                "C": final / "cleanup/verified.glb",
            }.items()
        },
    )
    shutil.copyfile(final / "variants/projected512/stage/p0.png", c / "atlas-512-strict.png")
    shutil.copyfile(variants / "projected128/stage/p0.png", c / "atlas-128.png")
    for p in (w / "final-checks/sheets").glob("*/mask.png"):
        shutil.copyfile(p, c / ("states-" + p.parent.name + ".png"))
    profiles = {}
    first = np.asarray(Image.open(c / "atlas-v12.png").convert("RGBA"), dtype=int)
    second = np.asarray(Image.open(c / "atlas-512-strict.png").convert("RGBA"), dtype=int)
    profiles["differing_texels"] = int(np.any(first != second, axis=2).sum())
    profiles["max_rgba8"] = int(abs(first - second).max())
    for version in ("current", "lts"):
        folder = w / ("final-" + version)
        profiles[version] = {
            name: measure_render(Image.open(folder / "original.png"), Image.open(folder / (name + ".png")))
            for name in ("fixed512", "clean")
        }
        profiles[version]["B_vs_C"] = measure_render(
            Image.open(folder / "clean.png"), Image.open(folder / "fixed512.png")
        )
        shutil.copyfile(folder / "graphs.json", r / ("final-" + version + "-graphs.json"))
    profiles["holdout"] = {
        p.parent.name: {
            key: read(p)[key] for key in ("published", "violations", "verified_sha") if key in read(p)
        }
        for p in sorted((w / "final-holdout").glob("*/result.json"))
    }
    save(r / "strict-profile.json", profiles)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
