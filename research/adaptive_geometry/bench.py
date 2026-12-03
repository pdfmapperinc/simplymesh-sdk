"""Run immutable production and offline geometry candidates on a common decoded reference."""

import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research/geometry_benchmark"))
from common import BLENDER, LAB, MODELS, native, save, read, digest, run, visual_job
from compare import geometry

WORK = Path(os.environ.get("V16_WORK", ROOT / "out/v16")).resolve()
ADAPTER = Path(os.environ.get("V16_BASELINES", ROOT / "out/v16/build/baseline_study/baselines"))
UPDATE = Path(os.environ.get("V16_PLACEMENT", WORK / "build/placement"))


def call(args, log, codes=(0,), timeout=300):
    v = run(args, log, codes=codes, timeout=timeout)
    return {k: v[k] for k in ("seconds", "max_process_rss_bytes", "code")}


def analyze(src):
    z = native("inspect", src)
    scan = native("intersections", src)["original"]
    return dict(
        metrics=z["metrics"],
        analysis=[{k: v for k, v in p.items() if k != "boundary_regions"} for p in z["analysis"]],
        scan={
            k: scan[k]
            for k in (
                "confirmed",
                "semantic_unknown",
                "complete",
                "numerically_ambiguous",
                "degenerate_faces",
            )
        },
    )


def evaluate(src, cand, d):
    started = time.monotonic()
    g = geometry(src, cand)
    geom_time = time.monotonic() - started
    vis = call(
        [
            sys.executable,
            ROOT / "tools/visual_qa.py",
            "--blender",
            BLENDER,
            "--source",
            src,
            "--candidate",
            cand,
            "--out",
            d / "visual",
            "--size",
            256,
        ],
        d / "visual.log",
        timeout=600,
    )
    v = next(iter(read(d / "visual/visual_report.json")["comparisons"].values()))
    return dict(
        sha=digest(cand),
        bytes=cand.stat().st_size,
        quality=g["quality"],
        scan=g["scan"],
        violations=g["violations"],
        views=v["views"],
        visual=v["passed_sampled_views"],
        iou=v["worst_iou"],
        mae=v["worst_masked_rgb_mae_linear"],
        geometry_and_scan_seconds=geom_time,
        visual_process=vis,
        pass_common=not g["violations"] and v["passed_sampled_views"],
    )


def case(src, name, method, pct):
    d = WORK / "cases" / name / f"{method}-{pct}"
    d.mkdir(parents=True, exist_ok=True)
    out = d / "result.json"
    if out.exists():
        if read(out)["source_sha"] != digest(src):
            raise ValueError("Changed reference")
        return
    r = dict(
        name=name, method=method, requested_fraction=pct / 100, source_sha=digest(src), published=False
    )
    start = time.monotonic()
    folder = d.parent
    try:
        if not (folder / "input.json").exists():
            save(folder / "input.json", analyze(src))
        original = read(folder / "input.json")
        if method == "sdk":
            v = visual_job(src, d / "sdk", "--levels", 1, "--ratio", pct / 100)
            r["generator"] = {k: v[k] for k in ("seconds", "max_process_rss_bytes", "code")}
            report = read(d / "sdk/report.json")
            lods = report["accepted_lods"]
            r["native"] = report["performance"]
            r["worker_peak"] = report["resource_accounting"]
            if not lods:
                raise ValueError("no accepted LOD")
            r["fallback"] = lods[0]["fallback"]
            cand = d / "sdk" / lods[0]["file"]
        elif method == "raw":
            cand = d / "diagnostic.glb"
            r["generator"] = call([ADAPTER, "raw", src, cand, pct / 100], d / "raw.log")
        elif method == "decimate":
            if any(set(p["attribute_streams"]) - {"NORMAL", "TEXCOORD_0"} for p in original["analysis"]):
                raise ValueError("unsupported Blender adapter attribute; preserve original")
            dump = d / "source.json"
            cand = d / "diagnostic.glb"
            r["decode"] = call([ADAPTER, "dump", src, dump], d / "decode.log")
            r["generator"] = call(
                [
                    BLENDER,
                    "-b",
                    "--factory-startup",
                    "--python-exit-code",
                    1,
                    "--python",
                    LAB / "decimate.py",
                    "--",
                    dump,
                    d / "mesh.json",
                    pct / 100,
                ],
                d / "decimate.log",
            )
            r["export"] = call([ADAPTER, "encode", src, cand, d / "mesh.json"], d / "export.log")
        else:
            # The standalone executable repeats admission; no staged seed or publication.
            cand = d / "diagnostic.glb"
            r["generator"] = call(
                [UPDATE, method, src, cand, pct / 100, d / "update.json"], d / "update.log", codes=(0, 4)
            )
            r["backend"] = read(d / "update.json")
            if r["generator"]["code"] != 0:
                raise ValueError(r["backend"]["reason"])
        r.update(evaluate(src, cand, d))
        r["status"] = "passed" if r["pass_common"] else "veto"
    except (ValueError, RuntimeError, subprocess.TimeoutExpired, FileNotFoundError) as e:
        r.update(status="unavailable", reason=str(e)[:1200], pass_common=False)
    assert digest(src) == r["source_sha"]
    r["total_seconds"] = time.monotonic() - start
    save(out, r)
    print(
        name,
        method,
        pct,
        r["status"],
        r.get("quality", {}).get("output", {}).get("triangles"),
        r.get("reason", "")[:120],
        flush=True,
    )


def source(name):
    if name in ("sphere", "plane", "relief"):
        p = ROOT / "out/v15/clean" / name / "original.glb"
        if not p.exists():
            p = WORK / "fixtures" / (name + ".glb")
            if not p.exists():
                from fixtures16 import historic_fixture

                p.parent.mkdir(parents=True, exist_ok=True)
                historic_fixture(name, p)
        expected = read(ROOT / "progress/v15/reports/inventory.json")["synthetic"][name]["sha"]
        if digest(p) != expected:
            raise ValueError("INPUT_CHANGED: v15 reference " + name)
        return p
    if (MODELS / (name + ".glb")).exists():
        return MODELS / (name + ".glb")
    return WORK / "fixtures" / (name + ".glb")


if __name__ == "__main__":
    for name in sys.argv[1].split(","):
        for pct in map(int, sys.argv[3].split(",")):
            for method in sys.argv[2].split(","):
                case(source(name), name, method, pct)
