"""Archive decoded measurements independently of generator-only oracle labels."""
import argparse
import json
from pathlib import Path
import numpy as np
from study import load
from volume_field import read, digest, save
from volume_corpus import CASES


def compact(path,data):
    path.write_text(json.dumps(data,separators=(",",":"),allow_nan=False)+"\n")


def collect(work,out):
    fixtures={}
    benchmark=[]
    decisions={}
    audits={}
    for split in ("development","validation"):
        for name in CASES:
            key=split+"/"+name
            folder=work/"runs"/key
            src=work/"corpus"/key
            result=load(folder/"result.json")
            a=read(src/"input.glb")
            truth=read(src/"oracle/truth.glb")
            assert digest(src/"input.glb")==result["input_sha"]
            assert len(truth.vertices)==len(a.vertices)
            fixture=dict(truth_vertices=truth.vertices.tolist(),truth_faces=truth.faces.tolist(),
                         truth_sha=digest(src/"oracle/truth.glb"),labels=load(src/"oracle/labels.json"),
                         damaged_vertices=[[int(i),a.vertices[i].tolist()] for i in
                                           np.flatnonzero(np.any(truth.vertices!=a.vertices,axis=1))])
            if not np.array_equal(truth.faces,a.faces):
                fixture["input_faces"]=a.faces.tolist()
            decisions[key]=dict(admissions=result.pop("admissions"),region=result.pop("selected_mask"))
            qa=result.pop("qa")
            if qa:
                outmesh=read(folder/"joined/candidate.glb")
                assert np.array_equal(outmesh.vertices[:len(a.vertices)],a.vertices)
                o=qa["origins"]
                assert qa["output_sha"]==digest(folder/"joined/candidate.glb")
                fixture["patch"]=dict(vertices=outmesh.vertices[len(a.vertices):].tolist(),
                                      faces=outmesh.faces[o["new_region_faces"]].tolist())
                audits[key]=qa
            assert result["accepted"]==(digest(src/"input.glb")!=result["output_sha"])
            result["case"]=name
            result["split"]=split
            fixtures[key]=fixture
            benchmark.append(result)
    compact(out/"reports/synthetic-geometry.json",fixtures)
    compact(out/"reports/synthetic-admissions.json",decisions)
    save(out/"reports/decoded-qa.json",audits)
    save(out/"benchmarks/synthetic.json",benchmark)
    real=load(work/"runs/scoop/result.json")
    plan=load(work/"runs/scoop/plan.json")
    assert real["conflict_count"]==54 and real["regions"]==124
    save(out/"reports/scoop-regions.json",dict(admissions=real.pop("admissions"),conflicts=plan["conflicts"],
                                              selected_mask=real.pop("selected_mask")))
    save(out/"benchmarks/scoop.json",real)
    print("Checked source/candidate digests and decoded exterior geometry for both splits. Archived 124 real admissions.")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("work",type=Path);parser.add_argument("archive",type=Path)
    args=parser.parse_args()
    collect(args.work,args.archive)
