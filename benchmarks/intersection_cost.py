"""Repeated Release measurements on explicitly supplied inputs, in fresh processes."""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path


def run(args, acceptable):
    process = subprocess.run(args, capture_output=True, text=True, timeout=120)
    if process.returncode not in acceptable:
        raise RuntimeError((args, process.returncode, process.stderr))
    return process.stdout


def main():
    parser = argparse.ArgumentParser()
    for name in ("cli", "baseline", "asset", "lod", "small", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = {"scans": [], "optimize_small": []}
    with tempfile.TemporaryDirectory() as scratch:
        for trial in range(3):
            for name, paths in [("scoop", [args.asset, args.lod]), ("small", [args.small])]:
                data = json.loads(run([args.cli, "intersections", *paths], {0, 4}))
                row = {"trial": trial + 1, "asset": name, "memory": data["process_memory"]}
                for phase in ("original", "candidate"):
                    if phase in data:
                        row[phase] = {key: data[phase][key] for key in (
                            "complete", "status", "prepare_ms", "build_ms", "broad_ms", "narrow_ms", "total_ms",
                            "potential_pairs", "pair_tests", "index_capacity_bytes", "new_forbidden")}
                result["scans"].append(row)
            for cli in ([args.baseline, args.cli] if trial % 2 == 0 else [args.cli, args.baseline]):
                version = run([cli, "version"], {0}).strip()
                output = Path(scratch) / f"{version}-{trial}"
                run([cli, "optimize", args.small, "--levels", "1", "--out", output], {2})
                report = json.loads((output / "report.json").read_text())
                lod, = report["accepted_lods"]
                result["optimize_small"].append({
                    "trial": trial + 1, "version": version, "triangles": lod["triangles"], "sha256": lod["sha256"],
                    "performance": report["performance"], "memory": report["resource_accounting"]})
    args.out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
