"""Source-only winding evidence, bounded distance grids and an indexed boundary."""
import io
from pathlib import Path
import subprocess
import sys
import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.interpolate import RegularGridInterpolator

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"feature"))
from strategy import native_query, read, write, mesh, save, digest

FIELD = Path("out/v10/field")
SPACING = (.42, .28)
SHAPE_LIMIT = 56


def exchange(mode, header, arrays):
    stream = io.StringIO()
    stream.write(header+"\n")
    for a, fmt in arrays:
        np.savetxt(stream,a,fmt=fmt)
    result = subprocess.run([FIELD,mode],input=stream.getvalue(),text=True,
                            capture_output=True,check=True,timeout=120)
    return result.stdout


def query(m, pts, distance=False):
    header = f"{len(m.vertices)} {len(m.faces)} {len(pts)}"
    raw = exchange("field" if distance else "winding", header,
                   [(m.vertices,"%.17g"),(m.faces,"%d"),(pts,"%.17g")])
    return np.loadtxt(io.StringIO(raw),ndmin=2)


def signs(w):
    # Values near other integers (overlap, reversed winding) remain unknown.
    return np.where(abs(w-1)<=.15,1,np.where(abs(w)<=.15,0,-1))


def admissions(surface, rows):
    if not rows:
        return []
    m=surface.m
    probes=[]
    records=[]
    for row in rows:
        support=sorted(set(row["collar"])-surface.bad-surface.uncertain-surface.thin)
        reasons=set(row["reasons"])-{"ill_conditioned_or_non_graph_collar","collar_normal_spread"}
        topo={"no_single_bounded_cycle","support_not_disk","open_or_nonmanifold_support",
              "nonmanifold_vertex_fan","insufficient_collar","other_region_on_support"}
        boundary_ok=bool(row["boundary"]) and not (set(row["reasons"]) & topo)
        if not boundary_ok:
            reasons.add("unreliable_boundary")
        if len(support)<6:
            reasons.add("insufficient_reliable_support")
        scale_faces=support or row["faces"]
        h=float(np.median(m.edges_unique_length[m.faces_unique_edges[scale_faces]]))
        if not h>0:
            raise ValueError("zero local edge scale")
        if row["normal_min_cosine"] is None or row["normal_min_cosine"]<.82:
            reasons.add("directional_seam_not_supported")
        ids=np.asarray(support,int)
        centers=m.triangles_center[ids]
        normals=m.face_normals[ids]
        samples=np.concatenate([centers+d*h*normals for d in (-.7,-.35,.35,.7)])
        probes.extend(samples)
        records.append(dict(region=row["id"],h=h,support=support,boundary_supported=boundary_ok,
                            reasons=sorted(reasons),targets=len(row["targets"]),samples=len(samples)))
    values=query(m,np.asarray(probes))[:,0] if probes else []
    components={}
    for row in rows:
        comp=row["component"]
        if comp not in components:
            ids=[f for f,k in surface.component.items() if k==comp]
            sub=m.submesh([ids],append=True,repair=False)
            components[comp]=(bool(sub.is_watertight),bool(sub.is_winding_consistent),bool(sub.volume>0))
    start=0
    for row,rec in zip(rows,records):
        n=len(rec["support"])
        w=np.asarray(values[start:start+4*n]).reshape(4,n)
        start+=4*n
        ok=np.all(signs(w)==np.array([[1],[1],[0],[0]]),axis=0)
        rec["winding"]=w.tolist()
        rec["stable_fraction"]=float(np.mean(ok)) if n else 0.
        rec["sign_supported"]=bool(n>=6 and np.all(ok))
        rec["component_closed"],rec["component_oriented"],rec["positive_volume"]=components[row["component"]]
        if not rec["sign_supported"]:
            rec["reasons"].append("unresolved_side_or_scale")
        if not all(components[row["component"]]):
            rec["reasons"].append("unverified_solid_component")
        rec["reasons"]=sorted(set(rec["reasons"]))
    return records


def coordinates(m,row,rec):
    ids=row["boundary"] or list(np.unique(m.faces[row["faces"]]))
    rim=m.vertices[ids]
    origin=rim.mean(axis=0)
    normal=np.asarray(row["collar_normal"],float)
    if normal.shape!=(3,) or np.linalg.norm(normal)<.5:
        raise ValueError("no_stable_frame")
    normal/=np.linalg.norm(normal)
    u=np.cross(np.eye(3)[np.argmin(abs(normal))],normal)
    u/=np.linalg.norm(u)
    axes=np.array([u,np.cross(normal,u),normal])
    return origin,axes,(rim-origin)@axes.T


def grid(m,row,rec,factor):
    origin,axes,rim=coordinates(m,row,rec)
    h=rec["h"]
    step=factor*h
    region=(m.triangles[row["faces"]].reshape(-1,3)-origin)@axes.T
    lower=np.floor(np.minimum(region.min(0),rim.min(0))/step).astype(int)-3
    upper=np.ceil(np.maximum(region.max(0),rim.max(0))/step).astype(int)+3
    lower[2]-=2
    upper[2]+=2
    shape=upper-lower+1
    if max(shape)>SHAPE_LIMIT:
        raise ValueError("grid_budget")
    axis=[np.arange(a,b+1)*step for a,b in zip(lower,upper)]
    local=np.stack(np.meshgrid(*axis,indexing="ij"),axis=-1)
    xyz=(origin+local@axes).reshape(-1,3)
    data=query(m,xyz,True).reshape(*shape,2)
    w,dist=data[...,0],data[...,1]
    cat=signs(w)
    unresolved=(cat<0)&(dist>step*.12)
    # Unknowns are marked; their numeric extension is for visualization only.
    signed=np.clip(dist,0,3*step)*np.where(w>.5,-1.,1.)
    phi=gaussian_filter(signed,sigma=.65,mode="nearest")
    header=" ".join(map(str,shape))
    coords=(origin+local@axes).transpose(2,1,0,3).reshape(-1,3)
    txt=exchange("extract",header,[(coords,"%.17g"),(phi.T.ravel(),"%.17g")])
    first,rest=txt.split("\n",1)
    nv,nf=map(int,first.split())
    numbers=np.fromstring(rest.strip(),sep=" ") if rest.strip() else np.empty(0)
    verts=numbers[:3*nv].reshape(nv,3)
    faces=numbers[3*nv:].reshape(nf,3).astype(int)
    return dict(axis=axis,origin=origin,axes=axes,rim=rim,phi=phi,w=w,dist=dist,invalid=unresolved,
                vertices=verts,faces=faces,step=step,h=h)


def roots(field,xy):
    axis=field["axis"]
    z=axis[2]
    points=np.column_stack([np.repeat(xy,len(z),axis=0),np.tile(z,len(xy))])
    interp=RegularGridInterpolator(axis,field["phi"])
    profile=interp(points).reshape(len(xy),len(z))
    unknown=RegularGridInterpolator(axis,field["invalid"].astype(float))(points).reshape(profile.shape)
    if np.any(unknown>0):
        raise ValueError("unknown_in_extraction_columns")
    result=[]
    for vals in profile:
        changes=np.flatnonzero((vals[:-1]<=0)&(vals[1:]>0))
        if len(changes)!=1 or np.any((vals[:-1]>0)&(vals[1:]<=0)):
            raise ValueError("ambiguous_or_missing_zero_crossing")
        i=changes[0]
        result.append(z[i]-vals[i]*(z[i+1]-z[i])/(vals[i+1]-vals[i]))
    return np.array(result)


def joined(source,row,rec,fields,dest,expected_sha):
    if rec["reasons"] or digest(source)!=expected_sha:
        raise ValueError("inadmissible_or_stale")
    m=read(source)
    field=fields[-1]
    rim=field["rim"]
    uv=rim[:,:2]/rec["h"]
    edges=np.roll(uv,-1,axis=0)-uv
    sq=np.sum(edges*edges,axis=1)
    if np.any(sq<1e-10):
        raise ValueError("projected_rim_collapsed")
    interior=[]
    for x in np.arange(np.ceil(uv[:,0].min()),uv[:,0].max()):
        for y in np.arange(np.ceil(uv[:,1].min()),uv[:,1].max()):
            p=np.array([x,y])
            nearest=uv+np.clip(((p-uv)*edges).sum(1)/sq,0,1)[:,None]*edges
            if np.linalg.norm(nearest-p,axis=1).min()>=.45:
                interior.append(p)
    xy=np.vstack([uv,*interior])
    tris=native_query("cdt",f"{len(uv)} {len(xy)}",[(xy,"%.17g")]).astype(int)
    used=np.unique(tris)
    local=xy[used]*rec["h"]
    a,b=[roots(g,local) for g in fields]
    delta=float(abs(a-b).max()/rec["h"])
    rim_ids=used<len(uv)
    mismatch=float(abs(b[rim_ids]-rim[used[rim_ids],2]).max()/rec["h"])
    if delta>.15 or mismatch>.20:
        raise ValueError("unstable_field_or_boundary")
    indices=dict(enumerate(row["boundary"]))
    vs=m.vertices.tolist()
    for i,(x,y),z in zip(used,local,b):
        if i not in indices:
            indices[i]=len(vs)
            vs.append((field["origin"]+np.array([x,y,z])@field["axes"]).tolist())
    if len(vs)==len(m.vertices):
        raise ValueError("no_interior_field_samples")
    added=[[indices[int(i)] for i in f] for f in tris]
    keep=sorted(set(range(len(m.faces)))-set(row["faces"]))
    origins=dict(faces=keep+[None]*len(added),removed=row["faces"],region=row["id"],
                 boundary=row["boundary"],new_region_faces=list(range(len(keep),len(keep)+len(added))),
                 transition_moved=[],source_sha=expected_sha,mapping_class="new_unmapped")
    dest.mkdir(parents=True,exist_ok=True)
    write(dest/"candidate.glb",mesh(vs,[*m.faces[keep],*added]),source)
    save(dest/"origins.json",origins)
    return dict(resolution_delta_h=delta,boundary_offset_h=mismatch,
                interior_field_vertices=len(vs)-len(m.vertices))
