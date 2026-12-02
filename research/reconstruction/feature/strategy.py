"""Two-sided reconstruction from observed, connected support outside a frozen disk."""
import io
from collections import Counter,defaultdict
from pathlib import Path
import subprocess
import sys
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"local"))
from experiment import Surface,read,read_json,digest,command
from regions import fit_collar
from mesh_io import mesh,save,write

FEATURE_REASONS={"protected_crease","source_feature_map","collar_normal_spread","ill_conditioned_or_non_graph_collar"}
GEOMETRY=Path("out/v9/geometry")
PATCH=Path("out/v7/reconstruction_probe")


def angle(a,b):
    return float(np.degrees(np.arccos(np.clip(np.dot(a,b),-1.,1.))))


def native_query(mode,header,arrays):
    stream=io.StringIO()
    stream.write(header+"\n")
    for array,fmt in arrays:np.savetxt(stream,array,fmt=fmt)
    p=subprocess.run([GEOMETRY,mode],input=stream.getvalue(),text=True,capture_output=True,timeout=45)
    if p.returncode:raise ValueError(p.stderr.strip() or "CGAL rejected geometry")
    return np.loadtxt(io.StringIO(p.stdout),ndmin=2)


def fit(points,normals):
    # Iteratively reweighted total least squares. Maximum residual is checked
    # for ALL points afterwards so the robust fit cannot silently drop a side.
    weights=np.ones(len(points))
    for _ in range(3):
        center=np.average(points,axis=0,weights=weights)
        _,s,v=np.linalg.svd((points-center)*np.sqrt(weights[:,None]),full_matrices=False)
        n=v[-1]
        if np.dot(n,normals.sum(axis=0))<0:n=-n
        residual=np.abs((points-center)@n)
        cutoff=max(1e-12,2.5*np.median(residual))
        weights=np.minimum(1,cutoff/np.maximum(residual,1e-30))
    return n,center,s,residual


def plane_report(m,ids):
    verts=np.unique(m.faces[ids])
    pts=m.vertices[verts];normals=m.face_normals[ids]
    n,c,s,errors=fit(pts,normals)
    alt,ac,_,_=fit(pts[np.arange(len(pts))%3!=1],normals)
    return dict(faces=list(map(int,ids)),vertices=len(pts),area=float(m.area_faces[ids].sum()),
                n=n.tolist(),center=c.tolist(),d=float(-n@c),normal_max_deg=max(angle(n,v) for v in normals),
                p95_residual=float(np.quantile(errors,.95)),max_residual=float(errors.max()),
                condition=float(s[0]/max(s[1],1e-30)),span=np.ptp(pts,axis=0).tolist(),
                stability_deg=angle(n,alt),stability_offset=float(abs((c-ac)@alt)))


def support_evidence(surface,row):
    m=surface.m;cut=set(row["faces"]);collar=set(row["collar"])
    # Add observations only. These rings never enlarge the excision mask.
    band=collar.copy()
    for _ in range(2):band|=surface.neighbors(band)-cut
    band-=surface.bad|surface.uncertain|surface.thin
    ids=sorted(band)
    d=dict(reasons=sorted(set(row["reasons"])-FEATURE_REASONS),support=ids,planes=[],
           observed_edges=[],anchors=[],side_arcs=[],line=None,region=row["id"],
           input_normal_samples=m.face_normals[ids].tolist())
    if len(ids)<8 or not row["boundary"]:
        d["reasons"].append("insufficient_disk_or_support");return d
    length=float(np.median(m.edges_unique_length));d["edge_scale"]=length
    fi=m.faces[ids];verts,indices=np.unique(fi,return_inverse=True)
    try:
        groups=native_query("segment",f"{len(verts)} {len(ids)} 30 {length*.035}",
                            [(m.vertices[verts],"%.17g"),(indices.reshape(-1,3),"%d")]).astype(int)
    except ValueError as err:
        d["reasons"].append("invalid_support_mesh");d["detail"]=str(err);return d
    labels=groups[:,0]; grow=groups[:,1]
    d["sharp_segmentation"]=labels.tolist();d["plane_growing"]=grow.tolist()
    d["smooth_fit"]=fit_collar(m,cut,band,row["boundary"])
    for group in sorted(set(labels)):
        side=np.asarray(ids)[labels==group]
        if len(side)>=3:d["planes"].append(plane_report(m,side))
    if len(set(labels))!=2 or len(d["planes"])!=2:
        d["reasons"].append("sharp_segmentation_not_two");return d
    membership={f:i for i,p in enumerate(d["planes"]) for f in p["faces"]}
    actual=[]
    for group,p in zip(sorted(set(labels)),d["planes"]):
        gs=grow[labels==group];counts=Counter(int(x) for x in gs if x>=0)
        chosen=max(counts,key=counts.get) if counts else -1;actual.append(chosen)
        if chosen<0 or counts[chosen]/len(gs)<.90:d["reasons"].append("plane_growing_inconsistent")
        if (len(p["faces"])<5 or p["vertices"]<6 or p["condition"]>12 or p["max_residual"]>.035*length or
            p["normal_max_deg"]>8 or p["stability_deg"]>2 or p["stability_offset"]>.015*length):
            d["reasons"].append("unstable_or_nonplanar_side")
    if actual[0]==actual[1]:d["reasons"].append("plane_growing_same_side")
    n1,n2=[np.array(p["n"]) for p in d["planes"]]
    t=np.cross(n1,n2);mag=np.linalg.norm(t);bend=angle(n1,n2);d["normal_turn_deg"]=bend
    if not 32<=bend<=140:d["reasons"].append("unsupported_dihedral");return d
    t/=mag
    origin=m.vertices[row["boundary"]].mean(axis=0)
    N=np.array([n1,n2])
    q=origin+np.linalg.lstsq(N,np.array([np.dot(n,np.array(p["center"])-origin) for n,p in zip(N,d["planes"])]),rcond=None)[0]
    line_dist=lambda v:np.linalg.norm(np.cross(m.vertices[v]-q,t),axis=-1)
    loop=row["boundary"];owners=[]
    for u,v in zip(loop,loop[1:]+loop[:1]):
        faces=[f for f,_,_ in surface.edge[tuple(sorted((u,v)))] if f not in cut]
        if len(faces)!=1 or faces[0] not in membership:
            d["reasons"].append("unassigned_rim");return d
        owners.append(membership[faces[0]])
    transitions=[i for i in range(len(loop)) if owners[i-1]!=owners[i]]
    if len(transitions)!=2:d["reasons"].append("rim_not_two_unique_arcs");return d
    i,j=transitions
    arcs=[loop[i:j+1],loop[j:]+loop[:i+1]]
    if owners[i]==1:arcs.reverse()
    d["side_arcs"]=arcs;anchors=[arcs[0][0],arcs[0][-1]];d["anchors"]=anchors
    edges=[]
    for f in ids:
        for g in surface.nbr[f]:
            if g>f and g in membership and membership[f]!=membership[g]:
                edge=sorted(set(m.faces[f])&set(m.faces[g]))
                if len(edge)==2:edges.append(list(map(int,edge)))
    d["observed_edges"]=edges
    adj=defaultdict(set)
    for u,v in edges:adj[u].add(v);adj[v].add(u)
    if not edges or any(len(v)>2 for v in adj.values()) or any(len(adj[a])!=1 for a in anchors):
        d["reasons"].append("missing_or_branched_extensions");return d
    coords=(m.vertices[anchors]-q)@t
    if coords[0]>coords[1]:t=-t;coords=-coords
    d["line"]=dict(point=q.tolist(),direction=t.tolist(),length=float(coords[1]-coords[0]),
                   observed_max_distance=float(line_dist(list(adj)).max()))
    if line_dist(list(adj)).max()>.04*length or line_dist(anchors).max()>.035*length:
        d["reasons"].append("off_line_observation")
    reached=set()
    for side,a in enumerate(anchors):
        seen=set();stack=[a]
        while stack:
            u=stack.pop()
            if u in seen:continue
            seen.add(u);stack.extend(adj[u]-seen)
        vals=(m.vertices[sorted(seen)]-m.vertices[a])@t*(1 if side else -1)
        if reached&seen or vals.max()<.65*length or vals.min()<-.035*length:d["reasons"].append("no_outward_continuation")
        reached|=seen
    if reached!=set(adj) or coords[1]-coords[0]>10*length:d["reasons"].append("unsupported_line_extent")
    # Retain reliable interior crease edges and every observed feature vertex.
    keep=set()
    core=set(row["core"])
    for f in cut-core:
        for g in surface.nbr[f]-core:
            if m.face_normals[f]@m.face_normals[g]<np.cos(np.deg2rad(30)):
                edge=sorted(set(m.faces[f])&set(m.faces[g]))
                if line_dist(edge).max()>.04*length:d["reasons"].append("unexplained_protected_edge")
                else:keep.update(map(int,edge))
        if surface.classes.get(f)=="protected_feature" and line_dist(m.faces[f]).min()>.04*length:
            d["reasons"].append("unexplained_feature_face")
    # A sound crease may run along the rim for part of the interval.
    # Preserve that boundary chain; only its common interior span is stitched.
    all_chain=set(keep)|set(anchors)
    trimmed=[]
    for arc in arcs:
        near=line_dist(arc)<=.035*length
        off=np.flatnonzero(~near)
        if not len(off) or np.any(near[off[0]:off[-1]+1]):
            d["reasons"].append("rim_recrosses_spine");return d
        trimmed.append(arc[off[0]-1:off[-1]+2])
        all_chain.update(v for v,is_near in zip(arc,near) if is_near)
    along=lambda v:float((m.vertices[v]-q)@t)
    ordered=sorted([v for v in all_chain if coords[0]-1e-7*length<=along(v)<=coords[1]+1e-7*length],key=along)
    bounds=[sorted([along(arc[0]),along(arc[-1])]) for arc in trimmed]
    lo=max(x[0] for x in bounds);hi=min(x[1] for x in bounds)
    spine=[v for v in ordered if lo-1e-7*length<=along(v)<=hi+1e-7*length]
    if len(spine)<2 or hi-lo<.5*length:
        d["reasons"].append("no_shared_interior_span");return d
    polys=[]
    for arc,(low,high) in zip(trimmed,bounds):
        mid=[v for v in ordered if low+1e-7*length<along(v)<high-1e-7*length]
        polys.append(arc+(mid[::-1] if along(arc[0])<along(arc[-1]) else mid))
    d["spine"]=spine;d["polygons"]=polys;d["repair_anchors"]=[spine[0],spine[-1]]
    d["signed_turn"]=float(np.degrees(np.arctan2(t@np.cross(n1,n2),n1@n2)))
    d["reasons"]=sorted(set(d["reasons"]))
    return d


def candidate(source,row,e,dest,source_sha):
    if e["reasons"] or digest(source)!=source_sha:raise ValueError("inadmissible or stale reference")
    m=read(source);dest.mkdir(parents=True,exist_ok=True)
    keep=sorted(set(range(len(m.faces)))-set(row["faces"]))
    added=[];side_ids=[];spine=e["spine"]
    vertices=m.vertices.tolist()
    for side,boundary in enumerate(e["polygons"]):
        n=np.array(e["planes"][side]["n"])
        t=np.array(e["line"]["direction"]);perp=np.cross(n,t)
        q=np.array(e["line"]["point"])
        basis=np.array([t,perp])
        h=e["edge_scale"]
        uv=(m.vertices[boundary]-q)@basis.T/h
        for i,v in enumerate(boundary):
            if v in spine:uv[i,1]=0
        uv=np.round(uv,9)
        # A bounded interior grid supplies a local target size without
        # subdividing every triangle. CGAL discards points outside the disk.
        proposed=[]
        edges=np.roll(uv,-1,axis=0)-uv
        denom=np.einsum("ij,ij->i",edges,edges)
        if np.any(denom<1e-14):raise ValueError("collapsed planar edge")
        for x in np.arange(np.ceil(uv[:,0].min()),uv[:,0].max(),1.):
            for y in np.arange(np.ceil(uv[:,1].min()),uv[:,1].max(),1.):
                pt=np.array([x,y])
                u=np.clip(np.sum((pt-uv)*edges,axis=1)/denom,0,1)
                if np.min(np.linalg.norm(pt-uv-u[:,None]*edges,axis=1))>=.5:proposed.append(pt)
        xy=np.vstack([uv,*proposed])
        faces=native_query("cdt",f"{len(uv)} {len(xy)}",[(xy,"%.17g")]).astype(int)
        index=dict(enumerate(boundary))
        for k in np.unique(faces):
            if int(k) not in index:
                index[int(k)]=len(vertices);vertices.append((q+h*xy[k]@basis).tolist())
        added.extend([[index[int(v)] for v in f] for f in faces])
        side_ids.extend([side]*len(faces))
    result=mesh(vertices,np.vstack([m.faces[keep],added]))
    origins=dict(faces=keep+[None]*len(added),region=row["id"],removed=row["faces"],boundary=row["boundary"],
                 new_region_faces=list(range(len(keep),len(result.faces))),sides=side_ids,spine=spine,
                 transition_moved=[],source_sha=source_sha)
    write(dest/"candidate.glb",result,source);save(dest/"origins.json",origins)
    return origins
