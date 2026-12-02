"""Manufacture damaged inputs and evaluator-only truth in separate directories."""
import argparse
from pathlib import Path
import numpy as np
import trimesh as tm
from mesh_io import mesh, write, save


def voxel_surface(cells):
    verts, ids, faces = [], {}, []
    for cell in sorted(cells):
        for axis in range(3):
            for sign in (-1,1):
                neighbor=list(cell)
                neighbor[axis]+=sign
                if tuple(neighbor) in cells:
                    continue
                quad=[]
                for u,v in [(0,0),(1,0),(1,1),(0,1)]:
                    pt=list(cell)
                    pt[axis]+=int(sign>0)
                    pt[(axis+1)%3]+=u
                    pt[(axis+2)%3]+=v
                    pt=tuple(pt)
                    if pt not in ids:
                        ids[pt]=len(verts)
                        verts.append(pt)
                    quad.append(ids[pt])
                if sign<0:
                    quad.reverse()
                a,b,c,d=quad
                faces.extend([(a,b,c),(a,c,d)])
    return mesh(verts,faces)


def generate(kind, validation):
    n=6+int(validation)
    sphere=tm.creation.icosphere(subdivisions=2+int(validation))
    defect="none"
    probes=[]
    changed=[]
    faces=None
    if kind.startswith("sphere"):
        gt=sphere
        centers=gt.triangles_center
        axis=np.array([.6,.2,.77]) if validation else np.array([0.,0.,1.])
        h=centers@axis
        changed=[int(h.argmax())] if kind in ("sphere_face","sphere_aperture") else list(np.flatnonzero(h>.89))
        if kind=="sphere_aperture":
            # Deliberately identical observation, opposite ground-truth intent.
            direction=centers[changed[0]]
            probes=[("authored_aperture",direction*1.4,direction*.6)]
            gt=mesh(gt.vertices,np.delete(gt.faces,changed,axis=0))
            changed=[]
    elif kind in ("cube_face","cube_corner"):
        gt=voxel_surface({(i,j,k) for i in range(n) for j in range(n) for k in range(n)})
        c=gt.triangles_center
        mask=(c[:,2]==n)&(np.abs(c[:,0]-n/2)<1)&(np.abs(c[:,1]-n/2)<1)
        if kind=="cube_corner":
            mask=(c.min(axis=1)>n-1)
        changed=list(np.flatnonzero(mask))
    elif kind in ("cylinder","bowl","channel"):
        profile={"cylinder":[(0,0),(1,0),(1,.35),(1,.7),(1,1.05),(1,1.4),(0,1.4)],
                 "bowl":[(0,0),(.6,0),(.72,.32),(.88,.65),(1,1),(.9,1),(.78,.65),(.62,.32),(.52,.12),(0,.12)],
                 "channel":[(.13,0),(1,0),(1,.4),(1,.8),(.13,.8),(.13,0)]}[kind]
        gt=tm.creation.revolve(profile,sections=24+8*int(validation))
        c=gt.triangles_center
        if kind=="channel":
            probes=[("channel",(0,0,-.4),(0,0,1.4))]
        else:
            mask=(np.abs(np.arctan2(c[:,1],c[:,0])-.24*validation)<.36)&(c[:,2]>.36)&(c[:,2]<.69)
            if kind=="bowl":
                mask &= (np.linalg.norm(c[:,:2],axis=1)>.72+(c[:,2]-.32)*.43)
                probes=[("cavity",(0,0,1.4),(0,0,.22)),("wall_bottom",(0,0,.22),(0,0,-.2))]
            changed=list(np.flatnonzero(mask))
    elif kind=="mug":
        cells={(x,y,z) for x in range(n) for y in range(n) for z in range(n+1)
               if x in (0,n-1) or y in (0,n-1) or z==0}
        cells.update((x,n//2,z) for x in range(n,n+3) for z in range(1,n)
                     if z in (1,n-1) or x==n+2)
        gt=voxel_surface(cells)
        c=gt.triangles_center
        changed=list(np.flatnonzero((c[:,1]==0)&(np.abs(c[:,0]-2.5)<.6)&(np.abs(c[:,2]-3.5)<.6)))
        probes=[("handle",(n+1,-1,3),(n+1,n+2,3)),("cavity",(2,2,n+2),(2,2,2)),("solid_outer_handle",(n+2.4,-1,3.2),(n+2.4,n+2,3.2))]
    elif kind in ("thin_shell","near_parts"):
        thick=.024 if validation else .036
        if kind=="thin_shell":
            gt=tm.creation.box((2,1,thick))
            probes=[("two_skins",(.23,.17,-.3),(.23,.17,.3))]
        else:
            gap=.06 if validation else .09
            left=tm.creation.box((1,1,1));right=left.copy()
            right.apply_translation([1+gap,0,0])
            gt=tm.util.concatenate([left,right])
            probes=[("gap",(.5+gap/2,-.9,.1),(.5+gap/2,.9,.1))]
    elif kind in ("open_plane","fold","duplicates","nonmanifold"):
        gt=mesh([(0,0,0),(1,0,0),(0,1,0),(1,1,0)],[(0,1,2),(1,3,2)])
        probes=[("single_sheet",(.2,.3,-1),(.2,.3,1))]
        if kind=="fold":
            defect="move the free corner across the shared diagonal"
            changed=[1];bad=gt.copy();bad.vertices[3]=(.21,.39,0)
        elif kind=="duplicates":
            defect="add one coincident triangle and one partly overlapping triangle"
            changed=[0];bad=mesh([*gt.vertices,(.8,-.2,0),(.8,.6,0),(.2,.2,0)],
                                  [*gt.faces,gt.faces[0],(4,5,6)])
        elif kind=="nonmanifold":
            defect="attach a third sheet to the interior diagonal"
            changed=[0,1];bad=mesh([*gt.vertices,(.5,.5,.65)],[*gt.faces,(2,1,4)])
    else:
        raise ValueError(kind)
    if defect=="none":
        if changed:
            defect="remove listed ground-truth faces"
        bad=mesh(gt.vertices,np.delete(gt.faces,changed,axis=0))
    # Independent variation in tessellation/damage where applicable and a common
    # change of coordinate frame for validation, including the negative controls.
    scale=1.7 if validation else 1.
    shift=np.array([.31,-.42,.17]) if validation else np.zeros(3)
    for m in (gt,bad):
        m.vertices=np.asarray(m.vertices)*scale+shift
        m.remove_unreferenced_vertices()
    probes=[dict(name=name,start=(np.array(a)*scale+shift).tolist(),end=(np.array(b)*scale+shift).tolist())
            for name,a,b in probes]
    return gt,bad,dict(defect=defect,repair_gt_faces=list(map(int,changed)),
                       intact_gt_faces=sorted(set(range(len(gt.faces)))-set(changed)),segments=probes,
                       expected_components=len(gt.split(only_watertight=False, repair=False)),
                       expected_euler=int(gt.euler_number),expected_closed=bool(gt.is_watertight),
                       acceptable="preserve authored openings and intact surface; recover GT in annotated region")


CASES="sphere_face sphere_patch cube_face cube_corner cylinder mug bowl thin_shell open_plane near_parts fold duplicates nonmanifold channel sphere_aperture".split()
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    for split in ("development","validation"):
        for name in CASES:
            gt,bad,labels=generate(name,split=="validation")
            dest=args.out/split/name
            truth=dest/"oracle";truth.mkdir(parents=True,exist_ok=True)
            write(truth/"truth.glb",gt)
            write(dest/"input.glb",bad)
            save(truth/"labels.json",labels)
