"""Check a real rendered staged package, including negative lineage checks on a private copy."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def verify(cli, directory):
    def validate(path, expected):
        proc = subprocess.run([cli, "validate", path / "manifest.json"], capture_output=True)
        assert proc.returncode == expected, (proc.returncode, proc.stderr)

    validate(directory, 0)
    report = json.loads((directory / "report.json").read_text())
    lod0, lod1 = report["accepted_lods"][:2]
    assert report["lod_strategy"] == "staged"
    assert not (lod0["fallback"] or lod1["fallback"])
    assert 100 * lod1["triangles"] <= 95 * lod0["triangles"]
    record = report["lod_candidates"][1]
    assert record["working_surface"] == "verified_LOD0"
    assert record["working_seed_sha256"] == lod0["sha256"]
    for lod in [lod0, lod1]:
        r = report["lod_candidates"][lod["lod"]]
        lineage = r["decoded_face_lineage"]
        assert lineage["sha256"] == lod["sha256"] and len(lineage["faces"]) == lod["triangles"]
        stable = [tuple(pair) for pair in lineage["faces"] if pair is not None]
        assert len(set(stable)) == len(stable) and 0 < len(stable) < lod["triangles"]
        if lod["lod"] == 0:
            parent = set(stable)
        else:
            assert set(stable) <= parent
        checks = r["intersections"][lod["candidate_id"]]
        for phase in ["native", "decoded", "decoded_original"]:
            scan = checks[phase]
            assert scan["complete"] and scan["status"] == "passed"
            assert not any(scan[k] for k in ["new_forbidden", "unmatched_forbidden", "new_uncertain"])
        digest = hashlib.sha256((directory / lod["file"]).read_bytes()).hexdigest()
        assert digest == checks["sha256"] == lod["sha256"]
        for attempt, phase in zip(r["visual_attempts"][-2:], ["selection", "final"]):
            assert attempt["check"]["status"] == "passed" and attempt["check"]["phase"] == phase
            assert attempt["check"]["sha256"] == digest

    with tempfile.TemporaryDirectory() as scratch:
        p = Path(scratch)
        for name in ["manifest.json", lod0["file"], lod1["file"]]:
            shutil.copyfile(directory / name, p / name)
        for obj, key, value in [
            (record, "working_seed_sha256", "0" * 64),
            (record["intersections"][lod1["candidate_id"]]["decoded_original"], "complete", False),
        ]:
            old = obj[key]
            obj[key] = value
            (p / "report.json").write_text(json.dumps(report))
            validate(p, 3)
            obj[key] = old
        (p / "report.json").write_text(json.dumps(report))
        validate(p, 0)
    print("Published digests, two visual phases, cumulative gates, distinct cost, negative seed/original checks passed")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
