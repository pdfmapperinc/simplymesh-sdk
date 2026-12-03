"""Summarize completed jobs with their measured costs, refusals and source identities."""

from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path
import shutil
import statistics

from inventory import Raw, sha
from oracle import read, save
from strategy import Option, choose, resolution_plan
from reliability.cleanup import cost


def graph_stats(model):
    return {
        k: model[k]
        for k in (
            "bytes",
            "triangles",
            "render_vertices",
            "geometry_vertices",
            "components",
            "boundary_edges",
            "nonmanifold_edges",
            "degenerate_triangles",
        )
    }


def strategy_controls():
    base = Option("REUSE", "target", True, True, True, True, True, (100, 50, 80, 30))
    few = replace(base, strategy="REPACK", cost=(90, 40, 80, 30))
    projected = replace(base, strategy="REPROJECT", cost=(180, 100, 160, 36))
    bad = replace(base, geometry_ok=False)
    cases = [
        ("retain_working_uv", base, [projected], False, "REUSE"),
        ("economical_repack", base, [few], False, "REPACK"),
        ("new_uv_required", base, [projected], True, "REPROJECT"),
        ("missing_channel", base, [replace(projected, all_channels=False)], True, "RETAIN_ORIGINAL"),
        ("untrusted_geometry", bad, [replace(few, target_sha="other")], False, "REJECT"),
    ]
    results = {}
    for name, ref, options, forced, expected in cases:
        result = choose(ref, options, forced)
        if result != expected:
            raise ValueError(name)
        results[name] = result
    return results


def run(root, work, report):
    bench, rep = report / "benchmarks", report / "reports"
    inventory = read(rep / "corpus-inventory.json")["models"]
    select = {i["path"]: i for i in read(rep / "selection.json")}
    identities = []
    admission = []
    real = {}
    materials = {}
    geometries = {}
    visual = {}
    strategies = {}
    plans = {}
    for m in inventory:
        src = root / m["path"]
        identity = sha(src)
        if identity != m["sha256"]:
            raise ValueError(f"modified source: {src}")
        identities.append(dict(path=m["path"], before=m["sha256"], after=identity))
        old = m["admission_v12"]
        semantic = old["reasons"]["semantic"]
        resources = [r for r in old["reasons"]["resources"] if r != "source_face_limit"]
        if m["instance_triangles"] > 12288:
            resources.append("source_face_limit")
        status = (
            "RESOURCE_LIMIT" if resources else ("UNSUPPORTED_CONFIGURATION" if semantic else old["status"])
        )
        if status == "RESOURCE_LIMIT" and not resources:
            status = "STRUCTURALLY_ELIGIBLE"
        elif not resources and not semantic and status == "SUPPORTED":
            status = "STRUCTURALLY_ELIGIBLE"
        if m["path"] in select and not resources and not semantic:
            status = "TESTED_REJECTED_ATLAS"
        admission.append(
            dict(
                path=m["path"],
                sha=identity,
                v12=old,
                v13=status,
                resources=resources,
                semantics=semantic,
                reuse_observations=m["reuse_raster_observations"],
                tested=m["path"] in select,
            )
        )
        if m["path"] not in select:
            continue
        name = select[m["path"]]["id"]
        s = read(work / "assessment" / name / "result.json")
        j = work / "baseline" / name
        r = read(j / "report.json")
        p = s["production"]
        lod = r["lod_candidates"][0]
        accepted = r["accepted_lods"]
        if sha(j / "source_original.glb") != identity:
            raise ValueError(name + " snapshot")
        a = cost(src)
        real[name] = dict(
            split=select[m["path"]]["split"],
            original=dict(**graph_stats(m), cost=a),
            source_uv=s["source_uv"],
            status=r["status"],
            source_material=m["materials"],
            timing=read(work / "baseline" / (name + "-timing.json")),
            peak_worker_rss_bytes=p["resources"]["peak_rss_bytes"],
            performance=p["performance"],
            accepted=accepted,
            repair=p["repair"],
            intersection=p["intersection"],
            attempts_per_plan_primitive=p["attempts"],
            errors=p["errors"],
            reasons=[
                dict(target=pr["target_triangles"], status=pr["status"], reason=pr["reason"])
                for pr in lod["primitives"]
            ],
            lod_cost=cost(j / accepted[0]["file"]) if accepted else None,
            identity_of_all_material_bindings=p.get("binding_identity"),
            variants={},
            E="NOT_APPLICABLE: no active scalar texture on the real source",
        )
        geom = {
            phase: [{k: v for k, v in pr.items() if isinstance(v, (int, float))} for pr in table]
            for phase, table in r["analysis"].items()
            if isinstance(table, list) and all(isinstance(pr, dict) for pr in table)
        }
        geometries[name] = dict(
            analysis=geom,
            input=r["input"],
            lod_metrics=lod["metrics"],
            decoded=lod.get("decoded_quality"),
            casts={},
        )
        visual[name] = dict(production=p.get("visual"), casts={})
        materials[name] = dict(source_probe=s["real_probe"], casts={})
        raw = Raw(src)
        plan = resolution_plan(raw)
        plans[name] = dict(plan=plan, source_uv=s["source_uv"], observations={})
        target = accepted[0]["sha256"] if accepted else identity
        chosen = real[name]["lod_cost"] or a
        baseline = Option(
            "RETAIN_ORIGINAL" if accepted and accepted[0]["fallback"] else "REUSE",
            target,
            bool(p.get("binding_identity")),
            bool(accepted),
            bool(accepted),
            bool(p.get("binding_identity")),
            bool(p.get("visual", {}).get("passed")),
            tuple(chosen[k] for k in ("file", "active_image_bytes", "rgba8_estimate", "render_vertices")),
        )
        opts = []
        for case, c in s["casts"].items():
            n = c["native"]
            stage = work / "cast" / name / case / "stage"
            f = next(
                path for path in (stage / "candidate.glb", stage / "diagnostic-only.glb") if path.exists()
            )
            cc = cost(f)
            if cc["sha"] != c["artifact_sha"] or n["size"] not in plan["tiers"]:
                raise ValueError(case)
            real[name]["variants"][case] = dict(
                cost=cc,
                triangles=accepted[0]["triangles"] if case.startswith("optimized") else m["triangles"],
                native=n,
                elapsed_s=c["cast_run_elapsed"],
                assessment_s=c["diagnostic_assessment_seconds"],
                published=c["published"],
                violations=c["violations"],
            )
            materials[name]["casts"][case] = {
                k: c[k]
                for k in (
                    "valid_texels",
                    "stored_rgba8_max",
                    "sampled_surface_rgb",
                    "sampled_alpha",
                    "probes",
                    "worst",
                    "chart_statistics",
                    "artifact_sha",
                )
            }
            geometries[name]["casts"][case] = {
                k: c[k]
                for k in (
                    "geometry_corner_positions_match",
                    "corner_attribute_delta",
                    "normal_direction_max_deg",
                )
            }
            if "geometry" in c:
                geometries[name]["casts"][case]["decoded"] = c["geometry"]
            if "visual" in c:
                visual[name]["casts"][case] = c["visual"]
            plans[name]["observations"][case] = dict(
                rgb=c["sampled_surface_rgb"],
                empty_charts=n["empty_charts"],
                subpixel_faces=n["subpixel_faces"],
                stretch=n["stretch"],
                overlap=n["overlap"],
                states=n["states"],
                published=c["published"],
            )
            # A diagnostic has no verified digest and cannot participate in publication.
            key = read(stage / "cast.json")
            opt = Option(
                "REPROJECT",
                key["target_sha"],
                True,
                c["geometry_corner_positions_match"],
                key["accepted_mapping"],
                c["published"]
                and c["sampled_surface_rgb"]["max"] <= 0.08
                and c["sampled_surface_rgb"]["p95"] <= 0.028,
                c.get("visual", {}).get("passed", False),
                tuple(cc[k] for k in ("file", "active_image_bytes", "rgba8_estimate", "render_vertices")),
            )
            opts.append(opt)
        strategies[name] = dict(
            selected=choose(baseline, opts), reference=asdict(baseline), options=[asdict(o) for o in opts]
        )
        for f in (Raw.acc, Raw.primitive, Raw.image):
            f.cache_clear()
    dist = {}
    for key in graph_stats(inventory[0]):
        vals = [m[key] for m in inventory]
        dist[key] = dict(min=min(vals), median=statistics.median(vals), max=max(vals))
    dist["unique_active_image_sha"] = len({m["images"][0]["sha256"] for m in inventory})
    dist["material_layouts"] = dict(
        Counter(
            ",".join(sorted(mat["bindings"])) + " / " + mat["alpha"]
            for m in inventory
            for mat in m["materials"]
        )
    )
    for path, obj in [
        (rep / "source-identity.json", identities),
        (rep / "backend-admission.json", admission),
        (bench / "corpus-distribution.json", dist),
        (bench / "real-world.json", real),
        (bench / "resolution.json", plans),
        (rep / "material-qa.json", materials),
        (rep / "geometry-qa.json", geometries),
        (rep / "visual-qa.json", visual),
        (rep / "strategy.json", dict(real=strategies, controls=strategy_controls())),
    ]:
        save(path, obj)
    for split in ("dev", "validation"):
        rows = read(work / ("pbr-" + split) / "summary.json")
        for name, row in rows.items():
            f = work / ("pbr-" + split) / name / "result.json"
            if f.is_file() and isinstance(row, dict) and row.get("published"):
                job = read(f)
                row.update(
                    cycles=job["cycles"],
                    second=job["alternate_lighting"],
                    source=job["plan"]["source_sha"],
                    cost=cost(f.parent / "verified.glb"),
                    native_rss=job["peak_native_rss_bytes"],
                )
        save(bench / ("pbr-" + split + ".json"), rows)
    shutil.copyfile(work / "pbr-cleanup/result.json", rep / "pbr-cleanup.json")
    shutil.copyfile(work / "renderer-final/results.json", rep / "renderer.json")


if __name__ == "__main__":
    import sys

    run(*map(Path, sys.argv[1:]))
