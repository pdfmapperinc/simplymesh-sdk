"""Execute the preselected real pilot in fresh job directories. Source GLBs are read-only."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from oracle import Raw, digest, save
from strategy import resolution_plan
from study import one, CLI, BLENDER


def baseline(src, job, levels=1):
    job.parent.mkdir(parents=True, exist_ok=True)
    if job.exists():
        raise FileExistsError(job)
    cmd = [
        sys.executable,
        "tools/run_visual_job.py",
        "--worker",
        CLI.with_name("assetopt_worker"),
        "--blender",
        BLENDER,
        src,
        "--out",
        job,
        "--levels",
        str(levels),
    ]
    start = time.monotonic()
    with (job.parent / (job.name + ".log")).open("x") as log:
        proc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=300)
    if proc.returncode not in (0, 2, 4) or not (job / "report.json").is_file():
        raise RuntimeError("missing worker evidence: " + str(job))
    row = json.loads((job / "report.json").read_text())
    assert {"success": 0, "partial": 2, "failed": 4}[row["status"]] == proc.returncode
    save(
        job.parent / (job.name + "-timing.json"),
        dict(seconds=time.monotonic() - start, returncode=proc.returncode, status=row["status"]),
    )
    print(
        job.name, row["status"], [(x["triangles"], x["fallback"]) for x in row["accepted_lods"]], flush=True
    )


def experiments(src, job, out):
    manifest = json.loads((job / "report.json").read_text())
    accepted = next(
        (x for x in manifest["accepted_lods"] if not x["fallback"] and x["verification"] == "sampled_visual"),
        None,
    )
    cases = [("identity", src, "reuse"), ("new", src, "new")]
    if accepted:
        target = job / accepted["file"]
        if digest(target) != accepted["sha256"]:
            raise ValueError("target digest changed")
        cases.append(("optimized", target, "new"))
    tiers = resolution_plan(Raw(src))["tiers"]
    for name, target, strategy in cases:
        for size in tiers:
            d = out / (name + str(size))
            start = time.monotonic()
            try:
                row = one(
                    src,
                    target,
                    d,
                    strategy,
                    size,
                    src != target,
                    job if src != target else None,
                    diagnostic_export=True,
                )
            except (RuntimeError, ValueError, AssertionError, subprocess.TimeoutExpired) as err:
                # Never promote a failed QA or an unfinished native staging file.
                if (d / "verified.glb").exists():
                    raise
                save(
                    d / "error.json",
                    dict(type=type(err).__name__, message=str(err)[:1000], published=False),
                )
                print(d.name, type(err).__name__, str(err)[:90], flush=True)
                break
            finally:
                if d.exists():
                    save(d / "elapsed.json", dict(seconds=time.monotonic() - start))
            print(out.name, name, size, row["published"], row["violations"], flush=True)
            if row["published"]:
                break
            # Retry only sampling failures or charts without enough pixels. Geometry/material veto persists.
            primitives = row["cast"]["primitives"]
            if any(p["degenerate"] or p["tiled"] for p in primitives):
                break
            if set(row["violations"]) - {
                "incomplete_surface_or_uv",
                "local_surface_color",
                "cycles",
                "uv_coverage_or_padding",
            }:
                break


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["baseline", "cast"])
    p.add_argument("selection", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--split", choices=["development", "validation"])
    args = p.parse_args()
    for model in json.loads(args.selection.read_text()):
        if args.split and model["split"] != args.split:
            continue
        source = args.root / model["path"]
        job = args.work / "baseline" / model["id"]
        if digest(source) != model["sha256"]:
            raise ValueError("stale source")
        if args.action == "baseline":
            baseline(source, job)
        else:
            experiments(source, job, args.work / "cast" / model["id"])
        assert digest(source) == model["sha256"]
