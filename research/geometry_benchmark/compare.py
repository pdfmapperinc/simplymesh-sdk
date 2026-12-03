"""Compare nominal budgets and actual SDK budgets with identical independent LOD0 gates."""

import sys
import time
from common import ROOT, BASE, LAB, BLENDER, digest, native, read, run, save


def geometry(src, out):
    q = native("quality", src, out)
    b = native("inspect", src)["analysis"]
    a = native("inspect", out)["analysis"]
    scan = native("intersections", src, out)["candidate"]
    failures = [v for p in q["primitives"] for v in p["quality"]["violations"]]
    for p, r in zip(a, b):
        for k in ("bow_tie_vertices", "coincident_faces", "nonmanifold_edges"):
            if p[k] > r[k]:
                failures.append(k)
        if p["edge_components"] != r["edge_components"]:
            failures.append("edge_components")
    if not q["same_payload"]:
        failures.append("material_payload")
    if not q["same_pivots"]:
        failures.append("pivots")
    if q["world_bounds_delta_over_diagonal"] > 0.002:
        failures.append("world_bounds")
    if scan["status"] != "passed" or scan["new_forbidden"] or scan["new_uncertain"]:
        failures.append("intersection")
    return dict(
        quality=q,
        analysis=a,
        scan={
            k: scan[k]
            for k in ("status", "new_forbidden", "new_uncertain", "confirmed", "numerically_ambiguous")
        },
        violations=sorted(set(failures)),
    )


def bench(folder):
    source = folder / "original.glb"
    adapter = BASE / "baselines"
    original = native("inspect", source)
    count = original["metrics"]["triangles"]
    output = folder / "compare"
    output.mkdir(exist_ok=True)
    run([adapter, "dump", source, output / "input.json"], output / "dump.log")
    rows = {}
    stages = {}
    candidates = {}
    for pct in (75, 50, 25, 10):
        d = folder / ("sdk-" + str(pct))
        entry = read(d / "manifest.json")["lods"][0]
        name = "sdk-" + str(pct)
        rows[name] = dict(
            method="SDK",
            budget=pct / 100,
            track="requested",
            generator=read(d.with_suffix(".timing.json")),
            fallback=entry["fallback"],
        )
        candidates[name] = d / entry["file"]
        targets = [("requested", pct / 100), ("sdk-count", entry["triangles"] / count)]
        for track, ratio in targets:
            for method in ("raw", "decimate"):
                key = f"{method}-{ratio:.9f}"
                name = f"{method}-{pct}-{track}"
                if key not in stages:
                    glb = output / (key + ".glb")
                    if method == "raw":
                        time_info = run([adapter, "raw", source, glb, ratio], output / (key + ".log"))
                    else:
                        dump = output / (key + ".json")
                        time_info = run(
                            [
                                BLENDER,
                                "-b",
                                "--factory-startup",
                                "--python-exit-code",
                                "1",
                                "--python",
                                LAB / "decimate.py",
                                "--",
                                output / "input.json",
                                dump,
                                ratio,
                            ],
                            output / (key + ".log"),
                        )
                        time_info["encoding"] = run(
                            [adapter, "encode", source, glb, dump], output / (key + "-encode.log")
                        )
                    stages[key] = (glb, time_info)
                glb, t = stages[key]
                rows[name] = dict(method=method, budget=ratio, track=track, generator=t, fallback=False)
                candidates[name] = glb
    # Batch the reference renders once. Every candidate is evaluated with the LOD0 limits.
    files = list(dict.fromkeys(candidates.values()))
    rendered = output / "visual"
    rt = run(
        [
            sys.executable,
            ROOT / "tools/visual_qa.py",
            "--blender",
            BLENDER,
            "--source",
            source,
            "--out",
            rendered,
            "--size",
            256,
            *[arg for f in files for arg in ("--candidate", f)],
        ],
        output / "render.log",
        timeout=900,
    )
    visuals = read(rendered / "visual_report.json")["comparisons"]
    byfile = {}
    for i, f in enumerate(files):
        start = time.monotonic()
        g = geometry(source, f)
        v = visuals[f"candidate-{i}-{f.stem}"]
        byfile[f] = dict(
            path=str(f.relative_to(BASE)),
            sha=digest(f),
            bytes=f.stat().st_size,
            geometry=g,
            visual=v,
            geometry_scan_seconds=time.monotonic() - start,
            pass_common=not g["violations"] and v["passed_sampled_views"],
        )
    for key, f in candidates.items():
        rows[key].update(byfile[f])
    save(
        output / "result.json",
        dict(
            source_sha=digest(source),
            original=original,
            original_bytes=source.stat().st_size,
            render_batch=rt,
            rows=rows,
        ),
    )
    print(
        folder.name,
        [(k, v["geometry"]["quality"]["output"]["triangles"], v["pass_common"]) for k, v in rows.items()],
        flush=True,
    )


if __name__ == "__main__":
    for name in sys.argv[1:] or ("plane", "relief", "sphere"):
        bench(BASE / "clean" / name)
