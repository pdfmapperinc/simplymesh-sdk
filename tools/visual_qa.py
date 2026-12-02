"""Compare asset thumbnails with a fixed Blender/Cycles CPU render setup."""
import argparse
import json
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blender", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--candidate", type=Path, action="append", default=[])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--size", type=int, choices=(160, 256, 384, 512), default=256)
    parser.add_argument("--gate", action="store_true", help="Exit 2 if any sampled comparison fails")
    parser.add_argument("--regression-views", action="store_true")
    args = parser.parse_args()
    if not args.reference and not args.candidate:
        parser.error("provide --reference or --candidate")
    for path in (args.source, *([args.reference] if args.reference else []), *args.candidate):
        if not path.is_file():
            parser.error(f"missing GLB: {path}")
    args.out.mkdir(parents=True)
    renderer = Path(__file__).resolve().parents[1] / "blender_headless" / "visual_qa.py"
    command = [str(args.blender.resolve()), "--background", "--factory-startup", "--python-exit-code", "1",
               "--python", str(renderer), "--", * (["--regression"] if args.regression_views else []), str(args.out.resolve()), str(args.size), str(args.source.resolve()),
               str(args.reference.resolve()) if args.reference else "-", *[str(p.resolve()) for p in args.candidate]]
    with (args.out / "blender.log").open("wb") as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=600)
    report = args.out / "visual_report.json"
    print(report)
    if args.gate:
        comparisons = json.loads(report.read_text(encoding="utf-8"))["comparisons"]
        if not comparisons or not all(v["passed_sampled_views"] for v in comparisons.values()):
            raise SystemExit(2)


if __name__ == "__main__":
    main()
