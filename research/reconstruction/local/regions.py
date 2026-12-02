"""Freeze a repair disk using only source geometry and complete native findings."""
from collections import Counter, defaultdict
from pathlib import Path
import sys
import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mesh_io import mesh

MAX_REGION = 80
MAX_BOUNDARY = 32
NORMAL_COS = .92
FIT_RESIDUAL = .045
MIN_CLEARANCE = .30


def connected(nodes, graph):
    remaining=set(nodes)
    while remaining:
        stack=[min(remaining)]; part=set()
        while stack:
            f=stack.pop()
            if f not in remaining: continue
            remaining.remove(f); part.add(f)
            stack.extend(graph[f] & remaining)
        yield part


class Surface:
    def __init__(self, m, pairs, protection=None, confidence=None):
        self.m=m
        self.pairs=pairs
        self.edge=defaultdict(list)
        self.stars=defaultdict(set)
        self.nbr=[set() for _ in m.faces]
        for f,ids in enumerate(m.faces.tolist()):
            for i,u in enumerate(ids):
                v=ids[(i+1)%3]
                self.edge[tuple(sorted((u,v)))].append((f,u,v))
                self.stars[u].add(f)
        for uses in self.edge.values():
            ids={f for f,_,_ in uses}
            for f in ids: self.nbr[f].update(ids-{f})
        self.component={}
        for k,faces in enumerate(connected(range(len(m.faces)),self.nbr)):
            self.component.update(dict.fromkeys(faces,k))
        self.uncertain={v for a,b,t in pairs if t.startswith("semantic_unknown/") for v in (a,b)}
        self.bad={v for a,b,t in pairs if t.startswith("forbidden/") for v in (a,b)}
        self.thin={f for a,b,*_ in (protection or {}).get("thin_pairs_repaired_original_axis_gap",[]) for f in (a,b)}
        self.classes={i:k for k,ids in (confidence or {}).get("groups",{}).items() for i in ids}

    def neighbors(self, region):
        return set.union(set(),*(self.nbr[f] for f in region))-region

    def inventory(self):
        graph=defaultdict(set)
        for a,b,t in self.pairs:
            if t.startswith("forbidden/") and self.component[a]==self.component[b]:
                graph[a].add(b); graph[b].add(a)
        for f in list(graph): graph[f].update(self.nbr[f] & self.bad)
        clusters=list(connected(graph,graph))
        membership={f:k for k,cluster in enumerate(clusters) for f in cluster}
        pairs=[[] for _ in clusters]
        for a,b,t in self.pairs:
            if t.startswith("forbidden/") and a in membership and membership[a]==membership.get(b):
                pairs[membership[a]].append([a,b,t])
        return [self.describe(cluster,contacts) for cluster,contacts in zip(clusters,pairs)]

    def describe(self, core, targets):
        m=self.m
        # One predetermined vertex ring around both faces of each witness.
        region=set.union(*(self.stars[int(v)] for v in np.unique(m.faces[sorted(core)])))
        collar=self.neighbors(region)
        ids=sorted(region); verts=np.unique(m.faces[ids])
        normals=m.face_normals
        length=float(np.median(m.edges_unique_length)) if not hasattr(self,"length") else self.length
        self.length=length
        reasons=[]
        # Directed edges inherited from removed faces specify patch orientation.
        boundary=[]; sharp=False; touches_open=False; invalid=False
        for u,v in {tuple(sorted((int(a),int(b)))) for f in ids for a,b in zip(m.faces[f],np.roll(m.faces[f],-1))}:
            uses=self.edge[(u,v)]
            if len(uses)==1: touches_open=True
            if len(uses)>2: invalid=True
            inside=[row for row in uses if row[0] in region]
            if len(inside)==1: boundary.append(inside[0][1:])
            if len(uses)==2 and not any(f in core for f,_,_ in uses):
                if normals[uses[0][0]]@normals[uses[1][0]]<.72: sharp=True
        next_v=dict(boundary)
        loop=[]
        if boundary and len(next_v)==len(boundary):
            v=min(next_v)
            while v in next_v and v not in loop:
                loop.append(v);v=next_v[v]
            if len(loop)!=len(boundary) or v!=loop[0]: loop=[]
        if len(ids)>MAX_REGION: reasons.append("region_face_limit")
        if not 3<=len(loop)<=MAX_BOUNDARY: reasons.append("no_single_bounded_cycle")
        # A fold can separate hit triangles by an intact triangle in the
        # same vertex fan. A shared vertex counts only when its whole star is
        # one edge-connected fan. The cut must still be exactly one disk.
        fan_neighbors={f:set() for f in core}
        multi_fan=False
        for v in verts:
            star=self.stars[int(v)]
            fan_graph={f:{g for g in self.nbr[f] & star
                         if v in set(m.faces[f]) & set(m.faces[g]) and
                         len(set(m.faces[f]) & set(m.faces[g]))==2} for f in star}
            fans=list(connected(star,fan_graph))
            if len(fans)!=1:multi_fan=True
            for fan in fans:
                hit=fan & core
                for f in hit: fan_neighbors[f].update(hit-{f})
        sheets=len(list(connected(core,fan_neighbors)))
        if sheets!=1: reasons.append("multiple_contact_sheets")
        if multi_fan: reasons.append("nonmanifold_vertex_fan")
        if touches_open or invalid: reasons.append("open_or_nonmanifold_support")
        edge_count=(3*len(ids)+len(boundary))//2
        if len(verts)-edge_count+len(ids)!=1: reasons.append("support_not_disk")
        if sharp: reasons.append("protected_crease")
        if (region|collar)&self.uncertain: reasons.append("ambiguous_neighbor_contact")
        if (region|collar)&self.thin: reasons.append("known_thin_wall")
        if ((region|collar)&self.bad)-core: reasons.append("other_region_on_support")
        if any(self.classes.get(f)=="protected_feature" for f in region): reasons.append("source_feature_map")
        if len(collar)<6: reasons.append("insufficient_collar")
        row=dict(id="R"+str(min(core)),core=sorted(core),faces=ids,boundary=loop,collar=sorted(collar),
                 targets=targets,component=self.component[min(core)],area=float(m.area_faces[ids].sum()),
                 span=float(np.linalg.norm(np.ptp(m.vertices[verts],axis=0))),types=dict(Counter(t for a,b,t in targets)),
                 edge_connected_hit_islands=len(list(connected(core,self.nbr))),local_topological_sheets=sheets,sharp_edge=sharp,
                 thin_map_faces=len((region|collar)&self.thin),source_classes=dict(Counter(self.classes.get(f,"unavailable") for f in ids)),
                 reasons=reasons,clearance_sample=None,opposing_wall_sample=None,normal_min_cosine=None,
                 collar_normal=None,fit=None)
        if collar:
            normal=np.mean(normals[sorted(collar)],axis=0)
            normal/=max(np.linalg.norm(normal),1e-30)
            row["collar_normal"]=normal.tolist()
            row["normal_min_cosine"]=float(np.min(normals[sorted(collar)]@normal))
            if row["normal_min_cosine"]<NORMAL_COS: reasons.append("collar_normal_spread")
        # Measure nearby nonlocal sheets at deterministic sample points. A null
        # distance is censored by the search radius, never proof of empty space.
        excluded=region|collar|self.neighbors(collar)
        radius=length*.8
        row["clearance_search_radius"]=radius
        for f in np.asarray(ids)[np.linspace(0,len(ids)-1,min(7,len(ids)),dtype=int)]:
            pt=m.triangles_center[f]
            nearby=sorted(set(m.triangles_tree.intersection(np.r_[pt-radius,pt+radius]))-excluded)
            if not nearby: continue
            coords=trimesh.triangles.closest_point(m.triangles[nearby],np.repeat(pt[None,:],len(nearby),axis=0))
            dist=np.linalg.norm(coords-pt,axis=1)
            for field,mask in [("clearance_sample",dist<=radius),
                               ("opposing_wall_sample",(dist<=radius)&((normals[nearby]@normals[f])<-.7))]:
                if np.any(mask):
                    val=float(np.min(dist[mask]))
                    row[field]=val if row[field] is None else min(row[field],val)
        if row["clearance_sample"] is not None and row["clearance_sample"]<MIN_CLEARANCE*length:
            reasons.append("nearby_nonlocal_surface")
        if not reasons:
            fit=fit_collar(m,region,collar,loop)
            if fit is None: reasons.append("ill_conditioned_or_non_graph_collar")
            else: row["fit"]=fit
        return row


def terms(xy):
    x,y=xy.T
    return np.column_stack([np.ones(len(x)),x,y,x*x,x*y,y*y])


def fit_collar(m,region,collar,loop):
    points=m.vertices[np.unique(m.faces[sorted(collar)])]
    origin=m.vertices[loop].mean(axis=0)
    scale=np.linalg.norm(np.ptp(points,axis=0))
    if scale<=0:return None
    _,_,axes=np.linalg.svd((points-origin)/scale,full_matrices=False)
    if np.dot(axes[2],m.face_normals[sorted(collar)].sum(axis=0))<0: axes[2]*=-1
    local=(points-origin)@axes.T/scale
    coeff,_,rank,singular=np.linalg.lstsq(terms(local[:,:2]),local[:,2],rcond=None)
    residual=float(np.max(np.abs(terms(local[:,:2])@coeff-local[:,2])))
    if rank!=6 or singular[0]/singular[-1]>1e4 or residual>FIT_RESIDUAL:return None
    return dict(origin=origin.tolist(),axes=axes.tolist(),scale=float(scale),
                coefficients=coeff.tolist(),max_residual_relative=residual)


def reconstruct(m,region,probe,tmp):
    import subprocess
    if region["reasons"] or not region["fit"]:raise ValueError("region not admissible")
    loop=np.array(region["boundary"])
    fit=region["fit"];axes=np.array(fit["axes"]);origin=np.array(fit["origin"]);scale=fit["scale"]
    xy=((m.vertices[loop]-origin)@axes.T/scale)[:,:2]
    inp=tmp/"polygon.txt";out=tmp/"triangles.txt"
    np.savetxt(inp,np.column_stack([xy,np.zeros(len(xy))]),header=f"{len(xy)} 0",comments="")
    subprocess.run([probe,"patch",inp,out],check=True,capture_output=True,timeout=20)
    local=np.loadtxt(out,dtype=int,ndmin=2)
    triangles=loop[local]
    keep=sorted(set(range(len(m.faces)))-set(region["faces"]))
    added=[];vs=m.vertices.tolist()
    for i,(a,b,c) in enumerate(triangles):
        center=xy[local[i]].mean(axis=0)
        z=float((terms(center[None,:])@fit["coefficients"])[0])
        idx=len(vs);vs.append((origin+scale*(np.r_[center,z]@axes)).tolist())
        added.extend([[a,b,idx],[b,c,idx],[c,a,idx]])
    return mesh(vs,[*m.faces[keep],*added]), dict(faces=keep+[None]*len(added),
        removed=region["faces"],region=region["id"],boundary=region["boundary"],
        new_region_faces=list(range(len(keep),len(keep)+len(added))),transition_moved=[])
