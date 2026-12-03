"""Serial v17 study. Fresh output only; owner data are pinned to the v16 content identities."""

import json
from pathlib import Path
import sys
import subprocess
from run import ROOT, admitted, digest, save, views

sys.path.insert(0, str(ROOT / "tools"))
from asset_corpus import MODELS
from fixtures17 import generate

DEV = ("closed", "open", "gap", "cargo", "buterfly")
HOLDOUT = (
    "touch",
    "cross",
    "damaged",
    "materials",
    "wall",
    "probe",
    "pet_bed",
    "mauser",
)
EXTRA = ("normalframe", "affineframe")
PRO = ("cargo", "buterfly", "pet_bed", "mauser", "metla")


def select(folder, src, rows):
    choices = []
    for mode, r in rows.items():
        primary = [v for v in r.get("selection", []) if not v["holdout"]]
        if primary and admitted(primary):
            choices.append(
                (
                    r["after"]["file"],
                    r["triangles"],
                    max(
                        v["masked_rgb_mae_linear"]
                        for v in primary
                        if v["iou"] is not None
                    ),
                    mode,
                )
            )
    order = [r[-1] for r in sorted(choices)]
    result = dict(order=order, selected=None, final=[])
    save(folder / "order.json", result)
    tested = set()
    for mode in order:
        row = rows[mode]
        path = folder / mode / "candidate.glb"
        if row["candidate_sha"] in tested:
            continue
        tested.add(row["candidate_sha"])
        if digest(path) != row["candidate_sha"] or digest(src) != row["source_sha"]:
            raise ValueError("final input mismatch")
        all_views, timing = views(src, path, folder / ("review-" + mode))
        hold = [v for v in all_views if v["holdout"]]
        success = (
            len(hold) == 2 and admitted(hold) and digest(path) == row["candidate_sha"]
        )
        result["final"].append(
            dict(
                mode=mode,
                sha=row["candidate_sha"],
                holdout=hold,
                passed=success,
                seconds=timing,
            )
        )
        if success:
            result["selected"] = mode
            break
    save(folder / "decision.json", result)


def run(work, binary, sphere):
    work.mkdir(parents=True, exist_ok=False)
    generate(work / "fixtures", sphere)
    ids = json.loads((ROOT / "progress/v16/reports/source-identities.json").read_text())
    expected = {
        Path(r["path"]).stem: r["after"] for r in ids if r["path"].startswith("Models/")
    }
    for name in (*DEV, *HOLDOUT, *EXTRA, "metla"):
        src = (MODELS if name in PRO else work / "fixtures") / (name + ".glb")
        if name in PRO and digest(src) != expected[name]:
            raise ValueError("INPUT_CHANGED " + name)
        folder = work / name
        folder.mkdir()
        modes = ("bounded",) if name == "metla" else ("endpoint", "mixed")
        if name == "buterfly":
            modes += ("passthrough",)
        rows = {}
        for mode in modes:
            subprocess.run(
                [
                    sys.executable,
                    ROOT / "research/material/density/measure.py",
                    folder / (mode + "-rss.json"),
                    sys.executable,
                    Path(__file__).with_name("run.py"),
                    binary,
                    mode,
                    src,
                    folder / mode,
                ],
                check=True,
                timeout=700,
            )
            if mode in ("endpoint", "mixed"):
                rows[mode] = json.loads((folder / mode / "result.json").read_text())
        if rows:
            select(folder, src, rows)
    raw = subprocess.run(
        [
            binary,
            "verify",
            work / "fixtures/probe.glb",
            work / "fixtures/unsafe-probe.glb",
        ],
        capture_output=True,
        check=True,
    )
    bad = json.loads(raw.stdout)
    assert not bad["passed"] and (
        bad["intersection"]["new_uncertain"] or bad["intersection"]["new_forbidden"]
    )
    save(work / "probe-negative.json", bad)


if __name__ == "__main__":
    run(*(Path(p).resolve() for p in sys.argv[1:]))
