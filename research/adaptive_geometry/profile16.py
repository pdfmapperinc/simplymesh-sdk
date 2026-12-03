"""Fresh-process timed repeats using the existing sampled process-tree RSS meter."""

from pathlib import Path
import os
import subprocess
import sys
from bench import ROOT, WORK, read, save


def main():
    env = {
        **os.environ,
        "V16_BASELINES": str(WORK / "build/baseline_study/baselines"),
        "V16_PLACEMENT": str(WORK / "build/placement"),
    }
    meter = ROOT / "research/material/density/measure.py"
    rows = []
    for name, methods in (
        ("sphere", ("sdk", "raw", "attr", "endpoints", "update", "decimate")),
        ("cargo", ("sdk", "raw", "decimate")),
        ("pet_bed", ("sdk", "raw", "decimate")),
        ("metla", ("sdk", "raw", "decimate")),
    ):
        for method in methods:
            d = WORK / "profile" / name / method
            d.mkdir(parents=True)
            env["V16_WORK"] = str(d)
            with (d / "run.log").open("w") as f:
                subprocess.run(
                    [
                        sys.executable,
                        meter,
                        d / "tree.json",
                        sys.executable,
                        Path(__file__).with_name("bench.py"),
                        name,
                        method,
                        "50",
                    ],
                    env=env,
                    stdout=f,
                    stderr=subprocess.STDOUT,
                    check=True,
                    timeout=420,
                )
            row = read(d / "cases" / name / (method + "-50") / "result.json")
            old = read(WORK / "cases" / name / (method + "-50") / "result.json")
            assert row["status"] == old["status"] and row.get("sha") == old.get("sha")
            rows.append(
                dict(
                    name=name,
                    method=method,
                    status=row["status"],
                    sha=row.get("sha"),
                    **read(d / "tree.json"),
                )
            )
            save(WORK / "resources.json", rows)


if __name__ == "__main__":
    main()
