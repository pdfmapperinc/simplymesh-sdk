"""Blind volume proposals first, then independent native, oracle and rendered QA."""
import argparse
import json
from pathlib import Path
try:
    import resource
except ImportError:
    resource=None
import subprocess
import sys
import time

import numpy as np
from volume_field import admissions, grid, joined, query, signs, SPACING, read, save, digest
from run import ARGS, BLENDER, analyze, fresh_render
from controller import conflicts
from quality import clearance, triangle_quality
from evaluate import evaluate, native, segment
from experiment import inspect_candidate
from volume_corpus import CASES

def load(path):
    return json.loads(path.read_text())


def summarize_field(g,dest):
    phi=g["phi"]
    mid=phi.shape[1]//2
    np.savez_compressed(dest,vertices=g["vertices"],faces=g["faces"],origin=g["origin"],axes=g["axes"],
                        phi=phi[:,mid,:],w=g["w"][:,mid,:],invalid=g["invalid"][:,mid,:],
                        x=g["axis"][0],z=g["axis"][2],section_y=g["axis"][1][mid])
    return dict(shape=list(phi.shape),voxel=g["step"],band=3*g["step"],
                sigma_voxels=.65,field_bytes=sum(g[k].nbytes for k in ("phi","w","dist","invalid")),
                unknown_off_surface=int(g["invalid"].sum()),mc_vertices=len(g["vertices"]),
                mc_triangles=len(g["faces"]),auxiliary_caps=0,
                boundary_edges=int((np.unique(np.sort(np.vstack([g["faces"][:,[0,1]],g["faces"][:,[1,2]],
                      g["faces"][:,[2,0]]]),axis=1),axis=0,return_counts=True)[1]==1).sum()))


def verify(src,original,mapping,dest,row,rec,scan,truth=None,labels=None):
    out=dest/"candidate.glb"
    before,after=read(src),read(out)
    org=load(dest/"origins.json")
    audit=inspect_candidate(src,dest,row,scan["pairs"],ARGS,original,mapping)
    errors=list(audit["violations"])
    gap=clearance(before,after,row,org,rec["h"])
    shape=triangle_quality(after,org["new_region_faces"],rec["h"])
    if not gap["passed"]:errors.append("clearance")
    if shape["degenerate"] or shape["near_degenerate"] or shape["min_angle"]["min"]<3 or shape["aspect"]["max"]>25:
        errors.append("triangle_quality")
    used=np.unique(after.faces)
    loop=org["boundary"]
    junctions=[]
    for a,b in zip(loop,loop[1:]+loop[:1]):
        v=after.vertices[b]-after.vertices[a]
        off=after.vertices[used]-after.vertices[a]
        u=(off@v)/(v@v)
        hit=(u>1.e-6)&(u<1-1.e-6)&(np.linalg.norm(off-u[:,None]*v,axis=1)<1.e-6*rec["h"])
        junctions.extend(used[hit].tolist())
    if junctions:errors.append("rim_t_junction")
    ids=rec["support"];c=before.triangles_center[ids];n=before.face_normals[ids]
    pts=np.concatenate([c+d*rec["h"]*n for d in (-.7,-.35,.35,.7)])
    stable=bool(np.all(signs(query(after,pts)[:,0])==signs(np.ravel(rec["winding"]))))
    if not stable:errors.append("changed_collar_occupancy")
    volume=abs(after.volume-before.volume)/max(abs(before.volume),1.e-30)
    if before.is_watertight and volume>.04:errors.append("volume_change")
    geom=native(ARGS.cli,"quality",truth or src,out)
    errors+=geom["primitives"][0]["quality"]["violations"]
    if not geom["same_pivots"]:errors.append("pivot")
    oracle=evaluate(src,truth,labels,out,ARGS.cli) if truth else None
    if oracle:errors+=oracle["violations"]
    vis_dir=fresh_render(dest,"cycles")
    subprocess.run([sys.executable,"tools/visual_qa.py","--source",str(truth or original),"--reference",
                    str(truth or src),"--candidate",str(out),"--blender",BLENDER,"--out",str(vis_dir)],
                   check=True,capture_output=True,timeout=420)
    visual=load(vis_dir/"visual_report.json")["comparisons"]["candidate-0-candidate"]
    if not visual["passed_sampled_views"]:errors.append("visual")
    return dict(accepted=not errors,reasons=sorted(set(errors)),intersection=audit,geometry=geom,oracle=oracle,
                shape=shape,clearance=gap,visual=visual,rim_t_junctions=junctions,stable_collar=stable,
                volume_relative_to_input=float(volume),origins=org,output_sha=digest(out))


def experiment(src,dest,original=None,mapping=None,protection=None,confidence=None,oracle_dir=None,real=False):
    dest.mkdir(parents=True,exist_ok=True)
    start=time.monotonic()
    sha=digest(src)
    surf,raw,rows=analyze(src,protection,confidence)
    records=admissions(surf,rows)
    graph=conflicts(rows)
    rec_by_id={r["region"]:r for r in records}
    # Rank before constructing anything, using observed data only.
    def rank(row):
        r=rec_by_id[row["id"]]
        return (bool(r["reasons"]),not r["boundary_supported"],not r["sign_supported"],len(r["reasons"]),
                -r["stable_fraction"],len(row["faces"]),row["id"])
    chosen=min(rows,key=rank) if rows else None
    plan=dict(sha=sha,admissions=records,selected=chosen["id"] if chosen else None,conflicts=graph)
    save(dest/"plan.json",plan)
    fields=[];guided=None;reason=None;candidate_dir=None
    if chosen:
        rec=rec_by_id[chosen["id"]]
        if not rec["reasons"] or real or chosen["boundary"]:
            # Rejected controls may have an illustrative raw field, never a publishable patch.
            try:
                gs=[]
                for i,factor in enumerate(SPACING):
                    g=grid(surf.m,chosen,rec,factor)
                    fields.append(summarize_field(g,dest/f"grid-{i}.npz"))
                    gs.append(g)
                if not rec["reasons"]:
                    guided=joined(src,chosen,rec,gs,dest/"joined",sha)
                    candidate_dir=dest/"joined"
            except ValueError as e:
                reason=str(e)
    if not mapping:
        mapping=dest/"identity.json"
        save(mapping,{"primitives":[{"repaired_face_to_source_face":list(range(len(surf.m.faces)))}]})
    # No oracle file is read before this point.
    oracle=load(oracle_dir/"labels.json") if oracle_dir else None
    truth=oracle_dir/"truth.glb" if oracle_dir else None
    qa=verify(src,original or src,mapping,candidate_dir,chosen,rec,raw,truth,oracle) if candidate_dir else None
    accepted=bool(qa and qa["accepted"])
    output=candidate_dir/"candidate.glb" if accepted else src
    post=None
    if accepted:
        try:
            joined(output,chosen,rec,[],dest/"stale-attempt",sha)
        except ValueError as exc:
            if str(exc)!="inadmissible_or_stale":
                raise
        else:
            raise AssertionError("old mask unexpectedly accepted on a different reference")
        _,new_raw,new_rows=analyze(output)
        post=dict(sha=digest(output),regions=[r["id"] for r in new_rows],conflicts=conflicts(new_rows),
                  remaining=new_raw["metrics"]["confirmed"],stale_plan_blocked=True)
    probes=[];rays=[]
    if oracle:
        qp=np.asarray([p["point"] for p in oracle["probes"]])
        w=query(surf.m,qp)[:,0]
        for spec,val,category in zip(oracle["probes"],w,signs(w)):
            probes.append(dict(**spec,w=float(val),observed={-1:"unknown",0:"outside",1:"inside"}[category]))
        for s in oracle["segments"]:
            rays.append(dict(name=s["name"],truth=segment(read(truth),s),input=segment(surf.m,s),output=segment(read(output),s)))
    assert digest(src)==sha
    result=dict(input_sha=sha,output_sha=digest(output),triangles=len(surf.m.faces),regions=len(rows),
                inventory=raw["metrics"],selected=plan["selected"],admissions=records,conflict_count=len(graph),
                selected_mask=chosen,fields=fields,guide=guided,field_stop=reason,qa=qa,accepted=accepted,
                reevaluation=post,probes=probes,rays=rays,seconds=time.monotonic()-start,
                peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if sys.platform=="darwin" and resource else None)
    save(dest/"result.json",result)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("work",type=Path);p.add_argument("split",choices=["development","validation","scoop"])
    p.add_argument("--case",choices=CASES)
    args=p.parse_args();d=args.work/"runs"/args.split
    if args.split=="scoop":
        r=Path("out/v6/release/staged")
        data=experiment(r/"source_repaired.glb",d,r/"source_original.glb",r/"mapping.json",
                        load(r/"protection.json"),load(Path("progress/v7/reports/scoop-confidence.json")),real=True)
        print("Scoop",data["regions"],data["selected"],data["accepted"])
    elif args.case:
        case=args.case;base=args.work/"corpus"/args.split/case
        data=experiment(base/"input.glb",d/case,oracle_dir=base/"oracle")
        print(case,data["inventory"]["confirmed"],data["regions"],data["accepted"],data["field_stop"],
              data["qa"]["reasons"] if data["qa"] else [r["reasons"] for r in data["admissions"]],flush=True)
    else:
        for case in CASES:
            subprocess.run([sys.executable,__file__,str(args.work),args.split,"--case",case],check=True)
