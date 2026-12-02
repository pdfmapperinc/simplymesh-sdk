"""Collect verification evidence and render actual decoded local geometry for review."""
from collections import Counter
from pathlib import Path
import json
import shutil
import tempfile
import numpy as np
from PIL import Image,ImageDraw,ImageFont

from experiment import command, digest, parser, read_json
from mesh_io import mesh, read, save, write
from figures import INK, GREY, render

BLUE=[110,177,207];RED=[226,80,57];GOLD=[247,180,69];GREEN=[73,175,125]
FONT=ImageFont.load_default(size=16)
SIZE=(228,165)


def crop(m,ids):
    ids=np.array(sorted(ids))
    v,f=np.unique(m.faces[ids],return_inverse=True)
    return mesh(m.vertices[v],f.reshape(-1,3))


def tile(m,frame,view,colors,wire=True):
    return render(m,frame,view,SIZE,np.asarray(colors),wire)


def wire_diff(before,after):
    # Real raster difference in a fixed frame. Red before-only wire, green after-only.
    def dark(img):
        x=np.asarray(img)
        return (x[:,:,0]<100)&(x[:,:,1]<145)&(x[:,:,2]<160)
    a,b=dark(before),dark(after)
    rgb=np.full((*a.shape,3),250,dtype=np.uint8);rgb[a&b]=[183,193,198]
    rgb[a&~b]=RED;rgb[b&~a]=GREEN
    return Image.fromarray(rgb)


def make_sheet(rows,columns,path):
    w,h=SIZE;sheet=Image.new("RGB",(len(columns)*w,36+len(rows)*(h+32)),"white")
    d=ImageDraw.Draw(sheet)
    for i,l in enumerate(columns):d.text((6+i*w,8),l,font=FONT,fill=INK)
    for i,(title,imgs) in enumerate(rows):
        y=36+i*(h+32);d.text((6,y),title,font=FONT,fill=INK)
        for j,im in enumerate(imgs):sheet.paste(im,(j*w,y+27))
    sheet.save(path)


def local_images(m,region,cand=None,origins=None,truth=None):
    ids=sorted(set(region["faces"])|set(region["collar"]))
    detail=crop(m,ids);core=set(region["core"]);cut=set(region["faces"])
    xyz=np.asarray(region["collar_normal"] or [0,0,1])
    up=np.eye(3)[np.argmin(np.abs(xyz))]
    view=xyz+.42*up
    before=tile(detail,detail,view,[GREY]*len(ids))
    contacts=tile(detail,detail,view,[RED if i in core else GREY for i in ids])
    removal=tile(detail,detail,view,[GOLD if i in cut else BLUE for i in ids])
    if cand is None:return [before,contacts,removal]
    kept=set(region["collar"])
    new_ids=[i for i,x in enumerate(origins["faces"]) if x is None or x in kept]
    after=crop(cand,new_ids)
    out=tile(after,detail,view,[GREEN if origins["faces"][f] is None else BLUE for f in new_ids])
    after_wire=tile(after,detail,view,[GREY]*len(new_ids))
    return [tile(crop(truth,ids),detail,view,[GREY]*len(ids)),contacts,removal,out,wire_diff(before,after_wire)]


def collect(args):
    w=args.work;a=args.archive
    summary=[];proof={};fixtures={};all_regions={};plates=[]
    for split in ["development","validation"]:
        for p in sorted((w/"runs"/split).glob("*/result.json")):
            r=read_json(p); case=r["case"];key=split+"/"+case;base=w/"corpus"/key
            m=read(base/"input.glb");gt=read(base/"oracle/truth.glb")
            labels=read_json(base/"oracle/labels.json")
            inside=set(labels["repair_gt_faces"]);outside=set(labels["intact_gt_faces"])
            assert not inside&outside and inside|outside==set(range(len(gt.faces)))
            assert r["source_sha"]==digest(base/"input.glb")
            unchanged=(base/"input.glb").read_bytes()==(base/"oracle/truth.glb").read_bytes()
            assert unchanged==(labels["defect"]=="none")
            regions=read_json(p.parent/"regions.json");all_regions[key]=regions
            fixtures[key]=dict(labels=labels,input_sha=r["source_sha"],truth_sha=digest(base/"oracle/truth.glb"),
                 truth_vertices=gt.vertices.tolist(),truth_faces=gt.faces.tolist(),
                 damaged_vertex_updates=[[int(i),m.vertices[i].tolist()] for i in np.flatnonzero(np.any(m.vertices!=gt.vertices,axis=1))])
            assert np.array_equal(gt.faces,m.faces)
            for attempt in r["attempts"]:
                reg=next(x for x in regions if x["id"]==attempt["region"]);out=p.parent/reg["id"]
                origins=read_json(out/"origins.json")
                proof[key]=dict(source=r["source_sha"],candidate=digest(out/"candidate.glb"),mapping=origins,
                                interface=attempt["interface"],effect=attempt["effect"],local=attempt["local_scan"])
                assert proof[key]["candidate"]==attempt["output_sha"]
                if attempt["accepted"]:
                    assert attempt["effect"]["passed"] and attempt["local_scan"]["effect"]["passed"]
                    assert attempt["interface"]["exact_outside"] and not attempt["local_generated_contacts"]
                if split=="validation":
                    plates.append((case,local_images(m,reg,read(out/"candidate.glb"),origins,gt)))
                    visual=read_json(p.parent/"cycles/visual_report.json")
                    attempt["cycles"]=visual["comparisons"]["candidate-0-candidate"]
                    attempt["passed_additional_cycles"]=attempt["cycles"]["passed_sampled_views"]
            r["input_is_exact_truth"]=unchanged
            r["delivered_geometry"]=("reconstruction" if any(x["accepted"] for x in r["attempts"])
                                     else "no_candidate_retained_input")
            summary.append(r)
    assert len(summary)==20
    save(a/"benchmarks/synthetic.json",summary)
    save(a/"reports/synthetic-regions.json",all_regions)
    save(a/"reports/provenance-and-effect.json",proof)
    (a/"reports/synthetic-fixtures.json").write_text(json.dumps(fixtures,separators=(",",":"))+"\n")
    make_sheet(plates,["Ground truth","Confirmed contact faces","Frozen removal (gold)","New faces (green)","Wire change: red / green"],a/"comparisons/validation.png")
    neg=read_json(a/"reports/counterexamples.json")["effect"]["relocated"]
    r=all_regions["development/flat_fold"][0]
    base=w/"corpus/development/flat_fold";dest=w/"counterexamples/relocated"
    imgs=local_images(read(base/"input.glb"),r,read(dest/"candidate.glb"),read_json(dest/"origins.json"),read(base/"oracle/truth.glb"))
    make_sheet([("Rejected: relocated fold inside the authorized disk",imgs)],["Ground truth","Old contact faces","Frozen region","Failed replacement","Wire change"],a/"comparisons/relocated.png")
    assert neg["effect"]["novel_or_unmatched"] and not neg["effect"]["passed"]

    src=args.ref/"source_repaired.glb";m=read(src);real=read_json(w/"scoop/result.json")
    all_real=read_json(w/"scoop/inventory.json")
    assert sum(len(r["targets"]) for r in all_real)==real["input_scan"]["confirmed"]
    shots=[]; local_checks=[]
    for id in real["selected"]:
        rr=next(r for r in all_real if r["id"]==id)
        shots.append((id+" / "+", ".join(rr["reasons"]),local_images(m,rr)))
        # Independent native local inventory even when the pre-cut reference rejects a proposal.
        ids=sorted(set(rr["faces"])|set(rr["collar"]))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"observed.glb";write(path,crop(m,ids))
            pair_report=command(args.scan,path)
        restored=[[ids[i],ids[j],tag] for i,j,tag in pair_report["pairs"]]
        reproduced=len(set(map(tuple,rr["targets"]))&set(map(tuple,restored)))
        local_checks.append(dict(region=id,faces=len(ids),target_count=len(rr["targets"]),
                       locally_reproduced_with_same_type=reproduced,findings_in_local_face_ids=pair_report["pairs"],
                       local_to_repaired_face=ids,complete=pair_report["metrics"]["complete"]))
    real["selected_local_extractions"]=local_checks
    assert len(shots)==3
    make_sheet(shots,["Input wire / local crop","Native contact faces","Frozen disk / collar"],a/"comparisons/scoop-regions.png")
    save(a/"benchmarks/scoop.json",real)
    (a/"reports/scoop-regions.json").write_text(json.dumps(all_real,separators=(",",":"))+"\n")


if __name__=="__main__":
    p=parser();p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--ref",type=Path,default=Path("out/v6/release/staged"))
    collect(p.parse_args())
