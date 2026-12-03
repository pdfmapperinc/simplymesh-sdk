"""Re-run the five 512-square new-UV jobs to isolate the cost of decode, BVH and independent QA."""

from pathlib import Path
import subprocess
import sys
import time
from inventory import Raw, sha
from oracle import read, save
from assessment import diagnose
from study import NATIVE


def run(root, work, report):
    t = work / "profile"
    t.mkdir()
    result = {}
    for entry in read(report / "reports/selection.json"):
        name = entry["id"]
        src = root / entry["path"]
        result[name] = {}
        for mode in ("new512", "optimized512"):
            d = work / "cast" / name / mode
            if not d.exists():
                continue
            dst = src if mode == "new512" else work / "baseline" / name / "LOD0.glb"
            folder = t / (name + "-" + mode)
            start = time.monotonic()
            proc = subprocess.run(
                [NATIVE, "cast", src, dst, d / "plan.json", folder], capture_output=True, timeout=61
            )
            elapsed = time.monotonic() - start
            if proc.returncode != 4:
                raise RuntimeError(proc.stderr.decode())
            a = read(folder / "cast.json")
            original = read(d / "stage/cast.json")
            if sha(folder / "diagnostic-only.glb") != original["diagnostic_sha"]:
                raise ValueError("diagnostic changed")
            row = diagnose(src, dst, d)
            result[name][mode] = dict(
                input_decode_ms=a["input_decode_ms"],
                source_index_ms=a["source_index_ms"],
                both_indices_ms=a["index_ms"],
                native_total_ms=a["total_ms"],
                native_wall_s=elapsed,
                output_sha=a["diagnostic_sha"],
                independent_glb_decode_ms=row["independent_decode_ms"],
                independent_surface_qa_ms=row["independent_surface_qa_ms"],
            )
            for fn in (Raw.acc, Raw.primitive, Raw.image):
                fn.cache_clear()
    save(report / "benchmarks/phase-timing.json", result)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
