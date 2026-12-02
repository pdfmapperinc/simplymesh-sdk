"""Freeze blind proposals before evaluating against oracle data or Cycles."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
try:
    import resource
except ImportError:
    resource=None
from types import SimpleNamespace
import numpy as np

from strategy import Surface,support_evidence,candidate,read,read_json,save,digest,command
from quality import triangle_quality,clearance,crease_metrics
from experiment import inspect_candidate,new_candidate
from evaluate import evaluate,native,segment
from feature_corpus import CASES

ARGS=SimpleNamespace(scan=Path("out/v8/scan"),cli=Path("build/mac-arm64-cpu-release/assetopt"),
                     probe=Path("out/v7/reconstruction_probe"))
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"


def analyze(src,protection=None,confidence=None):
    scan=command(ARGS.scan,src)
    if not scan["metrics"]["complete"] or scan["metrics"]["numerically_ambiguous"]:
        raise ValueError("incomplete input scan")
    surf=Surface(read(src),scan["pairs"],protection,confidence)
    return surf,scan,surf.inventory()


def fresh_render(folder,name):
    out=folder/name
    n=1
    while out.exists():
        n+=1;out=folder/(name+"-"+str(n))
    return out


def qa(src,folder,row,e,raw,original,mapping,truth_path=None,labels=None,cycles=True):
    new=folder/"candidate.glb";m=read(src);after=read(new);o=read_json(folder/"origins.json")
    audit=inspect_candidate(src,folder,row,raw["pairs"],ARGS,original,mapping)
    # v8 is recorded separately and still uses its one-normal acceptance test.
    # The new strategy has a normal test for each of its two labelled patches.
    flags=[v for v in audit["violations"] if v!="normal_consistent"]
    truth=read(truth_path) if truth_path else None
    feature,violations=crease_metrics(after,o,e,truth,labels)
    flags+=violations
    h=e["edge_scale"]
    old_quality=triangle_quality(m,row["faces"],h)
    new_quality=triangle_quality(after,o["new_region_faces"],h)
    if (new_quality["degenerate"] or new_quality["near_degenerate"] or
        new_quality["min_angle"]["min"]<3 or new_quality["aspect"]["max"]>25):flags.append("triangle_shape")
    gaps=clearance(m,after,row,o,h) if not new_quality["degenerate"] else dict(passed=False)
    if not gaps["passed"]:flags.append("clearance")
    q=native(ARGS.cli,"quality",truth_path or src,new)
    flags+=q["primitives"][0]["quality"]["violations"]
    if not q["same_pivots"]:flags.append("pivot")
    report=dict(v8_audit=audit,feature=feature,clearance=gaps,source_triangle_quality=old_quality,
                patch_triangle_quality=new_quality,geometry=q,output_sha=digest(new),origins=o)
    if truth_path:
        oracle=evaluate(src,truth_path,labels,new,ARGS.cli)
        flags+=oracle["violations"];report["oracle"]=oracle
    if cycles:
        out=fresh_render(folder,"cycles")
        subprocess.run([sys.executable,"tools/visual_qa.py","--blender",BLENDER,"--source",str(truth_path or original),
                        "--reference",str(truth_path or src),"--candidate",str(new),"--out",str(out)],check=True,
                        capture_output=True,timeout=500)
        r=read_json(out/"visual_report.json")["comparisons"]["candidate-0-candidate"];report["visual"]=r;report["visual_directory"]=out.name
        if not r["passed_sampled_views"]:flags.append("cycles")
    report["violations"]=sorted(set(flags))
    report["accepted"]=not flags and cycles
    return report


def synthetic(root,split,name,cycles):
    base=root/"corpus"/split/name;src=base/"input.glb";out=root/"runs"/split/name
    out.mkdir(parents=True,exist_ok=True);sha=digest(src);start=time.monotonic()
    surf,raw,rows=analyze(src)
    mapping=out/"identity.json";save(mapping,{"primitives":[{"repaired_face_to_source_face":list(range(len(surf.m.faces)))}]})
    evid=[support_evidence(surf,row) for row in rows]
    save(out/"proposals.json",dict(sha=sha,regions=rows,evidence=evid))
    ready=[];smooth=[];construction_errors=[]
    for row,e in zip(rows,evid):
        if not e["reasons"]:
            d=out/row["id"]
            try:candidate(src,row,e,d,sha);ready.append((row,e,d))
            except ValueError as err:construction_errors.append(str(err))
        if not row["reasons"]:
            d=out/("smooth-"+row["id"]);new_candidate(src,d,row,ARGS.probe);smooth.append((row,d))
    gen=time.monotonic()-start
    oracle=base/"oracle";truth=oracle/"truth.glb";labels=read_json(oracle/"labels.json")
    attempts=[qa(src,d,r,e,raw,src,mapping,truth,labels,cycles) for r,e,d in ready]
    smooth_tests=[]
    for row,d in smooth:
        a=inspect_candidate(src,d,row,raw["pairs"],ARGS,src,mapping)
        o=evaluate(src,truth,labels,d/"candidate.glb",ARGS.cli)
        smooth_tests.append(dict(region=row["id"],audit=a["violations"],oracle=o["violations"],gained=a["effect"]["passed"]))
    chosen=next((out/r["id"]/"candidate.glb" for (r,_,_),a in zip(ready,attempts) if a["accepted"]),src)
    output=read(chosen)
    probes=[dict(label=p["name"],truth=segment(read(truth),p),output=segment(output,p)) for p in labels["segments"]]
    result=dict(case=name,split=split,input_sha=sha,output_sha=digest(chosen),confirmed=raw["metrics"]["confirmed"],
                uncertain=raw["metrics"]["semantic_unknown"],regions=len(rows),evidence=evid,
                construction_errors=construction_errors,attempts=attempts,smooth=smooth_tests,
                probes=probes,generation_seconds=gen,total_seconds=time.monotonic()-start,
                parent_peak_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if resource else None)
    assert digest(src)==sha
    save(out/"result.json",result)
    print(name,len(rows),[e["reasons"] for e in evid],[(a["accepted"],a["violations"]) for a in attempts],construction_errors,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("split",choices=["development","validation"])
    p.add_argument("--case",choices=CASES);p.add_argument("--geometry-only",action="store_true")
    a=p.parse_args()
    if a.case:synthetic(a.root,a.split,a.case,not a.geometry_only)
    else:
        for name in CASES:subprocess.run([sys.executable,__file__,*sys.argv[1:],"--case",name],check=True)
