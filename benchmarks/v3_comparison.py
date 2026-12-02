"""Matched requested and achieved LOD0 budgets on the identical, repaired GLB."""
import argparse
import json
from pathlib import Path

from compare import decimate, run_json


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cli",required=True,type=Path)
    p.add_argument("--blender",required=True,type=Path)
    p.add_argument("--package",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    args = p.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    package = args.package.resolve()
    report = json.loads((package/"report.json").read_text(encoding="utf-8"))
    source = package/"source_repaired.glb"
    count = report["repair"]["metrics"]["triangles"]
    options = {"requested":report["lod_candidates"][0]["target_triangles"],
               "achieved":report["accepted_lods"][0]["triangles"]}
    rows = {}
    for label,target in options.items():
        glb,timing,wall = decimate(args.blender.resolve(),out,source,target/count,label)
        quality = run_json([args.cli.resolve(),"quality",source,glb])
        rows[label] = {"target":target,"quality":quality,"timing":timing,"wall_ms":wall,"bytes":glb.stat().st_size}
        rows[label]["analysis"] = run_json([args.cli.resolve(),"inspect",glb])["analysis"]
    (out/"matched.json").write_text(json.dumps(rows,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
