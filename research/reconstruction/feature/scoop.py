"""One candidate at most, selected on source-side evidence before reconstruction."""
from collections import Counter
from pathlib import Path
import time
import numpy as np
from run import ARGS,qa,analyze
from strategy import candidate,support_evidence,read_json,read,save,digest
from controller import conflicts

def rank(row,e):
    count=len(set(e.get("sharp_segmentation",[])))
    return (bool(e["reasons"]),e["line"] is None,abs(count-2),len(set(e["reasons"])),
            max((p["normal_max_deg"] for p in e["planes"]),default=180.),len(row["faces"]),row["id"])


def main(root,ref):
    out=root/"scoop";out.mkdir(parents=True,exist_ok=True)
    src=ref/"source_repaired.glb";original=ref/"source_original.glb";sha=digest(src)
    start=time.monotonic()
    s,raw,rows=analyze(src,read_json(ref/"protection.json"),read_json(Path("progress/v7/reports/scoop-confidence.json")))
    graph=conflicts(rows)
    archived=read_json(Path("progress/v8/reports/scoop-regions.json"))
    assert {r["id"]:r["faces"] for r in archived}=={r["id"]:r["faces"] for r in rows}
    allowed={"protected_crease","source_feature_map","collar_normal_spread"}
    seven=[r for r in rows if set(r["reasons"])==allowed]
    assert len(graph)==54 and len(seven)==7 and sum(len(r["targets"]) for r in seven)==100
    options=[]
    for r in rows:
        if r["id"] in ("R6153","R5363","R5206"):
            e=support_evidence(s,r);options.append((r,e))
    options.sort(key=lambda pair:rank(*pair))
    choice,e=options[0]
    result=dict(source_sha=sha,original_sha=digest(original),all_regions=len(rows),conflicts=graph,
                seven={r["id"]:len(r["targets"]) for r in seven},selected=choice["id"],
                diagnostics=[dict(region=r,evidence=d,rank=rank(r,d)) for r,d in options],
                inventory={k:raw["metrics"][k] for k in ("complete","confirmed","semantic_unknown")},
                analysis_seconds=time.monotonic()-start,attempt=None)
    save(out/"decision-before-proposal.json",result)
    ids=sorted(set(choice["faces"])|set(e["support"])|set(choice["collar"]))
    vertices,faces=np.unique(s.m.faces[ids],return_inverse=True)
    save(out/"local-geometry.json",dict(region=choice["id"],source_sha=sha,vertices=s.m.vertices[vertices].tolist(),
          vertex_ids=vertices.tolist(),faces=faces.reshape(-1,3).tolist(),face_ids=ids))
    if not e["reasons"]:
        folder=out/choice["id"]
        candidate(src,choice,e,folder,sha)
        result["attempt"]=qa(src,folder,choice,e,raw,original,ref/"mapping.json")
    assert digest(src)==sha
    save(out/"result.json",result)
    print(result["selected"],[(r["id"],d["reasons"]) for r,d in options],flush=True)

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("--ref",type=Path,default=Path("out/v6/release/staged"))
    a=p.parse_args();main(a.root,a.ref)
