"""Evaluator-only metrics. Candidate generation completes before oracle files are opened."""
import json
import subprocess
import numpy as np
import trimesh
from PIL import Image, ImageDraw
from mesh_io import read


LIMITS = dict(intact_p95=.003, intact_sample_max=.012, patch_p95=.015, reverse_p95=.012,
              normals_p95_deg=15, min_iou=.985, volume_relative=.04, probe_depth=.004)


def native(cli, command, *paths):
    p=subprocess.run([cli,command,*paths],capture_output=True,text=True,timeout=100)
    if p.returncode not in (0,4):
        raise RuntimeError(p.stderr or p.stdout[:200])
    return json.loads(p.stdout)


def scan(cli,*paths):
    r=native(cli,"intersections",*paths)["candidate" if len(paths)==2 else "original"]
    return {k:r[k] for k in ("complete","status","confirmed","semantic_unknown","numerically_ambiguous",
            "new_forbidden","unmatched_forbidden","new_uncertain","remaining_source_forbidden","stop_reason","total_ms")}


def topology(cli,path):
    a=native(cli,"inspect",path)["analysis"][0]
    return {k:a[k] for k in ("triangles","boundary_edges","nonmanifold_edges","winding_conflicts","bow_tie_vertices",
                              "coincident_faces","degenerate_faces","edge_components","vertex_components")}


def samples(m,ids,n):
    if not len(ids):return None
    rng=np.random.default_rng(735713)
    area=m.area_faces[ids]
    idx=rng.choice(ids,n,replace=True,p=area/area.sum())
    uv=rng.random((n,2));uv[uv.sum(axis=1)>1]=1-uv[uv.sum(axis=1)>1]
    bary=np.column_stack([1-uv.sum(axis=1),uv])
    return np.einsum("ijk,ij->ik",m.triangles[idx],bary),m.face_normals[idx]


def distances(source,target,ids,diagonal,n=640):
    selection=samples(source,ids,n)
    if selection is None:return None
    pts,normals=selection
    results=[trimesh.proximity.closest_point(target,pts[i:i+32]) for i in range(0,len(pts),32)]
    q,d,faces=[np.concatenate(items) for items in zip(*results)]
    angles=np.degrees(np.arccos(np.clip(np.sum(normals*target.face_normals[faces],axis=1),-1.,1.)))
    bary=trimesh.triangles.points_to_barycentric(target.triangles[faces[:1]],q[:1])[0]
    return dict(p95=float(np.quantile(d,.95)/diagonal),sample_max=float(d.max()/diagonal),
                normal_p95=float(np.quantile(angles,.95)),samples=n,
                example_correspondence=dict(query=pts[0].tolist(),nearest_point=q[0].tolist(),near_face=int(faces[0]),
                                           barycentric=bary.tolist(),distance=float(d[0]),exact_origin=False))


def mask(m,truth,axis,res=144):
    w=np.asarray(axis,float);w/=np.linalg.norm(w)
    up=np.eye(3)[np.argmin(np.abs(w))];u=np.cross(w,up);u/=np.linalg.norm(u);v=np.cross(w,u)
    basis=np.array([u,v]).T
    limits=truth.vertices@basis
    mid=(limits.min(0)+limits.max(0))*.5
    pts=((m.vertices@basis-mid)*(res*.82/truth.scale)+res*.5).round().astype(int)
    im=Image.new("1",(res,res));draw=ImageDraw.Draw(im)
    for f in m.faces:
        draw.polygon(tuple(pts[f].ravel().tolist()),fill=1)
    return np.asarray(im)


def segment(m,probe):
    a,b=np.asarray(probe["start"]),np.asarray(probe["end"]);d=b-a
    length=np.linalg.norm(d);u=d/length
    pts,_,_=m.ray.intersects_location([a],[u])
    hits=np.sort((np.asarray(pts).reshape(-1,3)-a)@u)
    return (hits[(hits>1e-7*length)&(hits<length)]/length).round(7).tolist()


def evaluate(src,truth_path,labels,out,cli):
    truth,bad,m=[read(p) for p in (truth_path,src,out)]
    diag=truth.scale;old=topology(cli,src);new=topology(cli,out)
    inventory=scan(cli,src,out)
    intact=distances(truth,m,labels["intact_gt_faces"],diag)
    patch=distances(truth,m,labels["repair_gt_faces"],diag)
    before=distances(truth,bad,labels["repair_gt_faces"],diag)
    reverse=distances(m,truth,np.arange(len(m.faces)),diag)
    probes=[]
    for p in labels["segments"]:
        expected,got=segment(truth,p),segment(m,p)
        depths=np.linalg.norm(np.array(p["end"])-p["start"])/diag
        ok=len(got)==len(expected) and all(abs(a-b)*depths<=LIMITS["probe_depth"] for a,b in zip(expected,got))
        probes.append(dict(name=p["name"],expected=expected,actual=got,passed=bool(ok)))
    ious=[]
    for view in [(1,0,0),(0,1,0),(0,0,1),(1,2,3),(-2,3,1)]:
        a,b=mask(m,truth,view),mask(truth,truth,view)
        ious.append(float(np.count_nonzero(a&b)/max(1,np.count_nonzero(a|b))))
    volume=(abs(m.volume/truth.volume-1) if truth.is_volume and m.is_volume else None)
    flags=[]
    def gate(condition,reason):
        if not condition:flags.append(reason)
    gate(inventory["complete"] and inventory["status"]=="passed" and not inventory["confirmed"]
         and not inventory["semantic_unknown"],"intersection_or_residual")
    gate(new["edge_components"]==labels["expected_components"] and m.euler_number==labels["expected_euler"]
         and m.is_watertight==labels["expected_closed"],"topology")
    gate(not any(new[k] for k in ("nonmanifold_edges","bow_tie_vertices","degenerate_faces","winding_conflicts","coincident_faces")),"surface_invalid")
    if intact:
        gate(intact["p95"]<=LIMITS["intact_p95"] and intact["sample_max"]<=LIMITS["intact_sample_max"]
             and intact["normal_p95"]<=LIMITS["normals_p95_deg"],"reliable_surface")
    if patch:gate(patch["p95"]<=LIMITS["patch_p95"] and patch["normal_p95"]<=LIMITS["normals_p95_deg"],"repair_region")
    gate(reverse["p95"]<=LIMITS["reverse_p95"] and reverse["normal_p95"]<=LIMITS["normals_p95_deg"],"candidate_to_truth")
    gate(all(p["passed"] for p in probes),"semantic_probe")
    gate(min(ious)>=LIMITS["min_iou"],"silhouette")
    if labels["expected_closed"]:gate(volume is not None and volume<=LIMITS["volume_relative"],"volume")
    if labels["defect"]!="none":
        improved=(old["triangles"]!=new["triangles"] or not np.array_equal(m.vertices,bad.vertices))
        gate(improved,"damage_unresolved")
    return dict(verdict="rejected" if flags else "passed",violations=flags,old=old,new=new,
                intersection=inventory,intact=intact,patch=patch,damaged_patch=before,reverse=reverse,
                silhouette_iou=ious,probes=probes,euler=int(m.euler_number),volume_error=volume)
