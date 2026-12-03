"""Render frozen evidence on common axes. Color semantics are fixed across cases."""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from study import load
from volume_field import read,mesh,signs
from figures import render
from review import crop,wire_diff

SIZE=(275,195)
FONT=ImageFont.load_default(size=15)
BLACK="#213b48"

def section(g,winding):
    values=g["w"] if winding else g["phi"]
    if winding:
        label=signs(values)
        rgb=np.empty((*values.shape,3),dtype=np.uint8)
        for k,col in [(0,[234,242,247]),(1,[42,105,156]),(-1,[225,136,54])]:
            rgb[label==k]=col
    else:
        v=values/max(float(np.max(abs(values))),1.e-12)
        rgb=np.stack([232+22*v,233-105*abs(v),236-120*np.maximum(v,0)],axis=-1).clip(0,255).astype(np.uint8)
        rgb[g["invalid"]]=[224,132,46]
        near=(np.abs(values)<.4*(g["x"][1]-g["x"][0]))
        rgb[near]=[30,64,76]
    thumb=Image.fromarray(rgb.transpose(1,0,2)[::-1])
    thumb=thumb.resize((max(1,int(thumb.width*min((SIZE[0]-10)/thumb.width,(SIZE[1]-8)/thumb.height))),
                        max(1,int(thumb.height*min((SIZE[0]-10)/thumb.width,(SIZE[1]-8)/thumb.height)))),Image.Resampling.NEAREST)
    im=Image.new("RGB",SIZE,"white")
    im.paste(thumb,((SIZE[0]-thumb.width)//2,(SIZE[1]-thumb.height)//2))
    return im

def blank(msg):
    im=Image.new("RGB",SIZE,"white")
    ImageDraw.Draw(im).text((8,SIZE[1]//2),msg,fill=BLACK,font=FONT)
    return im

def plate(path,title,rows):
    page=Image.new("RGB",(len(rows[0])*SIZE[0],46+(SIZE[1]+32)*len(rows)),"white")
    draw=ImageDraw.Draw(page)
    draw.text((10,9),title,fill=BLACK,font=FONT)
    for r,items in enumerate(rows):
        for c,(caption,im) in enumerate(items):
            x,y=c*SIZE[0],43+r*(SIZE[1]+32)
            draw.text((x+8,y),caption,fill=BLACK,font=FONT)
            page.paste(im,(x,y+25))
    page.save(path)

def make(work,out):
    archive={}
    def evidence(case):
        real=case=="scoop"
        folder=work/"runs"/("scoop" if real else "validation/"+case)
        r=load(folder/"result.json")
        src=read(Path("out/v6/release/staged/source_repaired.glb") if real else work/"corpus/validation"/case/"input.glb")
        row=r["selected_mask"]
        region=set(row["faces"]);core=set(row["core"]);ids=sorted(region|set(row["collar"]))
        local=crop(src,ids)
        gs=[np.load(folder/f"grid-{i}.npz") for i in (0,1)]
        view=gs[1]["axes"][2]+gs[1]["axes"][0]*.58+gs[1]["axes"][1]*.47
        def wire(model,cols=None):
            return render(model,local,view,SIZE,cols,wire=True)
        before=wire(local,[[211,79,66] if f in core else [234,173,62] if f in region else [163,189,201] for f in ids])
        def surface(g):
            return wire(mesh(g["vertices"],g["faces"])) if len(g["faces"]) else blank("No zero surface on this grid")
        def snapshot(g):
            return {k:g[k].tolist() for k in ("phi","w","invalid","x","z","section_y","origin","axes")}
        archive[case]=[snapshot(g) for g in gs]
        geo=[("Damaged input / frozen mask",before),("Winding: in / out / unknown",section(gs[1],True)),
             ("Signed field / zero band",section(gs[1],False)),("Raw Marching Cubes guide",surface(gs[1]))]
        if r["accepted"]:
            fixed=read(folder/"joined/candidate.glb");org=r["qa"]["origins"];kept=set(row["collar"])
            fids=[i for i,f in enumerate(org["faces"]) if f is None or f in kept]
            patch=crop(fixed,fids);joined=wire(patch,[[65,150,142] if org["faces"][i] is None else [163,189,201] for i in fids])
            geo2=[("Input wire",wire(local)),("Joined patch / fixed rim",joined),("Wire difference",wire_diff(wire(local),wire(patch))),
                  ("Coarse field cross-section",section(gs[0],False))]
        else:
            geo2=[("Coarse winding section",section(gs[0],True)),("Coarse signed field",section(gs[0],False)),
                  ("Coarse extracted guide",surface(gs[0])),("Published replacement",blank("No admitted patch"))]
        return [geo,geo2]
    for name in ("solid_fold","thin_wall","scoop"):
        plate(out/"comparisons"/(name+".png"),name+"   |   Dark blue = inside, pale = outside, amber = unresolved; source mask in ochre.",evidence(name))
    (out/"reports/field-sections.json").write_text(json.dumps(archive,separators=(",",":"))+"\n")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("work",type=Path);p.add_argument("archive",type=Path)
    a=p.parse_args();make(a.work,a.archive)
