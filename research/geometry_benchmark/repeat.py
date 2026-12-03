"""Measure one complete nominal budget in a fresh directory, including the common verification pass."""

import sys
from common import ROOT, BASE, LAB, BLENDER, read, save, run, visual_job, digest
from compare import geometry


def repeat(name, method, pct):
    src = BASE / "clean" / name / "original.glb"
    d = BASE / "repeats" / f"{name}-{method}-{pct}"
    d.mkdir(parents=True)
    r = pct / 100
    if method == "sdk":
        t = visual_job(src, d / "sdk", "--levels", "1", "--ratio", r)
        candidate = d / "sdk/LOD0.glb"
    else:
        adapter = BASE / "baselines"
        candidate = d / "diagnostic.glb"
        if method == "raw":
            t = run([adapter, "raw", src, candidate, r], d / "raw.log")
        else:
            a = run([adapter, "dump", src, d / "in.json"], d / "dump.log")
            t = run(
                [
                    BLENDER,
                    "-b",
                    "--factory-startup",
                    "--python-exit-code",
                    "1",
                    "--python",
                    LAB / "decimate.py",
                    "--",
                    d / "in.json",
                    d / "out.json",
                    r,
                ],
                d / "blender.log",
            )
            t["decode"] = a
            t["encode"] = run([adapter, "encode", src, candidate, d / "out.json"], d / "encode.log")
    baseline = read(src.parent / "compare/result.json")["rows"]
    prior = baseline[f"sdk-{pct}" if method == "sdk" else f"{method}-{pct}-requested"]
    assert digest(candidate) == prior["sha"]
    g = geometry(src, candidate)
    visual = run(
        [
            sys.executable,
            ROOT / "tools/visual_qa.py",
            "--blender",
            BLENDER,
            "--source",
            src,
            "--candidate",
            candidate,
            "--out",
            d / "visual",
            "--size",
            256,
        ],
        d / "visual.log",
    )
    v = next(iter(read(d / "visual/visual_report.json")["comparisons"].values()))
    passed = not g["violations"] and v["passed_sampled_views"]
    assert passed == prior["pass_common"]
    save(
        d / "result.json",
        dict(
            sha=digest(candidate),
            common_gate=passed,
            generator=t,
            visual_process=visual,
            visual_views=len(v["views"]),
        ),
    )


if __name__ == "__main__":
    repeat(sys.argv[1], sys.argv[2], int(sys.argv[3]))
