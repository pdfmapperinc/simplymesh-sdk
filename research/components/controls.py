"""Fresh negative controls for specular admission, weld and original identity."""

import json
import os
from pathlib import Path
import subprocess
import sys
import numpy as np
from run import ROOT, save, digest

sys.path.insert(0, str(ROOT / "research/geometry_benchmark"))
from common import BLENDER, LAB
from repair_jobs import negative

sys.path.insert(0, str(ROOT / "tests"))
from fixture import decode_glb, encode_glb


def run(dest, binary, src):
    dest.mkdir(parents=True, exist_ok=False)
    spec = {}
    for name, extension in (
        ("texture", {"specularTexture": {"index": 0}}),
        ("range", {"specularFactor": 2}),
        ("color", {"specularColorFactor": [1, 0, 0]}),
        ("undeclared", {"specularFactor": 0}),
    ):
        d, b = decode_glb(src)
        d["materials"][0]["extensions"]["KHR_materials_specular"] = extension
        if name == "undeclared":
            d["extensionsUsed"].remove("KHR_materials_specular")
        path = dest / (name + ".glb")
        path.write_bytes(encode_glb(d, b))
        h = digest(path)
        r = subprocess.run([binary, "inspect", path], capture_output=True, timeout=90)
        assert (
            r.returncode == 4 and "specular" in r.stderr.decode() and h == digest(path)
        )
        spec[name] = r.stderr.decode().strip()
    save(dest / "specular.json", spec)
    prior = json.loads((ROOT / "progress/v16/reports/regressions.json").read_text())[
        "weld"
    ]
    weld = {}
    for kind in ("gap", "layers"):
        folder = dest / kind
        folder.mkdir()
        src = folder / "input.glb"
        negative(src, kind)
        h = digest(src)
        with (folder / "blender.log").open("w") as stream:
            subprocess.run(
                [
                    BLENDER,
                    "-b",
                    "--factory-startup",
                    "--python-exit-code",
                    "1",
                    "--python",
                    LAB / "blender_repair.py",
                    "--",
                    src.resolve(),
                    folder.resolve(),
                ],
                stdout=stream,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=100,
            )
        assert digest(src) == h
        weld[kind] = {}
        for tag in "BCD":
            data = np.load(folder / (tag + "-0.npz"))
            weld[kind][tag] = dict(
                vertices=len(data["local"]),
                triangles=data["triangles"].tolist(),
                materials=data["material"].tolist(),
            )
        assert weld[kind] == prior[kind]
    save(dest / "weld.json", weld)


if __name__ == "__main__":
    run(*(Path(p) for p in sys.argv[1:]))
