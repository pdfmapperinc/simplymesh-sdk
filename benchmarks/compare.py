"""Compare the independent CPU backend and Blender Decimate at a matched triangle count."""
import argparse
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

project = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project / "tests"))
from fixture import grid


def run_json(command, codes=(0,)):
    process = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=120)
    if process.returncode not in codes:
        raise RuntimeError(process.stderr or process.stdout)
    return json.loads(process.stdout)


def decimate(blender, folder, source, ratio, suffix):
    baseline = folder / f"decimate-{suffix}.glb"
    timing = folder / f"decimate-{suffix}.json"
    start = time.perf_counter()
    process = subprocess.run(
        [blender, "--background", "--factory-startup", "--python-exit-code", "1",
         "--python", project / "benchmarks" / "blender_decimate.py", "--",
         source, baseline, str(ratio), timing],
        capture_output=True, text=True, timeout=120,
    )
    elapsed = (time.perf_counter() - start) * 1000
    if process.returncode:
        raise RuntimeError(process.stdout + process.stderr)
    return baseline, json.loads(timing.read_text()), elapsed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--blender", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--scan-quality", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.runs <= 10:
        parser.error("--runs must be 1–10")
    folder = args.out.resolve()
    folder.mkdir(parents=True)
    source = args.input.resolve() if args.input else folder / "curved-checker.glb"
    if not args.input:
        grid(source, size=64, curvature=0.025)
    cli = args.cli.resolve()
    before = run_json([cli, "inspect", source])["metrics"]["triangles"]
    cpu_run_ms, blender_run_ms, evaluation_ms = [], [], []
    for run in range(args.runs):
        package = folder / f"native-{run}"
        start = time.perf_counter()
        run_json([cli, "optimize", source, "--out", package, "--levels", "1"], (0, 2))
        cpu_run_ms.append((time.perf_counter() - start) * 1000)
        report = json.loads((package / "report.json").read_text())
        accepted = report["accepted_lods"]
        if not accepted or accepted[0]["lod"] != 0 or accepted[0].get("fallback"):
            raise RuntimeError("The native backend did not publish a reduced LOD0 for this asset")
        native = package / accepted[0]["file"]
        target = accepted[0]["triangles"]
        baseline, blender_metrics, elapsed = decimate(args.blender.resolve(), folder, source, target / before, run)
        blender_run_ms.append(elapsed)
        evaluation_ms.append(blender_metrics["evaluation_ms"])
    native_quality = run_json([cli, "quality", source, native])
    blender_quality = run_json([cli, "quality", source, baseline])
    decimate_triangles = blender_quality["output"]["triangles"]
    result = {
        "input": source.name,
        "input_triangles": before,
        "runs": args.runs,
        "runtime": run_json([cli, "version", "--json"]),
        "blender": blender_metrics["blender"],
        "triangle_budget_matched_within_2_percent": abs(target - decimate_triangles) / target <= 0.02,
        "native": {"triangles": target, "glb_bytes": native.stat().st_size,
                   "process_wall_ms_median": statistics.median(cpu_run_ms), "quality": native_quality},
        "decimate": {"triangles": decimate_triangles, "glb_bytes": baseline.stat().st_size,
                     "blender_process_wall_ms_median": statistics.median(blender_run_ms),
                     "modifier_evaluation_ms_median": statistics.median(evaluation_ms), "quality": blender_quality},
        "timing_notes": "Wall times include process startup. Native wall time includes QA and export reread; Blender wall time includes startup, import and export.",
    }
    if args.scan_quality:
        samples = []
        for keep in sorted({target / before, 0.55, 0.70, 0.85, 0.95, 1.0}):
            candidate, _, _ = decimate(args.blender.resolve(), folder, source, keep, f"quality-{keep:.5f}")
            checked = run_json([cli, "quality", source, candidate])
            violations = sorted({v for p in checked["primitives"] for v in p["quality"]["violations"]})
            samples.append({"keep": keep, "triangles": checked["output"]["triangles"], "violations": violations})
        result["decimate_quality_scan"] = samples

    (folder / "comparison.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({key: result[key] for key in ("input", "input_triangles", "triangle_budget_matched_within_2_percent")}))
    for name in ("native", "decimate"):
        row = result[name]
        quality = row["quality"]["primitives"][0]["quality"]
        print(name, row["triangles"], row["glb_bytes"], quality["surface_p95_over_diagonal"],
              quality["sampled_max_over_diagonal"], quality["violations"])


if __name__ == "__main__":
    main()
