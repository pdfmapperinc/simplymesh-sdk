"""A region plan is owned by one decoded reference digest."""
from collections import defaultdict
from itertools import combinations
from pathlib import Path
import numpy as np
from run import ARGS,analyze,qa,read_json,read,save,digest,command,new_candidate,inspect_candidate
from feature_corpus import generate
from strategy import support_evidence,candidate
from mesh_io import mesh,write


def conflicts(rows):
    owners=defaultdict(list);overlap=defaultdict(list)
    for r in rows:
        for f in r["faces"]:owners[f].append(r["id"])
    for f,ids in owners.items():
        for pair in combinations(sorted(ids),2):overlap[pair].append(f)
    return [dict(a=a,b=b,shared=sorted(fs)) for (a,b),fs in sorted(overlap.items())]


class Epoch:
    def __init__(self,source):
        self.sha=digest(source)
        self.surface,self.raw,self.rows=analyze(source)
        self.graph=conflicts(self.rows)

    def assert_current(self,source):
        if digest(source)!=self.sha:raise ValueError("stale region plan")

    def after_acceptance(self,source,audit):
        if not audit["accepted"] or audit["output_sha"]!=digest(source):
            raise ValueError("unverified next reference")
        return Epoch(source)


def conflict_demo(root):
    out=root/"conflicts";out.mkdir(parents=True,exist_ok=True)
    gt,_,_=generate("concave_right",False,7)
    xyz=gt.vertices.copy()
    for vertex in (18*37+18,22*37+15):xyz[vertex,1]+=2.24*2/36
    src=out/"source.glb";write(src,mesh(xyz,gt.faces))
    before=Epoch(src)
    assert len(before.graph)==1
    smooth,= [r for r in before.rows if not r["reasons"]]
    mapping=out/"identity.json"
    save(mapping,{"primitives":[{"repaired_face_to_source_face":list(range(len(gt.faces)))}]})
    dest=out/"first";before.assert_current(src);new_candidate(src,dest,smooth,ARGS.probe)
    audit=inspect_candidate(src,dest,smooth,before.raw["pairs"],ARGS,src,mapping)
    new=dest/"candidate.glb";quality=command(ARGS.cli,"quality",src,new)
    import subprocess,sys
    from run import BLENDER,fresh_render
    render_dir=fresh_render(dest,"visual")
    subprocess.run([sys.executable,"tools/visual_qa.py","--blender",BLENDER,"--source",str(src),"--reference",str(src),
                    "--candidate",str(new),"--out",str(render_dir)],check=True,capture_output=True)
    visual=read_json(render_dir/"visual_report.json")["comparisons"]["candidate-0-candidate"]
    accepted=(not audit["violations"] and not quality["primitives"][0]["quality"]["violations"]
              and quality["same_pivots"] and visual["passed_sampled_views"])
    assert accepted,(audit["violations"],visual["worst_iou"])
    after=before.after_acceptance(new,dict(accepted=accepted,output_sha=digest(new)))
    try:before.assert_current(new)
    except ValueError:stale_blocked=True
    else:raise AssertionError("stale region accepted")
    origin=read_json(dest/"origins.json")["faces"]
    remaining={(a,b,k) for r in before.rows if r["id"]!=smooth["id"] for a,b,k in r["targets"]}
    recomposed={(min(origin[a],origin[b]),max(origin[a],origin[b]),k) for a,b,k in after.raw["pairs"]}
    assert recomposed==remaining and len(after.rows)==1
    return dict(before_sha=before.sha,after_sha=after.sha,graph=before.graph,applied=smooth["id"],
                first_gate=audit,geometry=quality,visual=visual,stale_blocked=stale_blocked,
                original_remaining_witnesses=len(remaining),all_remaining_mapped=True,
                new_regions=after.rows,recomputed_graph=after.graph,
                recomputed_evidence=[support_evidence(after.surface,r) for r in after.rows])


def relocated(root):
    d=root/"runs/development/one_side";base=root/"corpus/development/one_side";src=base/"input.glb"
    props=read_json(d/"proposals.json");r=props["regions"][0];e=props["evidence"][0]
    labels=read_json(base/"oracle/labels.json")
    assert {labels["side_faces"][f] for a,b,k in r["targets"] for f in (a,b)}=={0}
    clean=d/r["id"];m=read(clean/"candidate.glb");o=read_json(clean/"origins.json")
    right=int(np.argmax(np.array([p["n"] for p in e["planes"]])@np.array(labels["normals"][1])))
    side_lookup=dict(zip(o["new_region_faces"],o["sides"]))
    pairs=[(a,b) for a,b in m.face_adjacency if side_lookup.get(a)==right and side_lookup.get(b)==right]
    assert pairs
    idx,other=map(int,pairs[len(pairs)//2])
    # A transverse edge straddles the interior of the adjacent right-side
    # triangle, even when the input rounds differently on an oblique plane.
    center=m.triangles[other].mean(axis=0)
    dz=.08*e["edge_scale"]*m.face_normals[other]
    vertices=np.vstack([m.vertices,center+dz,center-dz]);k=len(vertices)-2
    faces=m.faces.tolist();a,b,c=faces[idx]
    faces[idx]=[a,b,k+1]
    faces.extend([[b,k,k+1],[k,a,k+1],[b,c,k],[c,a,k]])
    o["faces"] += [None]*4;o["sides"] += [right]*4
    o["new_region_faces"].extend(range(len(m.faces),len(faces)))
    dest=root/"cross-side";dest.mkdir(parents=True,exist_ok=True)
    write(dest/"candidate.glb",mesh(vertices,faces),src);save(dest/"origins.json",o)
    raw=command(ARGS.scan,src)
    audit=inspect_candidate(src,dest,r,raw["pairs"],ARGS,src,d/"identity.json")
    assert audit["interface"]["exact_outside"] and audit["effect"]["eliminated_targets"]
    assert audit["effect"]["novel_or_unmatched"] and "native_lineage" in audit["violations"]
    assert any(side_lookup.get(f,right if f>=len(m.faces) else None)==right
               for a,b,k in audit["effect"]["novel_or_unmatched"] for f in (a,b))
    return dict(original_author_side=0,new_author_side=1,region=r["id"],audit=audit)


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("out",type=Path)
    args=p.parse_args()
    save(args.out,dict(conflict=conflict_demo(args.root),cross_side=relocated(args.root)))
