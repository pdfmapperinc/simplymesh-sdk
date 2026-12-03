"""Collect compact masks and renderer framebuffer counterexamples from an already executed v13 run."""

from pathlib import Path
import shutil
import sys
import numpy as np
from PIL import Image


def export(work, archive):
    out = archive / "comparisons"
    for name, case in [
        ("stump", "new512"),
        ("rock-3", "new512"),
        ("rock-3", "optimized512"),
        ("bottle-3", "new512"),
        ("carpet-1", "new512"),
    ]:
        # Pixel struct is 56 bytes, state is int32 at byte offset 12, little endian.
        datatype = np.dtype({"names": ["state"], "formats": ["<i4"], "offsets": [12], "itemsize": 56})
        state = np.fromfile(work / "cast" / name / case / "stage/p0.map", dtype=datatype)["state"].reshape(
            512, 512
        )
        if state.min() < 0 or state.max() > 6:
            raise ValueError("unknown state")
        Image.fromarray(state.astype("uint8")).save(out / f"states-{name}-{case}.png", optimize=True)
    for name in ("TextureTransformTest.gltf", "signed.glb"):
        for i in (0, 1, 2, 3):
            shutil.copyfile(
                work / "renderer-final" / f"{name}-{i}.png", out / f"webgl-{name.split('.')[0]}-{i}.png"
            )


if __name__ == "__main__":
    export(*map(Path, sys.argv[1:]))
