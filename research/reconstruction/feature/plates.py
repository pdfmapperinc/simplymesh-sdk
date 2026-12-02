"""Fixed-frame wire, normal and measured cross-section plates for independent review."""
import argparse
from pathlib import Path
import numpy as np
import trimesh
from PIL import Image,ImageDraw,ImageFont
from strategy import read,read_json
from feature_corpus import POSITIVE
from mesh_io import mesh
from figures import frame,render,GREY,INK
from review import crop,wire_diff

SIZE=(220,168)
FONT=ImageFont.load_default(size=15)
BLUE=np.array([73,153,199]);ORANGE=np.array([234,162,63]);RED=np.array([221,87,79]);NEUTRAL=np.array([209,218,220])
PALETTE=[BLUE,ORANGE,[143,98,177],[96,174,132],[206,104,148],[128,153,69],[124,107,92],[138,153,186],[189,172,129]]


def project(ref,view,xyz):
    basis,_,center,scale=frame(ref,view,SIZE)
    return ((xyz@basis-center)*scale+np.array(SIZE)*.5).round().astype(int)


def strokes(im,ref,view,lines,color,width=2):
    draw=ImageDraw.Draw(im)
    for line in lines:
        pts=project(ref,view,np.asarray(line))
        draw.line([tuple(p) for p in pts],fill=color,width=width)


def wire(m,ref,view,colors=None):
    return render(m,ref,view,SIZE,colors,wire=True)


def sheet(rows,cols,title,path):
    w,h=SIZE;page=Image.new("RGB",(w*len(cols),66+(h+28)*len(rows)),"white");d=ImageDraw.Draw(page)
    d.text((7,5),title,font=FONT,fill=INK)
    for c,t in enumerate(cols):d.text((c*w+7,36),t,font=FONT,fill=INK)
    for i,(label,images) in enumerate(rows):
        y=66+i*(h+28);d.text((6,y),label,font=FONT,fill=INK)
        for c,im in enumerate(images):page.paste(im,(w*c,y+24))
    page.save(path)


def section(source,target,truth,e):
    pts=target.vertices[e["spine"]];mid=pts.mean(axis=0)
    t=np.array(e["line"]["direction"])
    n=np.array(e["planes"][0]["n"]);basis=np.array([np.cross(n,t),n]).T
    radius=2.8*e["edge_scale"]
    im=Image.new("RGB",SIZE,"white");draw=ImageDraw.Draw(im)
    for model,col,width in [(source,"#dd5750",6),(truth,"#334953",3),(target,"#279879",1)]:
        seg=trimesh.intersections.mesh_plane(model,t,mid)
        for pair in seg:
            xy=(pair-mid)@basis/radius*65
            xy[:,1]*=-1;xy+=np.array(SIZE)/2
            draw.line([tuple(p) for p in xy],fill=col,width=width)
    return im


def plate(root,out):
    rows=[]
    for name in POSITIVE:
        d=root/"runs/validation"/name;base=root/"corpus/validation"/name
        plan=read_json(d/"proposals.json");r=plan["regions"][0];e=plan["evidence"][0]
        m=read(base/"input.glb");truth=read(base/"oracle/truth.glb")
        folder=d/r["id"];after=read(folder/"candidate.glb");o=read_json(folder/"origins.json")
        ids=sorted(set(r["faces"])|set(e["support"]));local=crop(m,ids)
        ns=np.array([s["n"] for s in e["planes"]]);view=ns.sum(axis=0)+.85*np.array(e["line"]["direction"])
        core=set(r["core"]);cut=set(r["faces"])
        before=wire(local,local,view,[RED if f in core else ORANGE if f in cut else GREY for f in ids])
        groups={f:i for i,s in enumerate(e["planes"]) for f in s["faces"]}
        side=wire(local,local,view,[PALETTE[groups[f]] if f in groups else NEUTRAL for f in ids])
        for s in e["planes"]:
            for f in s["faces"][::max(1,len(s["faces"])//6)]:
                a=m.triangles_center[f]
                strokes(side,local,view,[[a,a+m.face_normals[f]*e["edge_scale"]*.48]],"#38203b",2)
        strokes(side,local,view,[m.vertices[edge] for edge in e["observed_edges"]],"#083c69",4)
        newids=[i for i,f in enumerate(o["faces"]) if f is None or f in groups]
        smap=dict(zip(o["new_region_faces"],o["sides"]))
        result=wire(crop(after,newids),local,view,[PALETTE[smap[i]] if i in smap else GREY for i in newids])
        strokes(result,local,view,[after.vertices[e["spine"]]],"#bf2765",4)
        diff=wire_diff(wire(local,local,view),wire(crop(after,newids),local,view))
        rows.append((name,[before,side,result,diff,section(m,after,truth,e)]))
    sheet(rows,["Input: contact / cut","Sides, normals & witnesses","New panels / shared crease","Wire: removed / added","Section: input / truth / result"],
          "Validation   |   Red = source defect, ochre = permitted repair disk. Section overlays coincide when the recovered shape is exact.",out/"validation.png")
    real=read_json(root/"scoop/result.json");src=read(Path("out/v6/release/staged/source_repaired.glb"));rr=[]
    for a in real["diagnostics"]:
        r,e=a["region"],a["evidence"];ids=sorted(set(r["faces"])|set(e["support"]));local=crop(src,ids)
        view=np.asarray(r["collar_normal"])+np.array([.4,-.25,.3])
        mapping=dict(zip(e["support"],e["sharp_segmentation"]));gr=dict(zip(e["support"],e["plane_growing"]))
        original=wire(local,local,view,[RED if f in r["core"] else ORANGE if f in r["faces"] else GREY for f in ids])
        segmentation=wire(local,local,view,[PALETTE[(mapping[f]-1)%len(PALETTE)] if f in mapping else NEUTRAL for f in ids])
        planes=wire(local,local,view,[PALETTE[gr[f]%len(PALETTE)] if gr.get(f,-1)>=0 else NEUTRAL for f in ids])
        for f in e["support"][::3]:
            a=src.triangles_center[f];b=a+src.face_normals[f]*.04*r["span"]
            strokes(planes,local,view,[[a,b]],"#293747")
        rr.append((r["id"]+"    "+str(len(set(mapping.values())))+" sharp groups",[original,segmentation,planes]))
    sheet(rr,["Input and frozen disk","Sharp-edge segmentation","Plane growing / normals"],
          "Scoop   |   Observed support. All three two-plane hypotheses rejected.",out/"scoop.png")
    # Show the genuine failure on the second panel, against the accepted repair.
    d=root/"runs/development/one_side";p=read_json(d/"proposals.json");r=p["regions"][0];e=p["evidence"][0]
    clean=read(d/r["id"]/"candidate.glb");bad=read(root/"cross-side/candidate.glb")
    o=read_json(root/"cross-side/origins.json");w=read_json(d/r["id"]/"origins.json")
    ci=crop(clean,w["new_region_faces"]);bi=crop(bad,o["new_region_faces"])
    view=np.array(e["planes"][1]["n"])+.6*np.array(e["line"]["direction"])
    colors=[PALETTE[i] for i in o["sides"]];colors[-4:]=[RED]*4
    left=wire(ci,ci,view,[PALETTE[i] for i in w["sides"]]);right=wire(bi,ci,view,colors)
    sheet([("Cross-side relocation",[left,right,wire_diff(wire(ci,ci,view),wire(bi,ci,view))])],
          ["Accepted local repair","Injected transverse edge","Wire difference"],
          "Counterexample   |   Relocating a defect to the other panel is rejected.",out/"relocation.png")


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("out",type=Path)
    a=p.parse_args();plate(a.root,a.out)
