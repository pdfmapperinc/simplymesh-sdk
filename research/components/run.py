"""Run one bounded offline component trial. The wrapper can meter the whole process tree."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research/adaptive_geometry"))
from evidence16 import layout
from bench import digest
from select16 import allowed
from corners import witness


def save(path, data):
    path.write_text(json.dumps(data, indent=1, allow_nan=False) + "\n")


def execute(cmd, log):
    start = time.monotonic()
    with log.open("w") as err:
        proc = subprocess.run(
            list(map(str, cmd)),
            capture_output=False,
            stdout=subprocess.PIPE,
            stderr=err,
            timeout=600,
        )
    if proc.returncode:
        raise RuntimeError(f"{cmd[0]} exit {proc.returncode}: {log.read_text()[-350:]}")
    return proc.stdout, time.monotonic() - start


def views(source, candidate, dest):
    cmd = [
        sys.executable,
        ROOT / "tools/visual_qa.py",
        "--blender",
        os.environ.get(
            "ASSETOPT_BLENDER", "/Applications/Blender.app/Contents/MacOS/Blender"
        ),
        "--source",
        source,
        "--candidate",
        candidate,
        "--out",
        dest,
        "--size",
        256,
    ]
    _, secs = execute(cmd, dest.with_suffix(".log"))
    report = json.loads((dest / "visual_report.json").read_text())
    (row,) = report["comparisons"].values()
    return row["views"], secs


def admitted(rows):
    return any(v["iou"] is not None for v in rows) and all(allowed(v) for v in rows)


def cost(path):
    info = layout(path)
    return {
        k: info[k]
        for k in (
            "file",
            "geometry_view_bytes",
            "active_image_bytes",
            "active_image_sha",
            "materials",
            "textures",
            "samplers",
        )
    }


def run(binary, mode, source, dest):
    start = time.monotonic()
    dest.mkdir(parents=True, exist_ok=False)
    source = source.resolve()
    original = digest(source)
    path = dest / "candidate.glb"
    cmd = [binary, mode, source]
    if mode not in ("inspect", "bounded"):
        cmd.append(path)
    raw, secs = execute(cmd, dest / "native.log")
    data = json.loads(raw)
    save(dest / "native.json", data)
    row = dict(
        mode=mode,
        source_sha=original,
        native_s=secs,
        status=data["status"],
        before=cost(source),
        input_triangles=sum(p["triangles"] for p in data["parts"]),
        changed=data["changed_count"],
        admitted_endpoint=sum(p["strategies"]["endpoint"] for p in data["parts"]),
        admitted_update=sum(p["strategies"]["update"] for p in data["parts"]),
        parts=len(data["parts"]),
    )
    if path.exists():
        sha = digest(path)
        row.update(
            candidate_sha=sha,
            after=cost(path),
            triangles=sum(p["after_triangles"] for p in data["parts"]),
        )
        row["binding_identity"] = all(
            row["before"][k] == row["after"][k]
            for k in ("active_image_sha", "materials", "textures", "samplers")
        )
        if data["status"] == "needs_visual" and row["binding_identity"]:
            row["corner_witness"] = witness(source, path, data)
            primary, secs = views(source, path, dest / "selection")
            row.update(selection=primary, selection_s=secs)
            first = [v for v in primary if not v["holdout"]]
            if len(first) == 6 and admitted(first):
                if digest(source) != original or digest(path) != sha:
                    raise ValueError("file changed before final")
                final, secs = views(source, path, dest / "final")
                hold = [v for v in final if v["holdout"]]
                row.update(final=hold, final_s=secs)
                ok = len(hold) == 2 and admitted(hold) and digest(path) == sha
                row["status"] = (
                    (
                        "verified_identity"
                        if mode == "passthrough"
                        else "verified_reduction"
                    )
                    if ok
                    else "final_veto"
                )
            else:
                row["status"] = "selection_veto"
        elif not row["binding_identity"]:
            row["status"] = "material_veto"
        else:
            row["status"] = "global_veto"
    if digest(source) != original:
        raise ValueError("source changed")
    row["elapsed_s"] = time.monotonic() - start
    save(dest / "result.json", row)
    print(
        dest.name,
        mode,
        row["status"],
        row["input_triangles"],
        row.get("triangles"),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument(
        "mode", choices=["inspect", "bounded", "endpoint", "mixed", "passthrough"]
    )
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    options = parser.parse_args()
    run(options.binary, options.mode, options.source, options.dest)
