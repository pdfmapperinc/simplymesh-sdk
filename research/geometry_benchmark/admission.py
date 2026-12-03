"""Re-evaluate Scoop's existing reconstruction admission, without proposing a new surface."""

import sys
from collections import Counter
from common import BASE, ROOT, read, save, digest

sys.path.insert(0, str(ROOT / "research/reconstruction/volume"))
from volume_field import admissions
from run import analyze
from mesh_io import read as position_only

if __name__ == "__main__":
    package = BASE / "ai/Scoop/independent"
    src = package / "source_repaired.glb"
    assert digest(src) == read(ROOT / "progress/v8/benchmarks/scoop.json")["sha"]
    surf, raw, rows = analyze(
        src, read(package / "protection.json"), read(ROOT / "progress/v7/reports/scoop-confidence.json")
    )
    decisions = admissions(surf, rows)
    result = {
        "reference": digest(src),
        "regions": len(rows),
        "admitted": sum(not r["reasons"] for r in decisions),
        "reasons": dict(Counter(reason for r in decisions for reason in r["reasons"])),
        "blender": {},
    }
    for label in "BCD":
        path = BASE / "repair/Scoop" / (label + ".glb")
        try:
            position_only(path)
        except ValueError as e:
            result["blender"][label] = dict(sha=digest(path), reason=str(e), tested_region_count=None)
        else:
            raise RuntimeError(
                "Newly supported post-Blender layout requires separate face-indexed confidence evidence."
            )
    save(BASE / "reconstruction-admission.json", result)
