"""Generate research candidates from a damaged position-only GLB. No oracle input."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import tempfile
import time

import numpy as np
from mesh_io import read, write, save, mesh


WRAPS = {"coarse":(.09,.008),"fine":(.035,.008),"tight":(.035,.002)}


def classify(m, inventory=None):
    edges=defaultdict(list)
    for i,(a,b,c) in enumerate(m.faces):
        for u,v in ((a,b),(b,c),(c,a)):
            edges[tuple(sorted((u,v)))].append((i,int(u),int(v)))
    incident=defaultdict(list)
    reasons=[set() for _ in m.faces]
    for uses in edges.values():
        if len(uses)==1:
            f,u,v=uses[0]
            incident[u].append((v,f));incident[v].append((u,f))
            reasons[f].add("open_boundary")
        elif len(uses)>2:
            for f,_,_ in uses:
                reasons[f].add("nonmanifold")
        else:
            (a,u,v),(b,x,y)=uses
            if u==x:
                reasons[a].add("winding");reasons[b].add("winding")
            if m.face_normals[a]@m.face_normals[b]<.65:
                reasons[a].add("feature");reasons[b].add("feature")
    if inventory:
        for f,_,bits in inventory["repaired_original_face_reason"]:
            if bits&1:reasons[f].add("forbidden")
            if bits&2:reasons[f].add("uncertain")
        for a,b,*_ in inventory.get("thin_pairs_repaired_original_axis_gap",[]):
            reasons[a].add("thin");reasons[b].add("thin")
    loops=[]
    pending=set(incident)
    from scipy.sparse.csgraph import connected_components
    from scipy.sparse import coo_matrix
    adj=m.face_adjacency
    _,comps=connected_components(coo_matrix((np.ones(len(adj)),(adj[:,0],adj[:,1])),shape=(len(m.faces),)*2),directed=False)
    scales={c:float(np.linalg.norm(np.ptp(m.vertices[m.faces[comps==c]].reshape(-1,3),axis=0))) for c in np.unique(comps)}
    while pending:
        seed=min(pending)
        stack=[seed];group=set()
        while stack:
            v=stack.pop()
            if v in group:continue
            group.add(v);stack.extend(n for n,_ in incident[v] if n not in group)
        pending-=group
        row=dict(region=int(seed),vertices=sorted(map(int,group)),eligible=False,reason="branched_or_large")
        loops.append(row)
        if len(group)>32 or any(len(incident[v])!=2 for v in group):continue
        # Follow the opposite orientation of the existing boundary halfedge.
        order=[seed];support=[]
        while len(order)<=len(group):
            v=order[-1]
            options=[(n,f) for n,f in incident[v] if edges[tuple(sorted((n,v)))][0][1]==n]
            if len(options)!=1:break
            n,f=options[0];support.append(f)
            if n==seed:break
            if n in order:break
            order.append(n)
        if len(order)!=len(group) or len(support)!=len(order):continue
        row.update(vertices=order,support=support)
        pts=m.vertices[order];center=pts.mean(0)
        _,_,vt=np.linalg.svd(pts-center,full_matrices=False)
        diameter=np.linalg.norm(np.ptp(pts,axis=0))
        align=float(np.min(np.abs(m.face_normals[support]@vt[-1])))
        rel=diameter/max(1e-30,scales[comps[support[0]]])
        bend=float(np.max(np.abs((pts-center)@vt[-1]))/max(diameter,1e-30))
        row.update(relative_span=rel,min_normal_alignment=align,relative_nonplanarity=bend)
        obstruct=any(reasons[f]&{"forbidden","uncertain","thin","nonmanifold","winding"} for f in support)
        row["eligible"]=bool(rel<=.60 and align>=.54 and bend<=.15 and not obstruct)
        row["reason"]="disk_hypothesis" if row["eligible"] else "intent_or_feature_ambiguous"
    return loops,reasons


def generate(src, dest, method, probe, inventory=None):
    start=time.monotonic()
    m=read(src);dest.mkdir(parents=True,exist_ok=True)
    loops,reasons=classify(m,inventory)
    groups={"apparently_reliable":[],"confirmed_defect":[],"ambiguous":[],"protected_feature":[]}
    for i,r in enumerate(reasons):
        key=("confirmed_defect" if r&{"nonmanifold","winding","forbidden"} else "ambiguous" if r&{"uncertain","open_boundary"}
             else "protected_feature" if r else "apparently_reliable")
        groups[key].append(i)
    # Freeze evidence before generating a candidate, including all hypotheses that may be edited.
    save(dest/"classification.json",dict(groups=groups,loops=loops,labels="diagnostic classes, not probabilities"))
    parameters=WRAPS.get(method)
    if method=="feature":
        parameters=(float(np.clip(1.5*np.median(m.edges_unique_length)/m.scale,.006,.035)),.0005)
    added=[]
    with tempfile.TemporaryDirectory() as td:
        inp=Path(td)/"input.txt";out=Path(td)/"output.txt"
        if method=="patch":
            for region in loops:
                if not region["eligible"]:continue
                idx=region["vertices"]
                np.savetxt(inp,m.vertices[idx],header=f"{len(idx)} 0",comments="")
                cp=subprocess.run([probe,"patch",inp,out],capture_output=True,timeout=15)
                if cp.returncode:
                    region["triangulation"]="declined";continue
                faces=np.asarray(idx)[np.loadtxt(out,ndmin=2,dtype=int)]
                added.extend((int(region["region"]),f.tolist()) for f in faces)
            result=mesh(m.vertices,[*m.faces,*[f for _,f in added]])
            lineage=dict(exact_source_face_prefix=len(m.faces),new_face_regions=[r for r,_ in added],
                         new_face_source_id=None)
        else:
            alpha,offset=parameters
            with inp.open("w") as fp:
                print(len(m.vertices),len(m.faces),file=fp)
                np.savetxt(fp,m.vertices);np.savetxt(fp,m.faces,fmt="%d")
            subprocess.run([probe,"wrap",inp,out,str(alpha*m.scale),str(offset*m.scale)],check=True,timeout=90)
            with out.open() as fp:
                nv,nf=map(int,fp.readline().split())
                vertices=np.loadtxt(fp,max_rows=nv,ndmin=2)
                faces=np.loadtxt(fp,dtype=int,ndmin=2)
            if len(faces)!=nf:raise ValueError("incomplete wrap")
            result=mesh(vertices,faces)
            lineage=dict(exact_source_face_prefix=0,new_face_regions="whole_object_wrap",new_face_source_id=None)
    write(dest/"candidate.glb",result,src)
    save(dest/"candidate.json",dict(method=method,normalized_parameters=parameters,lineage=lineage,
                                     seconds=time.monotonic()-start,triangles=len(result.faces),
                                     proposals=[r for r in loops if r["eligible"]]))
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("input",type=Path);p.add_argument("destination",type=Path)
    p.add_argument("method",choices=["patch",*WRAPS,"feature"]);p.add_argument("--probe",type=Path,required=True)
    p.add_argument("--inventory",type=Path)
    a=p.parse_args()
    generate(a.input,a.destination,a.method,a.probe.resolve(),json.loads(a.inventory.read_text()) if a.inventory else None)
