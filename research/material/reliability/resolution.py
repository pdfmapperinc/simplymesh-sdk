"""Matched WebP geometry, correspondence and resolution experiments."""

from pathlib import Path
import sys
from ab import save
from study import one


def run(work):
    src = work / "regress/webp/webp.glb"
    job = work / "regress/webp/result"
    target = job / "LOD0.glb"
    root = work / "variants"
    root.mkdir()
    cases = [
        ("exact_reuse", target, target, "reuse", 128),
        ("exact_new", target, target, "new", 128),
        ("projected64", src, target, "new", 64),
        ("projected128", src, target, "new", 128),
        ("projected256", src, target, "new", 256),
    ]
    summaries = {}

    def measure(name, a, b, layout, size):
        r = one(a, b, root / name, layout, size, a != b, job if a != b else None)
        s = r["material"]["primitives"][0]
        summaries[name] = dict(
            max=s["surface_rgb"]["max"],
            p95=s["surface_rgb"]["p95"],
            p99=s["surface_rgb"]["p99"],
            published=r["published"],
            cycles_max=max(
                v["masked_rgb_mae_linear"] or 0
                for c in r["cycles"]["original_vs_atlas"].values()
                for v in c["views"]
            ),
            violations=r["violations"],
            sha=r["cast"]["candidate_sha"],
        )
        print(name, summaries[name], flush=True)

    for case in cases:
        measure(*case)
    if (
        summaries["projected256"]["max"] > 0.08
        and summaries["projected256"]["max"] < summaries["projected128"]["max"]
        and summaries["projected256"]["cycles_max"] < 0.04
    ):
        measure("projected512", src, target, "new", 512)
    save(root / "summary.json", summaries)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
