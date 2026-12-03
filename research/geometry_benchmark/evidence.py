"""Export compact, portable evidence. Inputs remain in the owner's local directories."""

from pathlib import Path
import shutil
import sys
import struct
import numpy as np
from PIL import Image, ImageDraw
from common import ROOT, BASE, ai_sources, read, save, digest

sys.path.insert(0, str(ROOT / "research/material"))
from fixtures import decode_glb
from repair_metrics import surface
from reliability.evidence import plate


def layout(path):
    d, b = decode_glb(path)
    sizes = {}
    views = d["bufferViews"]
    groups = {}
    for p in [q for mesh in d["meshes"] for q in mesh["primitives"]]:
        for key, access in {**p["attributes"], "indices": p["indices"]}.items():
            a = d["accessors"][access]
            v = a["bufferView"]
            groups.setdefault(v, []).append(key)
            sizes[key] = dict(
                component=a["componentType"],
                normalized=a.get("normalized", False),
                count=a["count"],
                width=a["type"],
                stride=views[v].get("byteStride"),
                bytes=views[v]["byteLength"],
            )
    for im in d.get("images", []):
        groups.setdefault(im["bufferView"], []).append("image")
    physical = path.stat().st_size
    js = struct.unpack_from("<I", path.read_bytes(), 12)[0]
    return dict(
        sha=digest(path),
        bytes=physical,
        json=js,
        bin=physical - 28 - js,
        views=[dict(names=groups.get(i, []), size=v["byteLength"]) for i, v in enumerate(views)],
        access=sizes,
        alignment=physical - 28 - js - sum(v["byteLength"] for v in views),
        image_bytes=sum(views[q["bufferView"]]["byteLength"] for q in d.get("images", [])),
    )


def wire(f):
    xyz = surface(f)[0][0]
    xyz = xyz - xyz.reshape(-1, 3).mean(axis=0)
    axis = np.array([[1.0, -0.25, 0.1], [0.18, 0.75, -0.68], [0.15, 0.65, 0.75]])
    xy = xyz @ axis.T
    points = xy[:, :, :2]
    bounds = points.reshape(-1, 2)
    points = (points - (bounds.max(0) + bounds.min(0)) / 2) * 310 / np.ptp(bounds, axis=0).max()
    points[:, :, 0] += 180
    points[:, :, 1] = 180 - points[:, :, 1]
    im = Image.new("RGB", (360, 360), (249, 249, 246))
    draw = ImageDraw.Draw(im)
    for i in np.argsort(xy[:, :, 2].mean(1)):
        draw.polygon(list(map(tuple, points[i])), fill=(228, 231, 228), outline=(66, 83, 94))
    return im


def suite(archive):
    b = archive / "benchmarks"
    r = archive / "reports"
    c = archive / "comparisons"
    log = archive / "logs"
    models = {}
    strategies = {}
    layouts = {}
    wireframes = []
    renders = []
    compares = {}
    timings = {}
    for name in ("plane", "relief", "sphere"):
        folder = BASE / "clean" / name
        src = folder / "original.glb"
        study = read(folder / "compare/result.json")
        rows = study["rows"]
        compares[name] = {}
        layouts[name] = {"original": layout(src)}
        visuals = folder / "compare/visual"
        for label, x in rows.items():
            path = BASE / x["path"]
            counts = x["geometry"]["quality"]["output"]
            v = x["visual"]
            compares[name][label] = {
                **{k: x[k] for k in ("track", "budget", "method", "sha", "bytes", "fallback", "pass_common")},
                "triangles": counts["triangles"],
                "render_vertices": counts["render_vertices"],
                "image_bytes": counts["embedded_image_bytes"],
                "geometry": x["geometry"],
                "visual": {
                    k: v[k]
                    for k in ("worst_iou", "worst_masked_rgb_mae_linear", "passed_sampled_views", "views")
                },
                "generator": x["generator"],
                "geometry_scan_seconds": x["geometry_scan_seconds"],
            }
            layouts[name][label] = layout(path)
        for prefix, f in [
            ("Original", src),
            *(
                (key, BASE / rows[key]["path"])
                for key in ("sdk-50", "decimate-50-requested", "raw-50-requested")
            ),
        ]:
            count = (
                study["original"]["metrics"]["triangles"]
                if prefix == "Original"
                else compares[name][prefix]["triangles"]
            )
            caption = f"{name} | {prefix.split('-')[0]} | {count}"
            wireframes.append((caption, wire(f)))
            if prefix == "Original":
                img = visuals / "before/diagonal.png"
            else:
                files = list(dict.fromkeys(x["path"] for x in rows.values()))
                ii = files.index(rows[prefix]["path"])
                img = visuals / f"candidate-{ii}-{f.stem}" / "diagonal.png"
            renders.append((caption, Image.open(img).convert("RGB")))
        strategies[name] = {}
        for job in ("75", "50", "25", "10", "independent", "staged"):
            d = folder / ("sdk-" + job)
            report = read(d / "report.json")
            p = read(d / "protection.json") if (d / "protection.json").exists() else {}
            candidates = []
            for z in report["lod_candidates"]:
                entry = {
                    k: z[k]
                    for k in (
                        "lod",
                        "reason",
                        "staged_skip_reason",
                        "working_surface",
                        "quality_reference",
                        "target_triangles",
                        "target_ratio",
                        "status",
                        "target_met",
                        "decoded_quality",
                        "selected_candidate_id",
                        "duration_ms",
                    )
                    if k in z
                }
                entry["attempts"] = [
                    {
                        k: v
                        for k, v in a.items()
                        if k
                        in (
                            "strategy",
                            "target_triangles",
                            "triangles",
                            "locks",
                            "quality",
                            "stop_reason",
                            "guarded_collapses",
                            "selection_reason",
                            "status",
                            "duration_ms",
                            "replay",
                        )
                    }
                    for group in z["primitives"]
                    for a in group["attempts"]
                ]
                if "selected_candidate_id" in z:
                    choice = z["selected_candidate_id"]
                    entry["visual"] = [
                        {k: a[k] for k in ("sha256", "triangles", "check")}
                        for a in z["visual_attempts"]
                        if a["candidate_id"] == choice
                    ]
                candidates.append(entry)
            strategies[name][job] = dict(
                status=report["status"],
                lods=report["accepted_lods"],
                performance=report["performance"],
                peak=report["resource_accounting"],
                repair=report["repair"]["actions"],
                candidates=candidates,
                protection={
                    k: p.get(k)
                    for k in (
                        "protected_vertices",
                        "protected_faces",
                        "protected_area_fraction",
                        "fully_locked_faces",
                        "replay_supported",
                    )
                },
                wall=read(d.with_suffix(".timing.json")),
            )
        x = read(folder / "sdk-independent/report.json")["intersections"]["original"]
        models[name] = dict(
            kind="synthetic",
            bytes=src.stat().st_size,
            sha=digest(src),
            analysis=study["original"],
            original_scan={
                k: x[k] for k in ("confirmed", "semantic_unknown", "degenerate_faces", "complete")
            },
            unchanged_surface_after_repair=not any(
                any(
                    act["applied"] and act["operation"] != "remove_unused_positions_and_wedges"
                    for act in item["operations"]
                )
                for item in strategies[name]["independent"]["repair"]
            ),
            payload=decode_glb(src)[0].get("materials", []),
        )
        timings[name] = {}
        for pct in (75, 50, 25, 10):
            for method in ("sdk", "raw", "decimate"):
                key = f"{name}-{method}-{pct}"
                tree = read(BASE / "resources" / (key + ".json"))
                assert tree["code"] == 0
                timings[name][f"{method}-{pct}"] = {**tree, **read(BASE / "repeats" / key / "result.json")}
    save(b / "clean-comparison.json", compares)
    save(b / "lod-strategies.json", strategies)
    save(b / "glb-layout.json", layouts)
    save(b / "resources.json", timings)
    save(
        r / "inventory.json",
        dict(owner=read(BASE / "inventory-clean.json"), professional_validation="BLOCKED", synthetic=models),
    )
    plate(c / "clean-wireframes.png", wireframes, 4)
    plate(c / "clean-cycles.png", renders, 4)
    repair = read(BASE / "repair-results.json")
    save(r / "repair.json", repair)
    pictures = []
    for name in ai_sources():
        p = BASE / "repair" / name / "visual"
        for label, sub in (
            ("original", "before"),
            ("import", "candidate-0-B"),
            ("merged", "candidate-1-C"),
            ("normals", "candidate-2-D"),
            ("SDK repair", "candidate-3-source_repaired"),
        ):
            pictures.append((name + " | " + label, Image.open(p / sub / "diagonal.png")))
    plate(c / "repair-cycles.png", pictures, 5)
    samples = BASE / "clean/sphere/compare/visual"
    for name, path in (
        ("sphere-source", samples / "before/diagonal.png"),
        ("sphere-decimate", samples / "candidate-7-decimate-0.500000000/diagonal.png"),
    ):
        shutil.copyfile(path, c / (name + ".png"))
    regression = {}
    for name, folder in (
        ("Scoop-independent", BASE / "ai/Scoop/independent"),
        ("Scoop-staged", BASE / "ai/Scoop/staged"),
        ("rock-3", BASE / "ai/rock-3/independent"),
        ("webp", BASE / "regress/webp/result"),
    ):
        entries = read(folder / "manifest.json")["lods"]
        assert all(digest(folder / v["file"]) == v["sha256"] for v in entries)
        regression[name] = entries
    for name in ("original", "LOD0"):
        clean = BASE / f"material/repack-{name}/cleanup"
        rec = read(clean / "accepted.json")
        assert rec["sha"] == digest(clean / "verified.glb")
        regression["repack-" + name] = dict(
            sha=rec["sha"], required_taps=rec["certificate"]["required_taps"], mae=rec["visual"]["mae"]
        )
    regression["webp-atlas"] = read(BASE / "variants/projected512/result.json")["verified_sha"]
    regression["webp-clean"] = digest(BASE / "cleanup/verified.glb")
    regression["pbr"] = {}
    for split, types in (
        ("dev", ("constant", "packed", "split", "panel", "mask")),
        ("validation", ("packed", "split", "mask")),
    ):
        summary = read(BASE / f"pbr-{split}/summary.json")
        regression["pbr"][split] = {
            key: {f: summary[key][f] for f in ("published", "lighting", "sha", "violations")} for key in types
        }
    regression["swap"] = read(BASE / "pbr-cleanup/result.json")["swapped"]
    regression["sheets"] = {
        k: v["states"]
        for k, v in read(BASE / "sheets/results.json").items()
        if isinstance(v, dict) and "states" in v
    }
    regression["shell"] = [
        __import__("json").loads(line) for line in (log / "shell.log").read_text().splitlines()
    ]
    regression["ctest"] = {
        p.stem: ("100% tests passed out of 6" in p.read_text()) for p in log.glob("sdk-*.log")
    }
    regression["blender"] = {
        p.stem: [s for s in p.read_text().splitlines() if s.startswith("ASSETOPT_BLENDER_")]
        for p in log.glob("blender*.log")
    }
    save(r / "regressions.json", regression)
    witness = {}
    for kind in ("gap", "layers", "scale-check/large", "scale-check/small"):
        d = BASE / "repair" / kind
        records = {}
        for k in "BCD":
            a = np.load(d / (k + "-0.npz"))
            records[k] = {n: a[n].tolist() for n in ("world", "triangles", "material", "normal", "uv")}
        witness[kind] = records
    save(r / "weld-witnesses.json", witness)
    for a, name in (
        (BASE / "reconstruction-admission.json", "reconstruction-admission"),
        (BASE / "provenance/veto-audit.json", "provenance-vetoes"),
    ):
        save(r / (name + ".json"), read(a))
    abcs = {}
    imgs = []
    for label in "ABC":
        d = BASE / "provenance"
        x = read(d / (label + ".json"))
        abcs[label] = {**x, "sampled_tree": read(d / (label + "-tree.json"))}
        folder = d / ("render-" + label)
        imgs.append((label + " | rock-3 original", Image.open(folder / "before/diagonal.png")))
        imgs.append(
            (label + " | diagnostic", Image.open(next(folder.glob("candidate-0-*")) / "diagonal.png"))
        )
        imgs.append((label + " | difference", Image.open(next(folder.glob("difference-*")) / "diagonal.png")))
    plate(c / "provenance-cycles.png", imgs, 3)
    save(b / "provenance.json", abcs)
    source = read(ROOT / "progress/v14/reports/source-identity.json")
    for row in source:
        assert (
            row["before"] == row["after"] == digest(ROOT / "Test AI glb models/Textures models" / row["path"])
        )
    scoop = ai_sources()["Scoop"]
    before = read(ROOT / "progress/v8/benchmarks/scoop.json")["original_sha"]
    assert before == digest(scoop)
    source.append(dict(path=str(scoop.relative_to(ROOT / "Test AI glb models")), before=before, after=before))
    save(r / "source-identities.json", source)
    original_jobs = {}
    for name in ai_sources():
        folder = BASE / "ai" / name / "independent"
        rep = read(folder / "report.json")
        protection = read(folder / "protection.json")
        original_jobs[name] = dict(
            lods=rep["accepted_lods"],
            performance=rep["performance"],
            peak=rep["resource_accounting"],
            actions=rep["repair"]["actions"],
            protection={
                k: protection[k]
                for k in (
                    "protected_area_fraction",
                    "protected_vertices",
                    "protected_faces",
                    "replay_supported",
                    "fully_locked_faces",
                    "eligible_edges_before_link_and_cost",
                    "region_face_counts",
                )
            },
            quality=rep["quality"],
        )
    save(r / "ai-baseline.json", original_jobs)
    shutil.copyfile(BASE / "material/reports/sample-4113.json", r / "sample-4113.json")
    with Image.open(BASE / "material/E-512/stage/p0.png") as raw:
        raw.crop((125, 231, 137, 244)).save(c / "sample-4113-raw.png")
    assert set(witness) == {"layers", "gap", "scale-check/large", "scale-check/small"}

    shutil.copyfile(BASE / "operator-rna.log", log / "operator-rna.log")
    for name in (
        "ai-jobs",
        "clean-jobs",
        "clean-sphere",
        "repair-jobs",
        "repair-metrics",
        "downstream",
        "compare",
    ):
        shutil.copyfile(BASE / (name + ".log"), log / (name + ".log"))


if __name__ == "__main__":
    suite(Path(sys.argv[1]))
