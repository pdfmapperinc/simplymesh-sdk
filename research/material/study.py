"""Run a bounded experiment in a fresh directory. Publication requires all decoded QA."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from check import evaluate, LIMITS
from oracle import read, save, digest

CLI = Path(os.environ.get("ASSETOPT_CLI", "build/mac-arm64-cpu-release/assetopt"))
BLENDER = Path(os.environ.get("ASSETOPT_BLENDER", "/Applications/Blender.app/Contents/MacOS/Blender"))
NATIVE = Path(os.environ.get("ASSETOPT_MATERIAL", "out/v11/material"))


def publish(source, target, candidate, verified, dest, cancel):
    if not verified["passed"] or cancel.exists():
        raise ValueError("incomplete_or_cancelled")
    data = candidate.read_bytes()
    if [digest(source), digest(target), hashlib.sha256(data).hexdigest()] != verified["hashes"]:
        raise ValueError("identity_changed")
    fd, name = tempfile.mkstemp(dir=dest.parent)
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        if cancel.exists():
            raise ValueError("cancelled")
        os.link(name, dest)
    finally:
        os.unlink(name)
    assert digest(dest) == verified["hashes"][-1]


def geometry(cmd):
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode not in (0, 4):
        raise RuntimeError(proc.stderr + proc.stdout[-500:])
    import json

    return json.loads(proc.stdout)


def cycles(source, target, candidate, work):
    def render(name, extra):
        out = work / name
        cmd = [
            sys.executable,
            "tools/visual_qa.py",
            "--blender",
            BLENDER,
            "--size",
            "256",
            "--source",
            source,
            "--candidate",
            candidate,
            "--out",
            out,
            *extra,
        ]
        subprocess.run(cmd, check=True, capture_output=True, timeout=620)
        report = read(out / "visual_report.json")
        return {
            k: {"passed": v["passed_sampled_views"], "worst_iou": v["worst_iou"], "views": v["views"]}
            for k, v in report["comparisons"].items()
        }

    start = time.monotonic()
    results = {"original_vs_atlas": render("cycles", [])}
    if digest(source) != digest(target):
        results["repaired_and_target_vs_atlas"] = render("cycles-target", ["--reference", target])
    return results, round(1000 * (time.monotonic() - start), 2)


def one(
    source, target, work, strategy, size, project=False, lod=None, diagnostic_export=False, linear_pbr=False
):
    if not __debug__:
        raise RuntimeError("Independent QA requires Python assertions enabled")
    work.mkdir(parents=True, exist_ok=False)
    before = [digest(source), digest(target)]
    packet = dict(source_sha=before[0], target_sha=before[1], size=size, strategy=strategy, project=project)
    if linear_pbr:
        packet["linear_pbr"] = True
    if diagnostic_export:
        packet["diagnostic_export"] = True
    save(work / "plan.json", dict(packet, cancel_file=str(work / "cancel")))
    stage = work / "stage"
    timer = ["/usr/bin/time", "-l"] if sys.platform == "darwin" else []
    proc = subprocess.run(
        [*timer, NATIVE, "cast", source, target, work / "plan.json", stage],
        capture_output=True,
        text=True,
        timeout=75,
    )
    if proc.returncode not in (0, 4):
        raise RuntimeError(proc.stderr[:500])
    rss = re.search(r"(\d+)\s+maximum resident set size", proc.stderr)
    native = read(stage / "cast.json")
    assert (proc.returncode == 0) == native["accepted_mapping"]
    row = dict(
        plan=packet,
        cast=native,
        limits=LIMITS,
        peak_native_rss_bytes=int(rss[1]) if rss else None,
        source_bytes=source.stat().st_size,
        target_bytes=target.stat().st_size,
        published=False,
        violations=[],
    )
    if not native["accepted_mapping"]:
        row["violations"].append("incomplete_surface_or_uv")
    else:
        candidate = stage / "candidate.glb"
        hashes = before + [digest(candidate)]
        assert hashes[-1] == native["candidate_sha"]
        t = time.monotonic()
        row["material"] = evaluate(source, target, stage, linear_pbr=linear_pbr)
        if linear_pbr:
            from pbr.qa import evaluate as linear_qa

            row["linear_pbr"] = linear_qa(source, target, stage)
            row["violations"] += row["linear_pbr"]["violations"]
        row["material_qa_ms"] = 1000 * (time.monotonic() - t)
        row["violations"] += row["material"]["violations"]
        quality = geometry([CLI, "quality", target, candidate])
        scan = geometry([CLI, "intersections", target, candidate])
        save(work / "geometry.json", quality)
        save(work / "intersections.json", scan)
        geom = [reason for p in quality["primitives"] for reason in p["quality"]["violations"]]
        row["geometry"] = dict(
            input=quality["input"],
            output=quality["output"],
            same_pivots=quality["same_pivots"],
            bounds_delta=quality["world_bounds_delta_over_diagonal"],
            raw_violations=geom,
            scan_status=scan["candidate"]["status"],
            new_forbidden=scan["candidate"]["new_forbidden"],
            new_uncertain=scan["candidate"]["new_uncertain"],
        )
        row["violations"] += sorted(
            set(geom) - ({"uv_p95_budget_exceeded"} if strategy == "new" else set())
        )
        if (
            not quality["same_pivots"]
            or quality["world_bounds_delta_over_diagonal"] != 0
            or scan["candidate"]["status"] != "passed"
            or scan["sha256"] != hashes[-1]
        ):
            row["violations"].append("geometry_or_intersection")
        if before[0] != before[1]:
            if lod:
                subprocess.run(
                    [CLI, "validate", lod / "manifest.json"], check=True, capture_output=True, timeout=120
                )
                job = read(lod / "report.json")
                entry = next(
                    (
                        e
                        for e in job["accepted_lods"]
                        if e["sha256"] == before[1]
                        and not e["fallback"]
                        and e["verification"] == "sampled_visual"
                    ),
                    None,
                )
                if entry and digest(lod / "source_original.glb") == before[0]:
                    row["accepted_target"] = entry
                    source_count = sum(
                        len(v["ordered_wedges"]) // 3 for v in read(stage / "keys.json")["source"]
                    )
                    if entry["triangles"] >= source_count:
                        row["violations"].append("target_not_reduced")
                else:
                    row["violations"].append("target_lineage")
            else:
                row["violations"].append("unverified_modified_target")
        row["cycles"], row["visual_ms"] = cycles(source, target, candidate, work)
        if not all(v["passed"] for suite in row["cycles"].values() for v in suite.values()):
            row["violations"].append("cycles")
        if linear_pbr:
            from pbr.lighting import compare

            row["alternate_lighting"] = compare(BLENDER, source, candidate, work / "light-rotated")
            if not row["alternate_lighting"]["passed"]:
                row["violations"].append("alternate_lighting")
        row["candidate_bytes"] = candidate.stat().st_size
        if not row["violations"]:
            verified = dict(passed=True, hashes=hashes)
            publish(source, target, candidate, verified, work / "verified.glb", work / "cancel")
            row.update(published=True, verified_sha=digest(work / "verified.glb"))
    assert before == [digest(source), digest(target)]
    save(work / "result.json", row)
    return row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("work", type=Path)
    p.add_argument("split", choices=["development", "validation"])
    p.add_argument("--case", choices=["A", "B", "C", "webp", "mask", "islands", "triangle"])
    args = p.parse_args()
    w = args.work
    split = args.split
    d = w / "corpus" / split
    session = w / "runs" / split
    lod = w / ("dev-lod" if split == "development" else "val-lod")
    for name, source, target, strategy, size, job in [
        ("A", d / "panel.glb", d / "panel.glb", "reuse", 64, None),
        ("B", d / "panel.glb", d / "panel.glb", "new", 64, None),
        ("C", d / "optimized-source.glb", lod / "LOD0.glb", "new", 128, lod),
        (
            "webp",
            w / "regress/webp/webp.glb",
            w / "regress/webp/result/LOD0.glb",
            "new",
            128,
            w / "regress/webp/result",
        ),
        *(
            (key, d / (key + ".glb"), d / (key + ".glb"), "reuse", 32, None)
            for key in ("triangle", "mask", "islands")
        ),
    ]:
        if args.case and args.case != name:
            continue
        if name == "webp" and split == "development" and not args.case:
            continue
        row = one(source, target, session / name, strategy, size, job is not None, job)
        print(split, name, row["published"], row["violations"], flush=True)


if __name__ == "__main__":
    main()
