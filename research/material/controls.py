"""Counterexamples, world-space brute-force queries and sealed-file tamper controls."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import numpy as np
import trimesh
from fixtures import decode_glb,encode_glb
from check import DT,MASK
from oracle import Raw,read,save,digest,linear
from study import NATIVE,publish
from PIL import Image

def controls(work,split):
    folder=work/"controls"/split;folder.mkdir(parents=True,exist_ok=False)
    corpus=work/"corpus"/split;val=split=="validation";records={}
    def probe(case,requests,success=True):
        q=folder/"requests.json";save(q,requests)
        r=subprocess.run([NATIVE,"probe",corpus/(case+".glb"),q],capture_output=True,text=True)
        assert (r.returncode==0)==success,(case,r.stderr)
        return json.loads(r.stdout) if success else r.stderr.strip()
    def cast(name,src,dst,strategy="reuse",size=64,extra=None,fail=None):
        source=corpus/(src+".glb");target=corpus/(dst+".glb");q=folder/(name+".json");stage=folder/name
        save(q,dict(dict(source_sha=digest(source),target_sha=digest(target),project=True,size=size,strategy=strategy),**(extra or {})))
        result=subprocess.run([NATIVE,"cast",source,target,q,stage],capture_output=True,text=True,timeout=70)
        if fail:
            assert result.returncode and fail in result.stderr and not (stage/"candidate.glb").exists()
            records[name]=dict(veto=result.stderr.strip());return
        assert result.returncode==0,result.stderr
        r=read(stage/"cast.json");p=r["primitives"][0];g=np.fromfile(stage/"p0.map",DT).reshape(size,size)
        records[name]=dict(mapping_ok=r["accepted_mapping"],states=p["states"],reasons=p["reasons"],sha_source=digest(source),
                           sha_target=digest(target),subpixel=p["subpixel_faces"],degenerate=p["degenerate"])
        return stage,g
    ans=probe("triangle",[dict(id=0,bary=[.6,.2,.2])])[0]
    expected=[115,50,36 if val else 28,255]
    np.testing.assert_allclose(ans["rgba_linear"],[*linear(np.array(expected[:3])/255.),1],rtol=0,atol=1e-12)
    records["manual"]=dict(bary=[.6,.2,.2],corner_uv=[[.125,.125],[.625,.125],[.125,.625]],expected_uv=[.225,.225],
                          texel_xy=[1,1],expected_srgb=expected,observed_linear=ans["rgba_linear"],key=ans["key"])
    records["invalid_bary"]=probe("triangle",[dict(id=0,bary=[-.3,.8,.5])],False)
    for case in ("wall","instances","panel","tile"):
        obj=Raw(corpus/(case+".glb"));keys=[]
        for node in sorted(obj.world):
            m=obj.d["nodes"][node].get("mesh")
            if m is None:continue
            for p,pr in enumerate(obj.d["meshes"][m]["primitives"]):
                ix,a,mat=obj.primitive(m,p)
                keys.extend(dict(node=node,mesh=m,primitive=p,triangle=i,ordered_wedges=vs.tolist(),snapshot=obj.sha) for i,vs in enumerate(ix))
        points,normals,context=obj.faces(keys)
        requests=[];expected_hits=[];colors=[]
        for i,(tri,n) in enumerate(zip(points,normals)):
            w=np.array([.58,.24,.18]);q=w@tri+(.011 if val else .008)*n
            colors.append(dict(id=i,bary=w.tolist()))
            for ray in (True,False):
                radius=.17;requests.append(dict(id=i,point=q.tolist(),radius=radius,ray=ray))
                hits={}
                if ray:
                    for j,t in enumerate(points):
                        system=np.column_stack((t[1]-t[0],t[2]-t[0],-n))
                        if abs(np.linalg.det(system))<1e-10:continue
                        b,c,dist=np.linalg.solve(system,q-t[0])
                        if min(1-b-c,b,c)>=-1e-9 and abs(dist)<=radius:hits[j]=([1-b-c,b,c],dist)
                else:
                    cp=trimesh.triangles.closest_point(points,np.tile(q,(len(points),1)))
                    weights=trimesh.triangles.points_to_barycentric(points,cp)
                    for j,distance in enumerate(np.linalg.norm(cp-q,axis=1)):
                        if distance<=radius:hits[j]=(weights[j],distance)
                expected_hits.append(hits)
        rows=probe(case,requests);max_error=0.
        for req,hits,row in zip(requests,expected_hits,rows):
            i=req["id"];np.testing.assert_allclose(normals[i],row["normal"],atol=2e-6)
            for k in keys[i]:assert keys[i][k]==row["key"][k]
            assert set(hits)=={h["id"] for h in row["hits"]}
            for h in row["hits"]:
                ref,d=hits[h["id"]];delta=max(np.max(np.abs(np.asarray(ref)-h["w"])),abs(d-h["d"]))
                assert delta<3e-6;max_error=max(max_error,float(delta))
        for i,row in enumerate(probe(case,colors)):
            _,m,p,mat,tri=context[i];actual=obj.color(m,p,[tri],np.array([colors[i]["bary"]]))[0]
            np.testing.assert_allclose(actual,row["rgba_linear"],rtol=0,atol=1e-10)
        records["brute_"+case]=dict(queries=len(rows),face_keys=len(keys),max_error=max_error,analytical_colors=len(colors))
    for target,status in (("near",2),("between",3),("far",4)):
        stage,g=cast(target,"wall",target)
        inside=g["target"]>=0;assert inside.any() and np.all(g["state"][inside]==status)
        pix=np.array(Image.open(stage/"p0.png").convert("RGBA"))
        if status==2:assert np.all(pix[inside]==[0,0,255,255]) and np.all(g["source"][inside]<2)
        else:assert np.all(pix[inside]==0) and not (stage/"candidate.glb").exists()
        example=g[tuple(np.argwhere(inside)[len(np.argwhere(inside))//3])]
        records[target]["sample"]={k:example[k].item() for k in DT.names}
        records[target]["wrong_sheet_colors"]=int(np.sum(np.all(pix[inside]==[255,0,0,255],axis=1)))
    _,g=cast("no_provenance","wall","near",extra=dict(project=False));assert np.any(g["state"]==4)
    for case in ("degenerate","tiny","overlap","tile"):
        stage,g=cast(case,case,case);assert not (stage/"candidate.glb").exists()
    for case,why in [("blend","unsupported_alpha"),("pbr","unsupported_material_channel")]:cast(case,case,case,fail=why)
    stage,g=cast("instances","instances","instances");assert (stage/"candidate.glb").exists()
    assert len({k["node"] for k in read(stage/"keys.json")["source"]})==2
    stage,g=cast("tile_new","tile","tile","new");assert (stage/"candidate.glb").exists()
    stage,g=cast("repeat","panel","panel","new")
    other=work/"runs"/split/"B"/"stage"
    assert all(digest(stage/name)==digest(other/name) for name in ("p0.map","p1.map","p0.png","p1.png","candidate.glb"))
    records["deterministic"]="two complete maps, two PNG payloads and exported GLB equal"
    cast("stale","triangle","panel",extra=dict(target_sha=digest(corpus/"triangle.glb")),fail="stale_mapping")
    cancel=folder/"cancel";cancel.touch()
    cast("cancelled","triangle","triangle",extra=dict(cancel_file=str(cancel)),fail="cancelled")
    s=corpus/"panel.glb";original=other/"candidate.glb"
    receipt=dict(passed=True,hashes=[digest(s),digest(s),digest(original)])
    for action in ("binding","atlas","cancel","source_revision","target_revision","unfinished"):
        altered=folder/(action+".glb");doc,blob=decode_glb(original);blob=bytearray(blob)
        if action=="binding":doc["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["index"]=0
        if action=="atlas":
            ix=doc["textures"][-1]["source"];bv=doc["bufferViews"][doc["images"][ix]["bufferView"]]
            blob[bv["byteOffset"]+bv["byteLength"]//2]^=1
        if action in ("binding","atlas"):altered.write_bytes(encode_glb(doc,blob))
        else:shutil.copyfile(original,altered)
        dest=folder/(action+"-published.glb")
        try:
            publish(corpus/"near.glb" if action=="source_revision" else s,
                    corpus/"near.glb" if action=="target_revision" else s,altered,
                    dict(receipt,passed=action!="unfinished"),dest,cancel if action=="cancel" else folder/"absent")
            raise AssertionError("unexpected publication")
        except ValueError as e:records["publication_"+action]=str(e)
        assert not dest.exists()
    save(folder/"results.json",records)
    print(split,len(records),"checks/groups passed")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("work",type=Path);p.add_argument("split")
    args=p.parse_args();controls(args.work,args.split)
