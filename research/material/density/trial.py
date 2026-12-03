"""Run a single bounded density experiment in a fresh directory; stage is never publication."""

import argparse, os, re, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from oracle import save, read, digest


def cast(source, target, folder, n, layout, padding=3, pack_padding=3, strategy="new"):
    folder.mkdir(parents=True)
    native = Path(os.environ.get("ASSETOPT_MATERIAL", "out/v14/build/material"))
    plan = dict(
        source_sha=digest(source),
        target_sha=digest(target),
        strategy=strategy,
        project=source != target,
        density_study=True,
        size=n,
        layout_size=layout,
        padding_radius=padding,
        pack_padding=pack_padding,
        diagnostic_export=True,
        cancel_file=str(folder / "cancel"),
    )
    save(folder / "plan.json", plan)
    start = time.monotonic()
    timer = ["/usr/bin/time", "-l"] if sys.platform == "darwin" else []
    p = subprocess.run(
        [*timer, native, "cast", source, target, folder / "plan.json", folder / "stage"],
        capture_output=True,
        text=True,
        timeout=75,
    )
    (folder / "native.log").write_text(p.stderr)
    match = re.search(r"(\d+)\s+maximum resident set size", p.stderr)
    status = dict(
        code=p.returncode, wall_s=time.monotonic() - start, native_peak_bytes=int(match[1]) if match else None
    )
    save(folder / "run.json", status)
    if p.returncode not in (0, 4):
        raise RuntimeError(p.stderr[:400])
    result = read(folder / "stage/cast.json")
    assert result["accepted_mapping"] == (p.returncode == 0)
    assert [digest(source), digest(target)] == [plan["source_sha"], plan["target_sha"]]
    print(folder.name, p.returncode, result["primitives"][0]["states"], status, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for k in ("source", "target", "folder"):
        p.add_argument(k, type=Path)
    for k in ("size", "layout", "radius", "pack"):
        p.add_argument(k, type=int)
    p.add_argument("--strategy", choices=["new", "lattice"], default="new")
    a = p.parse_args()
    cast(a.source, a.target, a.folder, a.size, a.layout, a.radius, a.pack, a.strategy)
