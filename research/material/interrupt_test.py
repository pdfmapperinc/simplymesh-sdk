"""Interrupt a real WebP cast after index construction and reject out-of-budget plans."""

from pathlib import Path
import subprocess
import sys
import time
from oracle import digest, save
from study import NATIVE


def test(work):
    d = work / "interrupt"
    d.mkdir()
    source = work / "regress/webp/webp.glb"
    target = work / "regress/webp/result/LOD0.glb"
    plan = dict(
        source_sha=digest(source),
        target_sha=digest(target),
        strategy="new",
        project=True,
        size=128,
        cancel_file=str(d / "cancel"),
    )
    q = d / "plan.json"
    save(q, plan)
    with subprocess.Popen(
        [NATIVE, "cast", source, target, q, d / "stage"], stderr=subprocess.PIPE, text=True
    ) as proc:
        deadline = time.monotonic() + 10
        while not (d / "stage/keys.json").exists():
            if proc.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("no running index checkpoint")
            time.sleep(0.0005)
        (d / "cancel").touch()
        _, error = proc.communicate(timeout=10)
        assert proc.returncode == 2 and "cancelled" in error
    assert not (d / "stage/candidate.glb").exists() and not (d / "stage/cast.json").exists()
    plan.pop("cancel_file")
    plan["size"] = 4096
    save(q, plan)
    r = subprocess.run(
        [NATIVE, "cast", source, target, q, d / "oversize"], capture_output=True, text=True, timeout=5
    )
    assert r.returncode == 2 and "atlas_limit" in r.stderr and not (d / "oversize/candidate.glb").exists()
    assert digest(source) == plan["source_sha"] and digest(target) == plan["target_sha"]
    print(
        "Active cast interrupted after keys.json appeared. 4096 atlas rejected before allocation. Source and target hashes preserved."
    )


if __name__ == "__main__":
    test(Path(sys.argv[1]))
