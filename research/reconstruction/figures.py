"""Raster review plates. Colors and projection are fixed across a row."""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from mesh_io import read

WHITE="#ffffff"; INK="#193041"
GREY=np.array([156.,190.,202.])
VIEWS={"channel":(.10,.03,1),"mug":(.13,-1,.24),"bowl":(.33,-.64,1),
       "near_parts":(.08,-1,.18),"thin_shell":(.18,-1,.20)}


def frame(reference,view,size):
    w=np.array(view,float);w/=np.linalg.norm(w)
    up=np.array([0.,0.,1.]) if abs(w[2])<.94 else np.array([0.,1.,0.])
    u=np.cross(up,w);u/=np.linalg.norm(u)
    v=np.cross(w,u)
    basis=np.array([u,-v]).T
    pts=reference.vertices@basis
    center=(pts.min(0)+pts.max(0))*.5;scale=min(size)*.85/max(np.ptp(pts,axis=0))
    return basis,w,center,scale


def render(model,ref,view,size,colors=None,wire=False):
    basis,w,center,scale=frame(ref,view,size)
    pts=((model.vertices@basis-center)*scale+np.array(size)*.5).round().astype(int)
    order=np.argsort(model.triangles_center@w)
    im=Image.new("RGB",size,WHITE)
    d=ImageDraw.Draw(im)
    normals=model.face_normals
    projected=pts[model.faces]
    for i in order:
        col=colors[i] if colors is not None else GREY
        rgb=tuple((np.asarray(col)*(.62+.38*abs(normals[i]@w))).astype(int))
        d.polygon(tuple(projected[i].ravel().tolist()),fill=rgb,outline="#4e6874" if wire else None)
    return im


def overlay(a,b):
    ma=(np.array(a)!=255).any(-1);mb=(np.array(b)!=255).any(-1)
    pixels=np.full((*ma.shape,3),255,dtype=np.uint8)
    pixels[ma&mb]=[203,213,217];pixels[ma&~mb]=[210,71,66];pixels[mb&~ma]=[26,137,84]
    return Image.fromarray(pixels)


def main(work,archive):
    panels=[("sphere_face","sphere_patch","cube_face","cube_corner","cylinder"),
            ("mug","bowl","channel","near_parts","thin_shell"),
            ("open_plane","fold","duplicates","nonmanifold","sphere_aperture")]
    font=ImageFont.load_default(size=16)
    for j,names in enumerate(panels):
        size=(190,155)
        sheet=Image.new("RGB",(7*size[0],56+len(names)*(size[1]+30)),WHITE)
        draw=ImageDraw.Draw(sheet)
        draw.text((6,4),"Validation / silhouettes: red = missing, green = added, grey = common",font=font,fill=INK)
        for col,label in enumerate(["Ground truth","Input / open edges","Patch / new faces","Local wireframe","Local vs truth","Tight wrap","Wrap vs truth"]):
            draw.text((col*size[0]+6,30),label,font=font,fill=INK)
        for row,case in enumerate(names):
            d=work/"corpus/validation"/case;e=work/"experiments/validation"/case
            gt,bad=read(d/"oracle/truth.glb"),read(d/"input.glb")
            patch,wrap=read(e/"patch/candidate.glb"),read(e/"tight/candidate.glb")
            view=VIEWS.get(case,(1.,-.62,.76))
            imgs=[render(m,gt,view,size) for m in [gt,bad,patch,wrap]]
            # Highlight every open input edge, including authored boundaries.
            basis,_,center,scale=frame(gt,view,size)
            pts=((bad.vertices@basis-center)*scale+np.array(size)*.5).round().astype(int)
            edge,count=np.unique(bad.edges_sorted,axis=0,return_counts=True)
            lines=ImageDraw.Draw(imgs[1])
            for a,b in edge[count==1]:
                lines.line([tuple(pts[a]),tuple(pts[b])],fill="#d94735",width=2)
            colors=np.tile(GREY,(len(patch.faces),1))
            colors[len(bad.faces):]=[66,197,117]
            imgs[2]=render(patch,gt,view,size,colors)
            panels_row=[*imgs[:3],render(patch,gt,view,size,wire=True),overlay(imgs[0],imgs[2]),
                        imgs[3],overlay(imgs[0],imgs[3])]
            y=56+row*(size[1]+30);draw.text((6,y),case,font=font,fill=INK)
            for col,im in enumerate(panels_row):sheet.paste(im,(col*size[0],y+24))
        sheet.save(archive/"comparisons"/f"validation-{j+1}.png")
    m=read(work/"regress/staged/source_repaired.glb")
    confidence=json.loads((archive/"reports/scoop-confidence.json").read_text())
    colors=np.tile(GREY,(len(m.faces),1))
    palette={"confirmed_defect":[242,80,65],"ambiguous":[244,181,63],"protected_feature":[65,128,205]}
    for label,rgb in palette.items():colors[confidence["groups"][label]]=rgb
    sheet=Image.new("RGB",(1100,375),WHITE)
    for j,view in enumerate([(.31,.72,1),(-.31,-.72,-1)]):
        sheet.paste(render(m,m,view,(550,327),colors),(j*550,40))
    ImageDraw.Draw(sheet).text((10,9),"Scoop / red: confirmed defect     ochre: ambiguous     blue: feature     grey: no observed warning",font=font,fill=INK)
    sheet.save(archive/"comparisons/scoop-confidence.png")


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("work",type=Path);p.add_argument("archive",type=Path)
    args=p.parse_args();main(args.work,args.archive)
