"""Evaluate the decoded crease and exhaustive near-field triangle distances."""
from collections import defaultdict
import numpy as np
from strategy import angle,native_query


def distribution(values):
    return dict(zip(("min","p05","p50","p95","max"),map(float,np.quantile(values,[0,.05,.5,.95,1]))))


def triangle_quality(m,ids,h):
    tri=m.triangles[ids];edges=np.roll(tri,-1,axis=1)-tri
    lengths=np.linalg.norm(edges,axis=2);area=m.area_faces[ids]
    smallest=np.degrees(np.arctan2(np.linalg.norm(np.cross(edges,-np.roll(edges,1,axis=1)),axis=2),
                                   np.sum(edges*(-np.roll(edges,1,axis=1)),axis=2))).min(axis=1)
    aspect=lengths.max(axis=1)**2/np.maximum(2*area,1.e-30)
    return dict(min_angle=distribution(smallest),aspect=distribution(aspect),area=distribution(area),
                edges=distribution(lengths.ravel()),degenerate=int((area==0).sum()),
                near_degenerate=int(((area>0)&((area<1e-8*h*h)|(smallest<.1))).sum()))


def near_field(m,ids,outside,h):
    # outside maps candidate IDs to immutable source face IDs. All affected
    # triangle AABBs are searched, including faces away from sampled centers.
    rows=[];keys=[];mins={};wall={};radius=.8*h
    for f in ids:
        tri=m.triangles[f];vertices=set(m.faces[f])
        bounds=np.r_[tri.min(axis=0)-radius,tri.max(axis=0)+radius]
        for g in m.triangles_tree.intersection(bounds):
            if g not in outside or vertices.intersection(m.faces[g]):continue
            rows.append(np.r_[tri.ravel(),m.triangles[g].ravel()])
            keys.append((outside[g],float(m.face_normals[f]@m.face_normals[g])<-.7))
    if rows:
        distances=native_query("distance",str(len(rows)),[(rows,"%.17g")]).ravel()
        for (g,opposite),d in zip(keys,distances):
            if d<=radius:
                mins[g]=min(mins.get(g,radius),float(d))
                if opposite:wall[g]=min(wall.get(g,radius),float(d))
    return mins,wall,len(rows)


def clearance(before,after,row,origins,h):
    cut=set(row["faces"])
    kept={i:i for i in range(len(before.faces)) if i not in cut}
    old,old_wall,n=near_field(before,row["faces"],kept,h)
    outside={i:g for i,g in enumerate(origins["faces"]) if g is not None}
    new,new_wall,k=near_field(after,origins["new_region_faces"],outside,h)
    # Local surface neighbors can acquire new non-incident triangles during
    # retriangulation. Clearance constraints concern opposite sheets or parts.
    from scipy.sparse.csgraph import connected_components
    from scipy.sparse import coo_matrix
    adj=before.face_adjacency
    _,comp=connected_components(coo_matrix((np.ones(len(adj)),(adj[:,0],adj[:,1])),shape=(len(before.faces),)*2),directed=False)
    component=comp[row["faces"][0]]
    def nearby_sheets(all_faces,walls):
        return {**walls,**{g:d for g,d in all_faces.items() if comp[g]!=component}}
    a=nearby_sheets(old,old_wall);b=nearby_sheets(new,new_wall)
    lost=[g for g,d in b.items() if d<min(.30*h,a.get(g,.8*h))-.015*h or d<a.get(g,.8*h)-.06*h]
    return dict(radius=.8*h,before_triangle_pairs=n,after_triangle_pairs=k,sheet_faces_before=len(a),
                sheet_faces_after=len(b),before_min=min(a.values(),default=None),after_min=min(b.values(),default=None),
                reduced_source_faces=lost,passed=not lost)


def crease_metrics(m,origins,e,truth=None,labels=None):
    h=e["edge_scale"];spine=origins["spine"];pts=m.vertices[spine];v=np.diff(pts,axis=0)
    length=np.linalg.norm(v,axis=1);t=np.asarray(e["line"]["direction"])
    normals=np.asarray([p["n"] for p in e["planes"]])
    ids=np.array(origins["new_region_faces"]);sides=np.array(origins["sides"])
    side_err=[distribution([angle(n,u) for u in m.face_normals[ids[sides==i]]]) for i,n in enumerate(normals)]
    incidence=defaultdict(list)
    for f,side in zip(ids,sides):
        for a,b in zip(m.faces[f],np.roll(m.faces[f],-1)):
            incidence[tuple(sorted((a,b)))].append((int(f),int(side),int(a),int(b)))
    signed=[];junctions=[];inc_ok=True
    all_verts=np.unique(m.faces)
    for j,(a,b) in enumerate(zip(spine,spine[1:])):
        pair=sorted(incidence[tuple(sorted((a,b)))],key=lambda k:k[1])
        if len(pair)!=2 or [x[1:] for x in pair]!=[(0,b,a),(1,a,b)] or length[j]<=0:
            inc_ok=False;continue
        n1,n2=m.face_normals[[pair[0][0],pair[1][0]]]
        direction=v[j]/length[j]
        signed.append(float(np.degrees(np.arctan2(direction@np.cross(n1,n2),n1@n2))))
        off=m.vertices[all_verts]-pts[j];par=off@direction
        inside=(par>1e-6*h)&(par<length[j]-1e-6*h)
        junctions.extend(all_verts[inside&(np.linalg.norm(np.cross(off,direction),axis=1)<1e-6*h)].tolist())
    sampled=np.vstack([a+np.linspace(0,1,33)[:,None]*d for a,d in zip(pts,v)])
    dev=np.linalg.norm(np.cross(sampled-e["line"]["point"],t),axis=1)
    result=dict(side_normal_errors=side_err,signed_turns=signed,expected_turn=e["signed_turn"],
                length=float(length.sum()),direction_error=max(angle(d/l,t) for d,l in zip(v,length)) if min(length)>0 else 180.,
                fitted_line_distance=distribution(dev),incidence_ok=inc_ok,t_junction_vertices=junctions)
    violations=[]
    if not inc_ok or junctions:violations.append("crease_incidence")
    if not signed or max(abs(a-e["signed_turn"]) for a in signed)>5:violations.append("signed_dihedral")
    if any(a["max"]>8 for a in side_err):violations.append("side_normals")
    if dev.max()>.04*h or result["direction_error"]>3:violations.append("line_not_supported")
    if truth is not None and labels["line"] is not None:
        line=np.array(labels["line"]);axis=line[1]-line[0];axis/=np.linalg.norm(axis)
        ends=truth.vertices[e["repair_anchors"]];expected_length=abs((ends[1]-ends[0])@axis)
        ground_dist=np.linalg.norm(np.cross(sampled-line[0],axis),axis=1)
        truth_norm=np.array(labels["normals"])
        perm=[np.argmax(truth_norm@n) for n in normals]
        errs=[distribution([angle(truth_norm[perm[i]],n) for n in m.face_normals[ids[sides==i]]]) for i in range(2)]
        delta=max(abs(x-labels["directed_bend_degrees"]) for x in signed) if signed else 180.
        direction=min(angle(t,axis),angle(t,-axis))
        result["oracle"]=dict(line_distance=distribution(ground_dist),direction_error=direction,
            expected_signed_turn=labels["directed_bend_degrees"],signed_error=delta,side_normals=errs,
            expected_length=float(expected_length),length_error=float(abs(expected_length-length.sum())))
        if (len(set(perm))!=2 or ground_dist.max()>.03*h or direction>2 or delta>4 or
            max(x["max"] for x in errs)>6 or abs(expected_length-length.sum())>.04*h):violations.append("oracle_crease")
    return result,violations
