"""Compare fresh SDK results and read-only owner inputs to the sealed v7 digests."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from asset_corpus import historical



def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(work):
    expected=json.loads(Path("progress/v7/reports/regression-sha.json").read_text())
    paths={
        "scoop":historical("Scoop"),
        "fish":historical("fish"),
        "webp":work/"regress/webp/webp.glb",
        "shell":Path("out/v6/release/shell.glb"),"extension":Path("out/dist/assetopt-0.6.0-macos_arm64.zip")}
    jobs={}
    for key,counts in [("independent",[23454]),("staged",[23454,20754]),("webp/result",[2560])]:
        job=work/"regress"/key
        r=json.loads((job/"report.json").read_text())
        lods=r["accepted_lods"]
        assert [lod["triangles"] for lod in lods]==counts
        for lod in lods:
            paths[key+"/"+lod["file"]]=job/lod["file"]
            assert not lod["fallback"] and lod["verification"]=="sampled_visual"
            assert sha(job/lod["file"])==lod["sha256"]
        jobs[key]={k:r[k] for k in ("accepted_lods","performance","resource_accounting","status")}
        jobs[key]["quality"]=[{k:l[k] for k in ("lod","target_triangles","target_met","decoded_quality") if k in l}
                              for l in r["lod_candidates"]]
    hashes={k:sha(p) for k,p in paths.items()}
    assert hashes==expected
    return dict(sha256=hashes,expected_source="sealed v7 regression-sha",jobs=jobs)


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("work",type=Path);p.add_argument("out",type=Path)
    args=p.parse_args()
    args.out.write_text(json.dumps(verify(args.work),indent=2)+"\n")
    print("Scoop, Fish, shell, WebP, Extension, independent/staged LODs: SHA-256 and acceptance matched.")
