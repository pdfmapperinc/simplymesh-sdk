"""Deterministic labeled sheets. The detector never receives the oracle directory."""
import argparse
from pathlib import Path
import sys
import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mesh_io import mesh, save, write

CASES = ("flat_fold", "curved_fold", "near_crease", "excise_patch", "crossing_parts",
         "close_parts", "thin_shell", "sharp_edge", "aperture", "unreliable_collar")
POSITIVES = CASES[:4]


def make(case, validation):
    n = 22 if validation else 18
    step = 2/n
    y, x = np.mgrid[:n+1, :n+1] * step - 1
    z = np.zeros_like(x)
    if case == "curved_fold":
        z = (.19 if validation else .13)*x*x + .08*y*y + .03*x*y
    if case in ("near_crease", "sharp_edge"):
        z = .83*np.maximum(x, 0)
    vertices = np.stack((x, y, z), axis=-1).reshape(-1,3)
    faces = []
    for j in range(n):
        for i in range(n):
            a = j*(n+1)+i
            b, c, d = a+1, a+n+1, a+n+2
            faces.extend([[a,b,c],[b,d,c]] if (i+j+int(validation))%2 else [[a,b,d],[a,d,c]])
    faces = np.asarray(faces)
    cx, cy = n//2-2, n//2
    if validation:
        cy += 2
    if case == "near_crease":
        cx = n//2-4
    if case == "unreliable_collar":
        cy = 1
    if case == "aperture":
        faces = faces[~np.any(faces == cy*(n+1)+cx, axis=1)]
    if case in ("close_parts", "crossing_parts"):
        second = vertices.copy()
        second[:,2] = .009 if case == "close_parts" else .22*second[:,0]+.013
        vertices = np.vstack((vertices,second))
        faces = np.vstack((faces,faces+(n+1)**2))
    if case == "thin_shell":
        box = trimesh.creation.box(extents=[2,1.7,.009 if validation else .012])
        vertices,faces = np.array(box.vertices),np.array(box.faces)
    truth = mesh(vertices,faces)
    damaged = vertices.copy()
    ids = []
    if case in POSITIVES or case == "unreliable_collar":
        moved = [cy*(n+1)+cx]
        if case == "excise_patch":
            moved.append((cy+1)*(n+1)+cx)
        for v in moved:
            # Invert a star across nearby intact triangles. In the curved case
            # the tip passes through the local sheet as it folds back.
            damaged[v,0] += (2.39 if validation else 2.17)*step
            damaged[v,1] += (.31 if validation else .23)*step
            if case == "curved_fold":
                px,py = damaged[v,:2]
                damaged[v,2] = (.19 if validation else .13)*px*px+.08*py*py+.03*px*py-.001
        ids = np.flatnonzero(np.any(np.isin(faces,moved),axis=1)).tolist()
    # Distinct holdout placement; use an exact translation and quarter turn to
    # preserve the intentionally coplanar control without manufacturing noise.
    def placed(v):
        return np.column_stack((-v[:,1],v[:,0],v[:,2]))*.875+[.25,.5,.125] if validation else v
    truth = mesh(placed(vertices),faces)
    source = mesh(placed(damaged),faces)
    probes=[]
    if case in ("thin_shell","aperture","close_parts","crossing_parts","sharp_edge","near_crease"):
        px,py = ((cx*step-1,cy*step-1) if case=="aperture" else (.35,.19))
        a,b=placed(np.array([[px,py,-.8],[px,py,.9]])).tolist()
        probes.append(dict(name=case,start=a,end=b))
    labels=dict(case=case,defect="fold" if ids else "none",repair_gt_faces=ids,
                intact_gt_faces=sorted(set(range(len(faces)))-set(ids)),segments=probes,
                expected_components=2 if case in ("close_parts","crossing_parts") else 1,
                expected_euler=int(truth.euler_number),expected_closed=bool(truth.is_watertight),
                intended_action="repair" if case in POSITIVES else "preserve_or_abstain")
    return truth,source,labels


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("out",type=Path)
    p.add_argument("split",choices=["development","validation"])
    args=p.parse_args()
    for case in CASES:
        dest=args.out/args.split/case
        (dest/"oracle").mkdir(parents=True,exist_ok=True)
        truth,source,labels=make(case,args.split=="validation")
        write(dest/"input.glb",source)
        write(dest/"oracle/truth.glb",truth)
        save(dest/"oracle/labels.json",labels)
