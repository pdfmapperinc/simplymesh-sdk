"""Collect blind evaluation, reproducible synthetic data and real-mesh evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import numpy as np
from mesh_io import read,save
from evaluate import distances,topology,scan,LIMITS
from correspondence import spatial_hints
from corpus import CASES


def load(path):
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def collect(corpus, experiments, archive):
    rows=[];fixtures={};mapped={}
    for split in ("development","validation"):
        for case in CASES:
            d=corpus/split/case
            key=split+"/"+case
            fixtures[key]=dict(labels=load(d/"oracle/labels.json"))
            for label,file in [("ground_truth",d/"oracle/truth.glb"),("damaged",d/"input.glb")]:
                m=read(file)
                fixtures[key][label]=dict(sha256=sha(file),vertices=m.vertices.tolist(),faces=m.faces.tolist())
            for p in sorted((experiments/key).glob("*/evaluation.json")):
                r=load(p);r.update(case=case,split=split,glb_bytes=(p.parent/"candidate.glb").stat().st_size)
                rows.append(r)
                mapped[key+"/"+r["method"]]=spatial_hints(read(d/"input.glb"),read(p.parent/"candidate.glb"),
                    load(p.parent/"candidate.json")["lineage"],load(p.parent/"classification.json"),limit=3)
    (archive/"reports/synthetic-meshes.json").write_text(json.dumps(fixtures,separators=(",",":"))+"\n")
    save(archive/"benchmarks/synthetic.json",dict(limits=LIMITS,evaluations=rows))
    save(archive/"reports/spatial-correspondence.json",mapped)


def real(root,reference,cli,archive):
    src=reference/"source_repaired.glb";m=read(src)
    before=load(reference/"report.json")
    all_rows={}
    for kind in ("original","repaired"):
        f=reference/("source_"+kind+".glb")
        all_rows[kind]=dict(topology=topology(cli,f),bytes=f.stat().st_size,sha256=sha(f),inventory=scan(cli,f))
    conf=load(root/"scoop/patch/classification.json")
    save(archive/"reports/scoop-confidence.json",conf)
    summary={}
    for index,kind in enumerate(("patch","coarse","fine","tight","feature")):
        folder=root/"scoop"/kind; out=folder/"candidate.glb"
        data=load(folder/"candidate.json");candidate=read(out)
        comparison=load((root/("scoop-feature-visual" if kind=="feature" else "scoop-visual"))/"visual_report.json")
        vis=comparison["comparisons"][f"candidate-{0 if kind=='feature' else index}-candidate"]
        scans=load(folder/"intersections.json")
        for phase in ("vs_original","vs_repaired","repaired_vs_original"):
            scans[phase].pop("details",None)
        rss=re.search(r"(\d+)\s+maximum resident set size",(archive/"logs"/("scoop-"+kind+".log")).read_text())
        regions={key:distances(m,candidate,ids,m.scale,n=512) for key,ids in conf["groups"].items()}
        row=dict(method=kind,generation=data,topology=topology(cli,out),quality=load(folder/"quality.json"),
                 intervals_by_source_class=regions,intersections=scans,visual=vis,sha256=sha(out),
                 glb_bytes=out.stat().st_size,process_peak_rss_bytes=int(rss[1]),
                 source_correspondence=spatial_hints(m,candidate,data["lineage"],conf),
                 reference_qualified=False)
        ref_counts=all_rows["repaired"]["inventory"]
        final=scans["vs_repaired"]
        reasons=[]
        if not scans["baseline_ok"] or any(not scans[k]["complete"] or scans[k]["status"]!="passed" for k in ("vs_original","vs_repaired")):
            reasons.append("incomplete_or_new_contact")
        if row["topology"]["edge_components"]!=all_rows["repaired"]["topology"]["edge_components"]:
            reasons.append("components_changed_without_authorized_merge")
        if final["confirmed"]>=ref_counts["confirmed"] and final["semantic_unknown"]>=ref_counts["semantic_unknown"] and not data["lineage"]["new_face_regions"]:
            reasons.append("no_measured_repair")
        for key in ("apparently_reliable","protected_feature"):
            reg=regions[key]
            if reg and (reg["p95"]>LIMITS["intact_p95"] or reg["sample_max"]>LIMITS["intact_sample_max"] or reg["normal_p95"]>LIMITS["normals_p95_deg"]):
                reasons.append("changed_"+key)
        if not vis["passed_sampled_views"]:
            reasons.append("cycles_veto")
        row["rejection_reasons"]=reasons
        row["reference_qualified"]=not reasons
        if not reasons:
            raise RuntimeError("candidate requires real-asset semantic review and trial simplification")
        summary[kind]=row
    save(archive/"benchmarks/scoop.json",dict(inputs=all_rows,variants=summary,
         strategy_a=dict(accepted_lods=before["accepted_lods"],performance=before["performance"],
                         resources=before["resource_accounting"]),strategy_b_lods=[]))


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("work",type=Path);p.add_argument("archive",type=Path)
    p.add_argument("--reference",type=Path,required=True);p.add_argument("--cli",type=Path,required=True)
    a=p.parse_args()
    collect(a.work/"corpus",a.work/"experiments",a.archive)
    real(a.work,a.reference,a.cli.resolve(),a.archive)
