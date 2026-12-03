"""Post-freeze sensitivity only: vary band width at the existing fine resolution."""
import argparse
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter
from study import load
from volume_field import grid,read,save

def crossings(phi,z):
    result={}
    for key in np.ndindex(phi.shape[:2]):
        vals=phi[key]
        ids=np.flatnonzero((vals[1:]>0)!=(vals[:-1]>0))
        result[key]=[float(z[i]-vals[i]*(z[i+1]-z[i])/(vals[i+1]-vals[i])) for i in ids]
    return result

def control(work,case):
    folder=work/"runs"/("scoop" if case=="scoop" else "validation/"+case)
    src=Path("out/v6/release/staged/source_repaired.glb") if case=="scoop" else work/"corpus/validation"/case/"input.glb"
    result=load(folder/"result.json")
    row=result["selected_mask"]
    rec=next(r for r in result["admissions"] if r["region"]==row["id"])
    g=grid(read(src),row,rec,.28)
    ref=crossings(g["phi"],g["axis"][2])
    metrics=[]
    for width in (2,3,4):
        values=np.minimum(g["dist"],width*g["step"])*np.where(g["w"]>.5,-1.,1.)
        phi=gaussian_filter(values,.65,mode="nearest")
        other=crossings(phi,g["axis"][2])
        deltas=[abs(x-y)/rec["h"] for key in ref if len(ref[key])==len(other[key])
                for x,y in zip(ref[key],other[key])]
        metrics.append(dict(width_voxels=width,changed_column_counts=sum(len(v)!=len(other[k]) for k,v in ref.items()),
                            columns=len(ref),matched_crossings=len(deltas),
                            maximum_shift_h=max(deltas,default=None)))
    return metrics

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("work",type=Path);p.add_argument("out",type=Path)
    a=p.parse_args()
    save(a.out,{case:control(a.work,case) for case in ("solid_fold","thin_wall","scoop")})
