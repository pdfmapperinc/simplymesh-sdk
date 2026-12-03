"""Regression assertions for the archived reconstruction experiment and v6 release."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from asset_corpus import historical

import numpy as np
from corpus import CASES
from reconstruct import WRAPS
from mesh_io import read, save
from evaluate import scan, topology
from summarize import sha


def verify(work,archive,cli):
    rows=json.loads((archive/"benchmarks/synthetic.json").read_text())["evaluations"]
    scores={(r["split"],r["case"],r["method"]):r for r in rows}
    gt_checks={}
    gain_audit=[]
    for split in ("development","validation"):
        d=work/"corpus"/split
        assert sha(d/"sphere_face/input.glb")==sha(d/"sphere_aperture/input.glb")
        assert sha(d/"sphere_face/oracle/truth.glb")!=sha(d/"sphere_aperture/oracle/truth.glb")
        for name in CASES:
            truth=d/name/"oracle/truth.glb"
            labels=json.loads((d/name/"oracle/labels.json").read_text())
            m=read(truth);inside=set(labels["repair_gt_faces"]);outside=set(labels["intact_gt_faces"])
            assert not inside&outside and inside|outside==set(range(len(m.faces)))
            inv=scan(cli,truth);t=topology(cli,truth)
            assert inv["complete"] and not any(inv[k] for k in ("confirmed","semantic_unknown","numerically_ambiguous"))
            assert not any(t[k] for k in ("winding_conflicts","nonmanifold_edges","bow_tie_vertices","degenerate_faces","coincident_faces"))
            gt_checks[split+"/"+name]=dict(sha256=sha(truth),topology=t,inventory=inv)
            input_path=d/name/"input.glb"
            old_inventory=scan(cli,input_path)
            old_topology=topology(cli,input_path)
            gt_checks[split+"/"+name]["damaged_inventory"]=old_inventory
            source=read(input_path)
            dest=work/"experiments"/split/name/"patch"
            candidate=read(dest/"candidate.glb")
            assert np.array_equal(candidate.triangles[:len(source.faces)],source.triangles)
            assert json.loads((dest/"candidate.json").read_text())["lineage"]["new_face_source_id"] is None
            for method in ["patch",*WRAPS]:
                r=scores[split,name,method]
                if labels["defect"]!="none":
                    gains=[]
                    if r["patch"]["p95"]+1e-7<r["damaged_patch"]["p95"]:
                        gains.append("improved_truth_region_p95")
                    for k in ("boundary_edges","nonmanifold_edges","coincident_faces","bow_tie_vertices"):
                        if abs(r["new"][k]-t[k])<abs(old_topology[k]-t[k]):gains.append("reduced_"+k+"_discrepancy")
                    for k in ("confirmed","semantic_unknown"):
                        if r["intersection"][k]<old_inventory[k]:gains.append("reduced_"+k)
                    gain_audit.append(dict(split=split,case=name,method=method,verdict=r["verdict"],gains=gains))
                    if r["verdict"]=="passed":assert gains,(split,name,method)
                assert r["intersection"]["complete"] and bool(r["violations"])==(r["verdict"]=="rejected")
        assert scores[split,"sphere_face","patch"]["verdict"]=="passed"
        assert "semantic_probe" in scores[split,"sphere_aperture","patch"]["violations"]
        assert scores[split,"mug","patch"]["verdict"]=="passed"
        assert scores[split,"near_parts","tight"]["new"]["edge_components"]==1
        assert "topology" in scores[split,"open_plane","tight"]["violations"]
    save(archive/"reports/truth-checks.json",gt_checks)
    save(archive/"reports/defect-gain-audit.json",gain_audit)
    baseline=json.loads((archive/"reports/baseline-sha.json").read_text())
    proof={}
    for s,levels in [("independent",1),("staged",2),("webp/result",1)]:
        path=work/"regress"/s
        report=json.loads((path/"report.json").read_text())
        assert len(report["accepted_lods"])==levels
        for lod in report["accepted_lods"]:
            name=lod["file"];digest=sha(path/name)
            baseline_sha=baseline["webp-output"] if s.startswith("webp") else next(iter(baseline[name].values()))
            assert digest==lod["sha256"]==baseline_sha and not lod["fallback"]
            assert lod["verification"]=="sampled_visual"
            proof[s+"/"+name]=digest
    for key,path in [("scoop",historical("Scoop")),
                     ("fish",historical("fish")),
                     ("webp",work/"regress/webp/webp.glb"),("shell",Path("out/v6/release/shell.glb"))]:
        proof[key]=sha(path)
        assert proof[key]==baseline[key]["current_sha256"]
    proof["extension"]=sha(Path("out/dist/assetopt-0.6.0-macos_arm64.zip"))
    assert proof["extension"]==baseline["extension"]
    save(archive/"reports/regression-sha.json",proof)
    print("30 ground truths verified; 120 fixed comparisons; exact patch prefixes, ambiguity pair, protected feature controls and v6 SHA checks passed")


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("work",type=Path);p.add_argument("archive",type=Path)
    p.add_argument("--cli",type=Path,required=True)
    a=p.parse_args();verify(a.work,a.archive,a.cli.resolve())
