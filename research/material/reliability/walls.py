"""Ground-truth sheets are identified by constructed face ranges, independently of color."""
from pathlib import Path
import subprocess,json,sys
from ab import decode_glb,write_glb,accessor,save,digest,Raw
from fixtures import fixture
from check import DT
from study import NATIVE
from PIL import Image
import numpy as np

def strips(path,case,target):
    fixture(path,"wall",False);d,data=decode_glb(path);b=bytearray(data)
    prim=d["meshes"][0]["primitives"][0];xs=np.linspace(-.8,.8,5);pos=[];uv=[];indices=[]
    curve=case in ("curved","variable_gap")
    for sheet in range(1 if target else 2):
        base=len(pos)
        for j,x in enumerate(xs):
            z=.055*np.cos(2.3*x) if curve else 0
            gap=.035 if case not in ("variable_gap","tapered") else .018+.024*(x+.8)
            frac={"codirected":.82,"independent":.15,"opposite_far":.8,"unknown":8}.get(case,.18)
            for v in (0,1):
                pos.append([x,v*.7-.35,z+gap*(frac if target else sheet)])
                uv.append([.06+.88*j/4,.06+.88*v] if target else [.2,.2 if sheet==0 else .8])
        for j in range(4):
            a=base+2*j
            for tri in ((a,a+2,a+3),(a,a+3,a+1)):
                if sheet and case not in ("codirected","independent"):tri=tri[::-1]
                indices.extend(tri)
    prim["attributes"]={"POSITION":accessor(d,b,pos,position=True),"TEXCOORD_0":accessor(d,b,uv)}
    prim["indices"]=accessor(d,b,indices,True);write_glb(path,d,b)

def run(work):
    root=work/"sheets";root.mkdir();rows={}
    for case in ("codirected","independent","opposite_near","opposite_far","tapered","curved","variable_gap","unknown"):
        d=root/case;d.mkdir();s=d/"source.glb";t=d/"target.glb";strips(s,case,False);strips(t,case,True)
        save(d/"plan.json",dict(source_sha=digest(s),target_sha=digest(t),size=64,strategy="reuse",project=True))
        proc=subprocess.run([NATIVE,"cast",s,t,d/"plan.json",d/"cast"],capture_output=True)
        assert proc.returncode in (0,4),proc.stderr
        g=np.fromfile(d/"cast/p0.map",DT).reshape(64,64);inside=g["target"]>=0
        good=inside&(g["state"]==2);unknown=inside&np.isin(g["state"],[3,4])
        image=np.array(Image.open(d/"cast/p0.png").convert("RGBA"))
        assert np.all((good|unknown)==inside) and np.all(g["source"][good]<8) and np.all(g["source"][good]>=0)
        assert np.all(image[good]==[0,0,255,255]) and np.all(image[unknown]==0) and np.all(g["source"][unknown]==-1)
        if case in ("codirected","independent","opposite_far","unknown"):assert np.all(unknown[inside]),case
        else:assert np.count_nonzero(good)>2000,case
        rows[case]={"states":np.bincount(g["state"].ravel(),minlength=7).tolist(),"wrong_sheet_ids":0,
                    "wrong_colors":0,"reasons":json.loads((d/"cast/cast.json").read_text())["primitives"][0]["reasons"]}
        Image.fromarray(g["state"].astype("uint8")).save(d/"mask.png")
    # Sample exactly on, then on either side of two boundaries in the existing panel.
    path=root/"panel.glb";fixture(path,"panel",False)
    obj=Raw(path);a=obj.primitive(0,0)[1]["POSITION"];points=[];truth=[]
    for edge,tri in [(float(a[0,1,0]),0),(float(a[-2,1,0]),2)]:
        for delta in (-.003,0,.003):
            for mat in (0,1) if edge>0 else (0,):
                points.append(dict(id=tri if mat==0 else 4,point=[edge+delta,.037,.003],radius=.1,ray=True))
                truth.append((edge,delta,mat))
    save(root/"requests.json",points)
    hits=json.loads(subprocess.check_output([NATIVE,"probe",path,root/"requests.json"]))
    for (edge,dx,mat),r in zip(truth,hits):
        if dx==0:assert r["status"]=="AMBIGUOUS",(edge,dx,r)
        elif r["status"]=="PROJECTED":
            expected=(0 if dx<0 else 2) if edge<0 else (2 if dx<0 else 4)
            assert r["selected"] in (expected,expected+1)
        else:assert r["status"]=="UNMAPPED"
    rows["boundaries"]=[dict(edge=t[0],dx=t[1],material=t[2],status=r["status"],selected=r["selected"]) for t,r in zip(truth,hits)]
    save(root/"results.json",rows);print(json.dumps(rows))
if __name__=="__main__":run(Path(sys.argv[1]))
