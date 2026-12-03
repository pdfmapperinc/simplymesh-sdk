"""Authored UV landmarks in a top-left image. No production sampler supplies expected values."""
import argparse,json,math,subprocess
from pathlib import Path
from ab import accessor,decode_glb,write_glb,view,png_bytes,Raw,save,digest
from fixtures import fixture
import numpy as np
from PIL import Image

def texture(hold):
    y,x=np.indices((8,8))
    rgb=np.stack(((37*x+19*y+67*hold)%256,(17*x+55*y+7)%256,(9*x+29*y+38*hold)%256),axis=2).astype('uint8')
    rgb[3,1:6]=[247,190,23];rgb[[2,4],4]=[247,190,23]
    rgb[0,0],rgb[0,-1],rgb[-1,0],rgb[-1,-1]=[240,30,40],[30,215,60],[20,80,245],[230,180,28]
    if hold:rgb=np.rot90(rgb[::-1]).copy()
    return np.dstack((rgb,np.full((8,8),255,dtype='uint8')))

def cases(hold):
    # Values deliberately written as rational landmarks, including a 3:4:5 rotation.
    x,y=(.1875,.5625) if hold else (.3125,.4375)
    a=math.atan2(4,3)
    return [
        ("identity",{},(x,y)),("translate",dict(offset=[.25,-.125]),(x+.25,y-.125)),
        ("uniform",dict(scale=[.5,.5]),(x/2,y/2)),("anisotropic",dict(scale=[2.,.5]),(2*x,y/2)),
        ("quarter",dict(rotation=math.pi/2,offset=[0,1]),(y,1-x)),
        ("oblique",dict(rotation=a,offset=[0,.5]),((3*x+4*y)/5,.5+(3*y-4*x)/5)),
        ("negative",dict(scale=[-1,1],offset=[1,0]),(1-x,y)),
        ("combined",dict(scale=[.5,2],rotation=math.pi/2,offset=[-.125,.75]),(2*y-.125,.75-x/2)),
        ("uv1",{},(x,y)),("override",dict(texCoord=1),(x,y)),
        ("repeat",dict(offset=[1,-1]),(x+1,y-1)),("clamp",dict(offset=[1,-1]),(x+1,y-1)),
        ("mirror",dict(offset=[1,-1]),(x+1,y-1)),("bilinear",{},(.25,.5))]

def run(folder,binary,hold=False,legacy=False):
    folder.mkdir(parents=True,exist_ok=False);img=texture(hold);Image.fromarray(img).save(folder/"landmarks.png")
    results=[]
    for name,tf,expected in cases(hold):
        path=folder/(name+".glb");fixture(path,"triangle",False);d,data=decode_glb(path);b=bytearray(data)
        d["images"][0]={"mimeType":"image/png","bufferView":view(d,b,png_bytes(img))}
        center=np.array((.1875,.5625) if hold else (.3125,.4375))
        if name=="bilinear":center=np.array([.25,.5])
        coords=center+np.array([[-1,-1],[3,-1],[-1,3]])/32
        attrs=d["meshes"][0]["primitives"][0]["attributes"];attrs["TEXCOORD_0"]=accessor(d,b,coords)
        bind=d["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]
        if name in ("uv1","override"):
            attrs["TEXCOORD_1"]=attrs["TEXCOORD_0"];attrs["TEXCOORD_0"]=accessor(d,b,coords*.25)
            bind["texCoord"]=int(name=="uv1")
        if tf:d["extensionsUsed"]=["KHR_texture_transform"];bind["extensions"]={"KHR_texture_transform":tf}
        mode={"repeat":10497,"mirror":33648}.get(name,33071)
        filt=9729 if name=="bilinear" else 9728
        d["samplers"]=[dict(wrapS=mode,wrapT=mode,magFilter=filt,minFilter=filt)]
        write_glb(path,d,b)
        u,v=expected
        if name=="repeat":u,v=center
        if name=="mirror":u,v=1-center
        if name=="clamp":u,v=1,0
        pixels=[(min(7,max(0,math.floor(u*8))),min(7,max(0,math.floor(v*8))))]
        if name=="bilinear":pixels=[(1,3),(2,3),(1,4),(2,4)]
        def lin(s):return s/12.92 if s<=.04045 else ((s+.055)/1.055)**2.4
        reference=[sum(lin(img[j,i,k]/255) for i,j in pixels)/len(pixels) for k in range(3)]+[1.]
        q=folder/"request.json";save(q,[dict(id=0,bary=[.5,.25,.25])])
        pred=json.loads(subprocess.check_output([binary,"probe",path,q]))[0]["rgba_linear"]
        qa=Raw(path).color(0,0,[0],np.array([[.5,.25,.25]]))[0]
        results.append(dict(name=name,sha=digest(path),source_uv=center.tolist(),expected_uv=expected,pixels=pixels,
                            expected=reference,native=pred,oracle=qa.tolist(),error=float(max(abs(qa-reference).max(),np.max(np.abs(np.array(pred)-reference))))))
    save(folder/"results.json",results);failed=[r["name"] for r in results if r["error"]>1e-7]
    if legacy:assert any(n in failed for n in ["quarter","oblique","combined"])
    else:assert not failed,failed
    print(folder.name,len(results),"controls; divergent:",failed)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);p.add_argument("binary",type=Path)
    p.add_argument("--holdout",action="store_true");p.add_argument("--legacy",action="store_true")
    a=p.parse_args();run(a.folder,a.binary,a.holdout,a.legacy)
