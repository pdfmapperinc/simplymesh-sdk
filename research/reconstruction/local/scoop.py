"""Limit Scoop to three pre-ranked regions after the independent synthetic run."""
from collections import Counter
from pathlib import Path
import sys
import subprocess
import time

from experiment import (digest, inspect_candidate, inventory, native, new_candidate, parser,
                        read_json, save, small)


def main(args):
    work=args.work
    dest=work/"scoop";dest.mkdir(parents=True,exist_ok=True)
    ref=args.ref;src=ref/"source_repaired.glb";original=ref/"source_original.glb"
    protection=read_json(ref/"protection.json");confidence=read_json(args.confidence)
    started=time.monotonic()
    raw,regions=inventory(src,args,protection,confidence)
    inventory_seconds=time.monotonic()-started
    # Rank solely on source evidence, before opening any candidate geometry.
    ranking=sorted(regions,key=lambda r:(len(r["reasons"]),len(r["faces"]),-len(r["targets"]),r["id"]))
    selected=ranking[:3]
    summary=dict(sha=digest(src),original_sha=digest(original),input_scan=small(raw["metrics"]),
                 bins={},region_count=len(regions),eligible=sum(not r["reasons"] for r in regions),
                 reasons=dict(Counter(reason for r in regions for reason in r["reasons"])),
                 selected=[r["id"] for r in selected],inventory_seconds=inventory_seconds,tests=[])
    for lo,hi in [(1,8),(9,32),(33,80),(81,256),(257,10**9)]:
        summary["bins"][f"{lo}-{hi}"]=sum(lo<=len(r["faces"])<=hi for r in regions)
    save(dest/"inventory.json",regions);save(dest/"preselection.json",summary)
    for r in selected:
        result=dict(region=r["id"],region_faces=len(r["faces"]),target_pairs=len(r["targets"]),
                    reasons=r["reasons"],accepted=False,generated=False)
        if not r["reasons"]:
            folder=dest/r["id"];start=time.monotonic()
            new_candidate(src,folder,r,args.probe)
            result["generation_seconds"]=time.monotonic()-start;result["generated"]=True
            result["audit"]=inspect_candidate(src,folder,r,raw["pairs"],args,original,ref/"mapping.json")
            candidate=folder/"candidate.glb"
            q=native(args.cli,"quality",src,candidate)
            result["geometry"]=q
            subprocess.run([sys.executable,"tools/visual_qa.py","--blender",args.blender,
                            "--source",original,"--reference",src,"--candidate",candidate,
                            "--out",folder/"visual"],check=True,timeout=600)
            visual=read_json(folder/"visual/visual_report.json")["comparisons"]["candidate-0-candidate"]
            result["visual"]=visual
            result["reasons"]=(result["audit"]["violations"]+
                q["primitives"][0]["quality"]["violations"]+
                ([] if q["same_pivots"] else ["pivot"])+
                ([] if visual["passed_sampled_views"] else ["cycles"]))
            result["accepted"]=not result["reasons"]
            result["candidate_sha"]=digest(candidate)
            result["bytes"]=candidate.stat().st_size
        summary["tests"].append(result)
    assert digest(src)==summary["sha"] and digest(original)==summary["original_sha"]
    save(dest/"result.json",summary)


if __name__=="__main__":
    p=parser()
    p.add_argument("--ref",type=Path,default=Path("out/v6/release/staged"))
    p.add_argument("--confidence",type=Path,default=Path("progress/v7/reports/scoop-confidence.json"))
    p.add_argument("--blender",type=Path,default=Path("/Applications/Blender.app/Contents/MacOS/Blender"))
    main(p.parse_args())
