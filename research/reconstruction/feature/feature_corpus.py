"""Separate oracle geometry from the damaged input. Validation is generated explicitly."""
import argparse
from pathlib import Path
import sys
import numpy as np
import trimesh

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from mesh_io import mesh,save,write

CASES=("convex_right","concave_right","oblique","both_sides","one_side",
       "crossing_parts","parallel_parts","thin_shell","intact_corner","smooth_curve",
       "artificial_fold","ambiguous_support")
POSITIVE=CASES[:5]


def generate(name,holdout=False,second_offset=None):
    n=24 if holdout else 20
    if second_offset is not None:n=36
    axis=np.linspace(-1.,1.,n+1)
    # Nonuniform spacing, retaining a true straight crease at the middle column.
    u=axis if not holdout else axis+.037*np.sin(np.pi*axis)
    v=axis if not holdout else axis+.024*np.sin(2*np.pi*axis)
    x,y=np.meshgrid(u,v)
    bend={"convex_right":-90,"concave_right":90,"oblique":56 if holdout else 67,
          "both_sides":-74 if holdout else -61,"one_side":72,"intact_corner":90,
          "ambiguous_support":88}.get(name,0)
    if second_offset is not None:bend=90
    t=np.deg2rad(bend)
    pos=np.stack((np.where(x>0,x*np.cos(t),x),y,np.maximum(x,0)*np.sin(t)),axis=-1).reshape(-1,3)
    if name=="smooth_curve":
        pos[:,2]=.32*np.log(np.cosh(3.4*pos[:,0]))
    faces=[]
    for j in range(n):
        for i in range(n):
            a=j*(n+1)+i;b=a+1;c=a+n+1;d=c+1
            faces.extend([[a,b,c],[b,d,c]] if (i+j+int(holdout))%2 else [[a,b,d],[a,d,c]])
    faces=np.asarray(faces)
    if name in ("parallel_parts","crossing_parts"):
        second=pos.copy()
        second[:,2]=.018 if name=="parallel_parts" else .31*pos[:,0]+.021
        faces=np.vstack([faces,faces+len(pos)]);pos=np.vstack([pos,second])
    if name=="thin_shell":
        box=trimesh.creation.box(extents=[1.8,2,.014 if holdout else .02])
        pos=np.array(box.vertices);faces=np.array(box.faces)
    side_ids=(x.reshape(-1)[faces].mean(axis=1)>0).astype(int).tolist() if bend else []
    if name=="one_side":
        wall=np.array([[-.48,-.42,-.052],[-.025,-.42,-.052],[-.025,.42,-.052],[-.48,.42,-.052]])
        faces=np.vstack([faces,np.array([[0,2,1],[0,3,2]])+len(pos)])
        pos=np.vstack([pos,wall]);side_ids.extend([-1,-1])
    bad=pos.copy();changed=[]
    if name in POSITIVE or name in ("artificial_fold","smooth_curve","ambiguous_support") or second_offset is not None:
        j=n//2+(2 if holdout else 0);i=n//2
        if name=="ambiguous_support":j=1
        if name=="one_side":i-=1
        offsets=[(j,i)]
        if name=="both_sides": offsets.extend([(j,i-1),(j,i+1)])
        if second_offset is not None:offsets.append((j+second_offset,i))
        for row,col in offsets:
            vertex=row*(n+1)+col
            changed.append(vertex)
            bad[vertex,1]+=(2.24 if not holdout else 2.46)*(v[row+1]-v[row])
    def placed(pts):
        # Cyclic coordinate permutation preserves handedness on the scaled holdout.
        return (pts[:,[2,0,1]]*1.625+np.array([.375,-.25,.5])) if holdout else pts
    truth=mesh(placed(pos),faces);damaged=mesh(placed(bad),faces)
    mask=np.flatnonzero(np.any(np.isin(faces,changed),axis=1)).tolist()
    tangent=placed(np.array([[0.,0.,0.],[0.,1.,0.]]))
    side_norm=np.array([[0.,0.,1.],[-np.sin(t),0.,np.cos(t)]])
    if holdout:side_norm=side_norm[:,[2,0,1]]
    labels=dict(case=name,defect="fold" if changed else "none",repair_gt_faces=mask,
        intact_gt_faces=sorted(set(range(len(faces)))-set(mask)),expected_components=2 if name in ("crossing_parts","parallel_parts","one_side") else 1,
        expected_euler=int(truth.euler_number),expected_closed=bool(truth.is_watertight),segments=[],
        expected_action="repair" if name in POSITIVE else "preserve",
        line=(tangent.tolist() if bend else None),normals=(side_norm.tolist() if bend else None),
        directed_bend_degrees=bend,changed_vertices=changed,side_faces=side_ids)
    if name in ("one_side","parallel_parts","thin_shell"):
        start,end=placed(np.array([[-.11,.023,-.3],[-.11,.023,.3]])).tolist()
        labels["segments"]=[dict(name="wall_gap_or_thickness",start=start,end=end)]
    return truth,damaged,labels


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("split",choices=["development","validation"])
    a=p.parse_args()
    for case in CASES:
        folder=a.root/a.split/case;(folder/"oracle").mkdir(parents=True,exist_ok=True)
        truth,bad,labels=generate(case,a.split=="validation")
        write(folder/"input.glb",bad);write(folder/"oracle/truth.glb",truth);save(folder/"oracle/labels.json",labels)
