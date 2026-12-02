"""Intersection-first local reconstruction. Independent oracle scores proposals afterwards."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time
try:
    import resource
except ImportError:
    resource=None
import sys
import numpy as np

from regions import Surface, reconstruct
from mesh_io import mesh, read, save, write
from evaluate import evaluate, topology, native
from fixtures import CASES


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text())


def command(*args):
    return json.loads(subprocess.check_output([str(x) for x in args],timeout=120))


def small(metrics):
    return {k:metrics[k] for k in ("complete","confirmed","semantic_unknown","numerically_ambiguous",
            "new_forbidden","unmatched_forbidden","new_uncertain","status")}


def exact_outside(before,after,origins,region):
    retained=[(i,f) for i,f in enumerate(origins["faces"]) if f is not None]
    expected=set(range(len(before.faces)))-set(region["faces"])
    if len(after.faces)!=len(origins["faces"]) or len(retained)!=len(expected) or {f for _,f in retained}!=expected:
        return False
    out=np.asarray([i for i,_ in retained],dtype=int);src=np.asarray([f for _,f in retained],dtype=int)
    return (np.array_equal(after.faces[out],before.faces[src]) and
            np.array_equal(after.triangles[out],before.triangles[src]))


def gain_gate(before_pairs, after_pairs, origins, targets):
    # A pair survives only via two exact, unchanged triangles and identical
    # classification. Consequently its position and whole geometry are fixed.
    old={tuple(p) for p in before_pairs};target={tuple(p) for p in targets}
    inherited=set(); failures=[]
    for a,b,tag in after_pairs:
        left,right=origins[a],origins[b]
        if left is not None and right is not None:
            key=(*sorted((left,right)),tag)
            if key in old:
                inherited.add(key);continue
        failures.append([a,b,tag])
    removed=target-inherited
    return dict(targeted=len(target),eliminated_targets=[list(p) for p in sorted(removed)],
                remaining_targets=len(target & inherited),remaining_exact=len(inherited),
                novel_or_unmatched=failures,passed=bool(target and target<=old and removed and not failures))


def controls(before, after, region, origins):
    # The interface must occur once with each orientation on the decoded mesh.
    loop=region["boundary"];added=[i for i,v in enumerate(origins["faces"]) if v is None]
    rim=set(zip(loop,loop[1:]+loop[:1]))
    edges=Counter((int(u),int(v)) for a,b,c in after.faces[added] for u,v in [(a,b),(b,c),(c,a)])
    outside=Counter((int(u),int(v)) for i,(a,b,c) in enumerate(after.faces)
                    if origins["faces"][i] is not None for u,v in [(a,b),(b,c),(c,a)])
    exposed={uv for uv,n in edges.items() if n!=edges[uv[::-1]]}
    seam=(exposed==rim and all(edges[uv]==1 and outside[uv[::-1]]==1 for uv in rim)
          and all(n==1 for n in edges.values()))
    regular=bool(len(added) and all(after.area_faces[i]>0 for i in added))
    normal=np.asarray(region["collar_normal"])
    cosine=float(np.min(after.face_normals[added]@normal)) if added else -1
    return dict(exact_outside=bool(exact_outside(before,after,origins,region)),seam=seam,valid_patch_faces=regular,
                patch_min_normal_cos=cosine,normal_consistent=bool(cosine>=np.cos(np.radians(20))),
                preserved_euler=bool(after.euler_number==before.euler_number))


def local_scans(before, after, region, origins, scanner):
    old_ids=sorted(set(region["faces"])|set(region["collar"]))
    collar=set(region["collar"])
    new_ids=[f for f,i in enumerate(origins["faces"]) if i is None or i in collar]
    results=[]
    with tempfile.TemporaryDirectory() as temp:
        for m,ids,name in [(before,old_ids,"before"),(after,new_ids,"after")]:
            vertices,ix=np.unique(m.faces[ids],return_inverse=True)
            path=Path(temp)/(name+".glb")
            write(path,mesh(m.vertices[vertices],ix.reshape(-1,3)))
            results.append(command(scanner,path))
    old,new=results
    remap={s:i for i,s in enumerate(old_ids)}
    lineage=[remap.get(origins["faces"][f]) for f in new_ids]
    targets=[[remap[a],remap[b],t] for a,b,t in region["targets"]]
    return dict(before=small(old["metrics"]),after=small(new["metrics"]),
                effect=gain_gate(old["pairs"],new["pairs"],lineage,targets))


def inspect_candidate(source, dest, row, pairs, args, original, mapping):
    before=read(source);candidate=dest/"candidate.glb";new=read(candidate)
    origins=read_json(dest/"origins.json"); checks=controls(before,new,row,origins)
    native_audit=command(args.scan,original,source,mapping,candidate,dest/"origins.json")
    a=native_audit["vs_repaired"];b=native_audit["vs_original"]
    local=local_scans(before,new,row,origins,args.scan)
    effect=gain_gate(pairs,a["pairs"],origins["faces"],row["targets"])
    # Count the localized candidate findings as well as the full-scene comparison.
    generated=set(origins["new_region_faces"])
    changed_contacts=[p for p in a["pairs"] if p[0] in generated or p[1] in generated]
    old_top=topology(args.cli,source);new_top=topology(args.cli,candidate)
    stable=["edge_components","vertex_components","boundary_edges"]
    defects=["winding_conflicts","bow_tie_vertices","nonmanifold_edges","degenerate_faces","coincident_faces"]
    topo=all(old_top[k]==new_top[k] for k in stable) and all(new_top[k]<=old_top[k] for k in defects)
    flags=[k for k in ("exact_outside","seam","valid_patch_faces","normal_consistent","preserved_euler") if not checks[k]]
    if not local["effect"]["passed"]:flags.append("local_effect")
    if not topo:flags.append("native_topology")
    if not effect["passed"]:flags.append("positive_repair_effect")
    if not native_audit["baseline_ok"] or any(x["metrics"]["status"]!="passed" for x in [a,b]):flags.append("native_lineage")
    return dict(violations=flags,interface=checks,local_scan=local,effect=effect,local_generated_contacts=changed_contacts,
        repaired_scan=small(a["metrics"]),original_scan=small(b["metrics"]),decoded_topology=new_top,
        protection={k:native_audit["protection"][k] for k in ("protected_faces","protected_vertices",
        "fully_locked_faces","eligible_edges_before_link_and_cost","protected_area_fraction")})


def new_candidate(source, folder, row, probe):
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        candidate,origins=reconstruct(read(source),row,probe,Path(tmp))
    write(folder/"candidate.glb",candidate,source)
    save(folder/"origins.json",origins)


def inventory(source,args,protection=None,confidence=None):
    raw=command(args.scan,source)
    if not raw["metrics"]["complete"] or raw["metrics"]["numerically_ambiguous"]:
        raise ValueError("incomplete source inventory")
    surf=Surface(read(source),raw["pairs"],protection,confidence)
    regions=surf.inventory()
    assigned=sum(len(r["targets"]) for r in regions)
    if assigned!=raw["metrics"]["confirmed"]:raise ValueError("unassigned confirmed findings")
    return raw,regions


def synthetic(case, args):
    folder=args.work/"corpus"/args.split/case
    source=folder/"input.glb";dest=args.work/"runs"/args.split/case;dest.mkdir(parents=True,exist_ok=True)
    started=time.monotonic()
    raw,regions=inventory(source,args)
    save(dest/"regions.json",regions)
    sha=digest(source)
    result=dict(case=case,split=args.split,source_sha=sha,inventory=small(raw["metrics"]),
                regions=len(regions),decisions={r["id"]:r["reasons"] for r in regions},attempts=[])
    m=read(source)
    mapping=dest/"identity.json"
    save(mapping,{"primitives":[{"repaired_face_to_source_face":list(range(len(m.faces)))}]})
    # No label or oracle is read before proposal and lineage checks.
    for row in [r for r in regions if not r["reasons"]][:1]:
        out=dest/row["id"];new_candidate(source,out,row,args.probe)
        audit=inspect_candidate(source,out,row,raw["pairs"],args,source,mapping)
        labels=read_json(folder/"oracle/labels.json")
        qa=evaluate(source,folder/"oracle/truth.glb",labels,out/"candidate.glb",args.cli)
        independent=native(args.cli,"quality",folder/"oracle/truth.glb",out/"candidate.glb")
        q=independent["primitives"][0]["quality"]
        audit.update(oracle=qa,geometry_to_truth=q,region=row["id"],output_sha=digest(out/"candidate.glb"))
        audit["violations"]+=qa["violations"]+q["violations"]
        audit["accepted"]=not audit["violations"]
        result["attempts"].append(audit)
    assert sha==digest(source)
    result["elapsed_seconds"]=time.monotonic()-started
    result["process_rss_native_units"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if resource else None
    save(dest/"result.json",result)


def parser():
    p=argparse.ArgumentParser()
    p.add_argument("--work",type=Path,default=Path("out/v8"))
    p.add_argument("--scan",type=Path,default=Path("out/v8/scan"))
    p.add_argument("--probe",type=Path,default=Path("out/v7/reconstruction_probe"))
    p.add_argument("--cli",type=Path,default=Path("build/mac-arm64-cpu-release/assetopt"))
    return p


if __name__=="__main__":
    p=parser();p.add_argument("split",choices=["development","validation"]);p.add_argument("--case",choices=CASES)
    args=p.parse_args()
    if args.case: synthetic(args.case,args)
    else:
        for name in CASES:
            subprocess.run([sys.executable,__file__,*sys.argv[1:],"--case",name],check=True)
            result=read_json(args.work/"runs"/args.split/name/"result.json")
            print(name,result["regions"],result["decisions"],[r["violations"] for r in result["attempts"]],flush=True)
