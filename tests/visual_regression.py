"""Real Cycles CPU negative-selection regression, run explicitly on a Blender host."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from fixture import add_webp_transform, grid


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blender",type=Path,required=True)
    parser.add_argument("--worker",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    plain,source = args.out/"checker.glb",args.out/"webp.glb"
    grid(plain,size=40,curvature=.025)
    add_webp_transform(plain,source)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    assert digest=="ee7b933adb31fd61a688c6604db0c31519e67856085a62fe61d6cf98dd3d5990"
    package = args.out/"result"
    tool = Path(__file__).resolve().parents[1]/"tools"/"run_visual_job.py"
    cp = subprocess.run([sys.executable,tool,"--blender",args.blender,"--worker",args.worker,
                         source,"--out",package,"--levels","1"],timeout=240)
    assert cp.returncode==2
    report = json.loads((package/"report.json").read_text(encoding="utf-8"))
    attempts = report["lod_candidates"][0]["visual_attempts"]
    assert [(v["triangles"],v["check"]["phase"],v["check"]["status"]) for v in attempts]==[
        (1280,"selection","rejected"),(2560,"selection","passed"),(2560,"final","passed")]
    assert len(report["accepted_lods"])==1 and report["accepted_lods"][0]["triangles"]==2560
    assert report["accepted_lods"][0]["verification"]=="sampled_visual"
    assert hashlib.sha256(source.read_bytes()).hexdigest()==digest
    print("WebP 1280 rejected; 2560 passed selection and final validation, source SHA-256 matched")


if __name__=="__main__":
    main()
