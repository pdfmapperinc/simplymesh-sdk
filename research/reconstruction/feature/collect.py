"""Build self-contained evidence from actual inputs, candidates and decoded QA."""
import argparse
import json
from pathlib import Path
import shutil
import numpy as np
from strategy import read_json,save,read,digest
from quality import clearance,crease_metrics,triangle_quality
from mesh_io import mesh
from feature_corpus import CASES,POSITIVE

def compact(path,obj):
    path.write_text(json.dumps(obj,separators=(",",":"),allow_nan=False)+"\n")


def collect(root,archive):
    findings=[];fixtures={};decisions={};provenance={};checks={};attacks={}
    for split in ["development","validation"]:
        for case in CASES:
            key=split+"/"+case;folder=root/"runs"/key;base=root/"corpus"/key
            result=read_json(folder/"result.json");plan=read_json(folder/"proposals.json")
            src=read(base/"input.glb");truth=read(base/"oracle/truth.glb")
            labels=read_json(base/"oracle/labels.json")
            assert set(labels["repair_gt_faces"]).isdisjoint(labels["intact_gt_faces"])
            assert set(labels["repair_gt_faces"])|set(labels["intact_gt_faces"])==set(range(len(truth.faces)))
            assert digest(base/"input.glb")==plan["sha"]==result["input_sha"]
            assert np.array_equal(truth.faces,src.faces)
            fixtures[key]=dict(truth_vertices=truth.vertices.tolist(),faces=truth.faces.tolist(),labels=labels,
                input_sha=result["input_sha"],truth_sha=digest(base/"oracle/truth.glb"),
                input_vertex_changes=[[int(v),src.vertices[v].tolist()] for v in np.flatnonzero(np.any(src.vertices!=truth.vertices,axis=1))])
            decisions[key]=plan;audits=[]
            for a in result["attempts"]:
                o=a["origins"];r,e=next((r,e) for r,e in zip(plan["regions"],plan["evidence"]) if r["id"]==o["region"])
                path=folder/o["region"]/"candidate.glb";out=read(path)
                assert digest(path)==a["output_sha"] and all(o["faces"][i] is None for i in o["new_region_faces"])
                recalculated=clearance(src,out,r,o,e["edge_scale"])
                assert recalculated==a["clearance"],(key,recalculated,a["clearance"])
                report,errors=crease_metrics(out,o,e,truth,labels)
                assert not errors and report==a["feature"]
                provenance[key]=o
                audits.append({k:a[k] for k in ("v8_audit","feature","clearance","geometry","oracle","violations","visual","accepted")})
                if split=="validation" and case=="one_side":
                    # Translate the new patch towards the immutable witness wall.
                    # The clearance gate must reject it independently of seam QA.
                    patch_vertices=np.unique(out.faces[o["new_region_faces"]])
                    xyz=out.vertices.copy()
                    xyz[patch_vertices,0]-=.04
                    narrowed=clearance(src,mesh(xyz,out.faces),r,o,e["edge_scale"])
                    assert not narrowed["passed"] and narrowed["reduced_source_faces"]
                    attacks["narrowed_gap"]=narrowed
                if split=="validation" and case=="convex_right":
                    # Rotate the label assignment, break an oriented crease edge,
                    # and introduce a referenced T vertex at an edge midpoint.
                    wrong=dict(o,sides=[1-i for i in o["sides"]])
                    _,bad_norm=crease_metrics(out,wrong,e,truth,labels)
                    assert "side_normals" in bad_norm and "crease_incidence" in bad_norm
                    v,w=o["spine"][:2];mid=(out.vertices[v]+out.vertices[w])/2
                    idx=len(out.vertices);extra=mesh(np.vstack([out.vertices,mid]),np.vstack([out.faces,[idx,0,1]]))
                    _,bad_t=crease_metrics(extra,o,e)
                    assert "crease_incidence" in bad_t
                    bad_faces=out.faces.copy();f=o["new_region_faces"][0];bad_faces[f,1]=bad_faces[f,0]
                    shapes=triangle_quality(mesh(out.vertices,bad_faces),[f],e["edge_scale"])
                    assert shapes["degenerate"]==1
                    attacks=dict(exchanged_sides=bad_norm,t_vertex=bad_t,collapsed_triangle=shapes)
            checks[key]=audits
            if case in POSITIVE:
                assert len(audits)==1 and audits[0]["accepted"] and not audits[0]["violations"],key
                assert audits[0]["v8_audit"]["local_scan"]["effect"]["passed"]
            else:assert not result["attempts"] and result["input_sha"]==result["output_sha"]
            for a in result["attempts"]:
                a.pop("origins");a.pop("oracle");a.pop("v8_audit")
            result.pop("evidence")
            findings.append(result)
    save(archive/"benchmarks/synthetic.json",findings)
    compact(archive/"reports/fixtures.json",fixtures)
    compact(archive/"reports/evidence.json",decisions)
    compact(archive/"reports/provenance.json",provenance)
    compact(archive/"reports/decoded-qa.json",checks)
    save(archive/"reports/negative-qa.json",attacks)
    real=read_json(root/"scoop/result.json")
    inventory=read_json(Path("progress/v8/reports/scoop-regions.json"))
    region_ids=sorted(r["id"] for r in inventory)
    assert len(set(region_ids))==len(region_ids)==real["all_regions"]
    save(archive/"reports/region-conflicts.json",dict(nodes=region_ids,edges=real["conflicts"]))
    assert len(real["conflicts"])==54 and sum(real["seven"].values())==100
    save(archive/"reports/scoop-diagnostics.json",real["diagnostics"])
    save(archive/"benchmarks/scoop.json",{k:v for k,v in real.items() if k not in ("conflicts","diagnostics")})
    shutil.copyfile(root/"scoop/local-geometry.json",archive/"reports/scoop-local.json")
    counter=read_json(archive/"reports/controller.json")
    assert counter["conflict"]["all_remaining_mapped"] and counter["conflict"]["stale_blocked"]
    assert not counter["cross_side"]["audit"]["effect"]["passed"]
    print("24 source hashes, disjoint oracle masks, 10 decoded patches, 10 exhaustive clearance rechecks, 14 unchanged controls, feature negatives, conflict epochs and cross-side rejection verified.")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("archive",type=Path)
    args=p.parse_args();collect(args.root,args.archive)
