"""Procedural solids and ambiguous observations. Oracle files are evaluator-only."""
import argparse
from pathlib import Path
import sys

import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from corpus import voxel_surface
from mesh_io import mesh, save, write

CASES = ("solid_fold", "intersecting_solid", "multiple_sheets", "sharp_corner",
         "irregular", "thin_wall", "cavity", "channel", "gap", "open_sheet",
         "wrong_winding", "authored_hole", "missing_cap")


def build(name, validation):
    n = 16 if validation else 12
    cells = {(x,y,z) for x in range(n) for y in range(n) for z in range(n)}
    if name in ("cavity", "channel"):
        cells = {(x,y,z) for x,y,z in cells if
                 not (n//3 <= x < n-n//3 and n//3 <= y < n-n//3
                      and (name == "channel" or z >= n//3))}
    solid = voxel_surface(cells)
    p = solid.vertices / (n/2) - 1
    f = solid.faces.copy()
    probes = [([.08,.07,.1], "inside"), ([.08,.07,1.25], "outside")]
    rays = [([.043,.071,1.6], [.043,.071,-1.5], "depth")]
    if name in ("cavity","channel"):
        probes[0] = ([.08,.07,.1], "outside")
        probes.append(([.75,.02,.1], "inside"))
    if name == "thin_wall":
        p[:,2] *= .024
        probes[0] = ([.08,.07,0], "inside")
    if name == "open_sheet":
        f = f[np.all(p[f,2] == 1,axis=1)]
        probes = [([.08,.07,.98], "unknown"), ([.08,.07,1.02], "unknown")]
    if name in ("intersecting_solid","irregular"):
        ico = trimesh.creation.icosphere(subdivisions=3 if validation else 2)
        u = ico.vertices
        factor = 1+.045*np.sin(4*u[:,0]+u[:,2])*np.cos(6*u[:,1])
        if name == "irregular":
            rng = np.random.default_rng(7391 if validation else 1041)
            factor += rng.uniform(-.022,.022,len(u))
            u = u + rng.normal(0,.015,u.shape)
        p = u * factor[:,None] * [1.12,.84,1.]
        f = ico.faces.copy()
    if name in ("gap","multiple_sheets"):
        near = trimesh.creation.box(extents=[.8,.95,.06 if name=="gap" else .32])
        near.apply_translation([.05,0,1.07 if name=="gap" else 1.01])
        f = np.vstack([f, near.faces+len(p)])
        p = np.vstack([p, near.vertices])
        probes.append(([.07,.06,1.02 if name=="gap" else .98], "outside" if name=="gap" else "unknown"))
    truth_faces = f.copy()
    bad_faces = f.copy()
    bad = p.copy()
    changed = []
    removed = []
    if name in ("authored_hole","missing_cap"):
        c = p[f].mean(axis=1)
        cut = (c[:,2]>.999) & (np.linalg.norm(c[:,:2],axis=1)<.28)
        bad_faces = f[~cut]
        if name == "authored_hole":
            truth_faces = bad_faces
        else:
            removed = np.flatnonzero(cut).tolist()
        probes.extend([([0,0,.98],"unknown"), ([0,0,1.02],"unknown")])
    if name not in ("authored_hole","missing_cap","channel","cavity","open_sheet"):
        z = .024 if name=="thin_wall" else 1.
        x = 1. if name=="sharp_corner" else .15*validation
        idx = int(np.argmin(np.linalg.norm(p-[x,0,z],axis=1)))
        if name in ("intersecting_solid","irregular"):
            # Snap a star to a nonincident point of the same noisy curved solid.
            hood = set(f[np.any(f==idx,axis=1)].ravel())
            target = min((j for j in range(len(p)) if j not in hood),
                         key=lambda j:np.linalg.norm(p[j]-(p[idx]+[0,.35,.0])))
            bad[idx] = p[target]
        else:
            bad[idx,1] += (2.28 if validation else 2.48)*2/n
        changed = [idx]
        if name == "wrong_winding":
            ids = np.flatnonzero(np.any(f==idx,axis=1))
            bad_faces[ids] = bad_faces[ids,::-1]
    def transform(points):
        arr = np.asarray(points,float)
        if validation:
            return arr[..., [2,0,1]] * 1.38 + [.28125,-.3125,.53125]
        return arr
    truth=mesh(transform(p),truth_faces)
    source=mesh(transform(bad),bad_faces)
    mask=sorted(set(removed)|set(np.flatnonzero(np.any(np.isin(truth_faces,changed),axis=1)).tolist()))
    labels=dict(case=name,defect="local" if mask else "none",repair_gt_faces=mask,
                intact_gt_faces=sorted(set(range(len(truth_faces)))-set(mask)),
                expected_components=2 if name in ("gap","multiple_sheets") else 1,
                expected_euler=int(truth.euler_number),expected_closed=bool(truth.is_watertight),
                segments=[dict(start=transform(a).tolist(),end=transform(b).tolist(),name=k)
                          for a,b,k in rays],
                probes=[dict(point=transform(a).tolist(),expected=k) for a,k in probes])
    return source,truth,labels


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("split",choices=["development","validation"])
    args=parser.parse_args()
    for case in CASES:
        folder=args.root/args.split/case
        (folder/"oracle").mkdir(parents=True,exist_ok=True)
        source,truth,labels=build(case,args.split=="validation")
        write(folder/"input.glb",source)
        write(folder/"oracle/truth.glb",truth)
        save(folder/"oracle/labels.json",labels)
