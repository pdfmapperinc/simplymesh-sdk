"""Reopen exported LODs and scan every repair variant against its original."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys


def main(cli, work, output):
    def native(*args):
        run = subprocess.run([cli, *args], capture_output=True, text=True, timeout=120)
        if run.returncode not in (0, 4):
            raise RuntimeError(run.stderr)
        return json.loads(run.stdout)

    def scan(a, b):
        raw = native("intersections", a, b)["candidate"]
        return {
            k: raw[k]
            for k in (
                "status",
                "complete",
                "confirmed",
                "semantic_unknown",
                "new_forbidden",
                "new_uncertain",
                "remaining_source_forbidden",
                "inherited_findings",
                "numerically_ambiguous",
            )
        }

    lods = {}
    for name in ("plane", "relief", "sphere"):
        source = work / "clean" / name / "original.glb"
        lods[name] = {}
        for strategy in ("independent", "staged"):
            job = source.parent / ("sdk-" + strategy)
            lods[name][strategy] = []
            for lod in json.loads((job / "manifest.json").read_text())["lods"]:
                dest = job / lod["file"]
                assert hashlib.sha256(dest.read_bytes()).hexdigest() == lod["sha256"]
                q = native("quality", source, dest)
                # CLI applies LOD0 thresholds; production applies each level's thresholds.
                lods[name][strategy].append(
                    dict(
                        lod=lod["lod"],
                        sha=lod["sha256"],
                        metrics=q["output"],
                        payload=q["same_payload"],
                        pivots=q["same_pivots"],
                        bounds=q["world_bounds_delta_over_diagonal"],
                        quality_against_original_strict_lod0=q["primitives"],
                        scan=scan(source, dest),
                    )
                )
    stages = {}
    for name in ("rock-3", "bottle-3", "Scoop", "gap", "layers"):
        research = work / "repair" / name
        if name in ("gap", "layers"):
            a = work / "negative" / (name + ".glb")
            e = research / "negative-sdk/source_repaired.glb"
        else:
            a = work / "ai" / name / "independent/source_original.glb"
            e = a.with_name("source_repaired.glb")
        stages[name] = {
            k: scan(a, v)
            for k, v in dict(
                A=a, B=research / "B.glb", C=research / "C.glb", D=research / "D.glb", E=e
            ).items()
        }
    output.write_text(json.dumps(dict(lods=lods, repair_against_original=stages), indent=1) + "\n")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
