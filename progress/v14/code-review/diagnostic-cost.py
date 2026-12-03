"""Measure hypothetical E cleanup on vetoed diagnostic GLBs in a new private working directory."""

from pathlib import Path
import sys
import time
import numpy as np
from analyze import effective
from oracle import Raw, read, save, digest
from reliability.cleanup import compact, cost, validator
from real.assessment import reviewed_render, PROBES
from check import metrics
from study import CLI, geometry


def measure(original, lod, work, dest):
    dest.mkdir()
    rows = {}
    model = Raw(lod)
    faces = len(model.primitive(0, 0)[0])
    ids = np.repeat(np.arange(faces), 7)
    w = np.tile(PROBES, (faces, 1))
    ref = model.color(0, 0, ids, w)
    for n in (512, 1024, 2048):
        start = time.monotonic()
        trial = work / f"E-{n}-512-3"
        stage = trial / "stage"
        native = read(stage / "cast.json")
        assert not native["accepted_mapping"]
        parent = stage / "diagnostic-only.glb"
        folder = dest / str(n)
        folder.mkdir()
        f = folder / "diagnostic-clean-only.glb"
        compact(parent, f)
        a, b = Raw(parent), Raw(f)
        assert a.image(effective(a)[2])[1] == b.image(effective(b)[2])[1]
        rgba = b.color(0, 0, ids, w)
        assert np.array_equal(rgba, a.color(0, 0, ids, w))
        err = metrics(abs(ref[:, :3] - rgba[:, :3]))
        assert err["max"] > 0.08
        geom = geometry([CLI, "quality", lod, f])
        scan = geometry([CLI, "intersections", lod, f])["candidate"]
        vis = reviewed_render(original, f, folder / "render")
        rows[str(n)] = dict(
            parent=digest(parent),
            cost=cost(f),
            rgb=err,
            geometry=geom,
            scan={k: scan[k] for k in ("status", "new_forbidden", "new_uncertain")},
            visual=vis,
            validator=validator(f),
            removed_images=cost(parent)["inactive_image_bytes"],
            elapsed_s=time.monotonic() - start,
            identical_active_bytes=True,
            published=False,
        )
    save(dest / "results.json", rows)


if __name__ == "__main__":
    measure(*map(Path, sys.argv[1:]))
