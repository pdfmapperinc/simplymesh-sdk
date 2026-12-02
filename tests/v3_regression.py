"""Exercise the native diagnostic, bounded provider and version boundary without Blender."""
import json
import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fixture import grid, position_mesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"benchmarks"))
from intersection_oracle import intersection


def synthetic_neck(path):
    # Five four-sided rings with a thin waist; a detached open triangle fixes
    # the asset scale. meshoptimizer 1.3 can produce four uses of one edge.
    points,faces = [],[]
    for j,(radius,z) in enumerate([(1,-1),(.65,-.5),(.004,0),(.65,.5),(1,1)]):
        for i in range(4):
            t = (i+.073*j)*math.tau/4
            points.append((radius*math.cos(t)*(1+.02*i),radius*math.sin(t),z+.013*radius*i))
        if j:
            for i in range(4):
                a=(j-1)*4+i
                b=(j-1)*4+(i+1)%4
                c,d=b+4,a+4
                faces.extend([(a,b,d),(b,c,d)] if (j+i)%3 else [(a,b,c),(a,c,d)])
    points.extend([(1900,0,0),(1900,1,0),(1900,0,1)])
    position_mesh(path,points,faces+[(20,21,22)])


def test_intersections():
    a = [(0,0,0),(4,0,0),(0,4,0)]
    for points, face, expected in [
        ([(1,-1,0)], (0,1,3), "shared_simplex"),
        ([(1,1,0)], (0,1,3), "coplanar_overlap"),
        ([(0,1,1)], (0,1,3), "shared_simplex"),
        ([(1,1,-1),(1,1,1),(2,1,0)], (3,4,5), "intersection_segment"),
        ([(0,0,1e-14),(4,0,1e-14),(0,4,1e-14)], (3,4,5), "disjoint"),
        ([(0,0,0),(0,-1,1),(-1,0,1)], (3,4,5), "point_contact"),
        ([(0,0,0),(2,0,0),(4,0,0)], (3,4,5), "degenerate"),
    ]:
        assert intersection(a+points,(0,1,2),face)==expected
        assert intersection(a+points,face,(0,1,2))==expected


def main(root,cli,worker):
    def run(cmd,expected=0):
        cp=subprocess.run(cmd,capture_output=True,text=True,timeout=30)
        assert cp.returncode==expected,(cp.returncode,cp.stderr,cmd)
    neck=root/"neck.glb"
    synthetic_neck(neck)
    for strategy in ["baseline","guarded"]:
        trace=root/(strategy+".json")
        run([cli,"diagnose",neck,"--strategy",strategy,"--out",trace])
        d=json.loads(trace.read_text())["primitives"][0]
        s=d["stages"]
        assert len(s)==8 and s["04_meshopt_input"]["nonmanifold_edges"]==0
        assert s["05_meshopt_output"]["nonmanifold_edges"]==1
        assert s["08_reimported"]["nonmanifold_edges"]==(1 if strategy=="baseline" else 0)
        assert d["output_defect_lineage"][0]["raw_output_incidence"]>2
    run([cli,"diagnose",neck,"--ratio","invalid","--out",root/"bad.json"],3)
    run([cli,"diagnose",neck,"--lod","4","--out",root/"bad.json"],3)
    source=root/"qa.glb"
    grid(source,size=24,curvature=.025)
    for mode in ["timeout","malformed","crash","cancel"]:
        channel=root/("channel-"+mode)
        channel.mkdir()
        out=root/mode
        cancel=root/("cancel-"+mode)
        cmd=[worker,"optimize",source,"--levels","1","--out",out,"--visual-channel",channel,
             "--visual-timeout","1" if mode=="timeout" else "10","--cancel-file",cancel]
        with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as process:
            try:
                deadline=time.monotonic()+15
                while not (channel/"request-1.json").exists() and process.poll() is None and time.monotonic()<deadline:
                    time.sleep(.02)
                assert (channel/"request-1.json").is_file()
                if mode=="malformed":
                    tmp=channel/"response.tmp"
                    tmp.write_text('{"protocol":1,"id":1,"phase":"selection","lod":0,"size":256,"comparisons":{}}')
                    tmp.replace(channel/"response-1.json")
                elif mode=="crash":
                    (channel/"stopped").touch()
                elif mode=="cancel":
                    cancel.touch()
                stdout,stderr=process.communicate(timeout=15)
            finally:
                if process.poll() is None:
                    process.kill()
        if mode=="cancel":
            assert process.returncode==130 and not out.exists()
        else:
            assert process.returncode==4 and not (out/"LOD0.glb").exists(),(mode,stdout,stderr)
            r=json.loads((out/"report.json").read_text())
            assert r["accepted_lods"]==[] and r["lod_candidates"][0]["reason"]=="VISUAL_PROVIDER_ERROR"
    out=root/"standalone"
    run([cli,"optimize",source,"--out",out,"--levels","1"],2)
    manifest=out/"manifest.json"
    data=json.loads(manifest.read_text())
    assert data["schema_version"]=="3.0" and data["lods"][0]["verification"]=="geometry_only"
    run([cli,"validate",manifest])
    data["schema_version"]="1.0"
    manifest.write_text(json.dumps(data))
    run([cli,"validate",manifest],3)
    # 0.1 could produce an empty partial. 0.2 introduced failed and fallback
    # while retaining 1.0. Neither historical meaning implies a rendered result.
    for status, levels in (("partial",[]),("failed",[]),("partial",[{"lod":0,"file":"LOD0.glb","triangles":2,
                                                        "bytes":200,"target_met":False,"fallback":True}])):
        manifest.write_text(json.dumps(dict(data, schema_version="1.0", status=status, lods=levels)))
        run([cli,"validate",manifest],3)
    data["schema_version"]="2.0"
    manifest.write_text(json.dumps(data))
    run([cli,"validate",manifest],3)
    data["schema_version"]="3.0"
    manifest.write_text(json.dumps(data))
    report=out/"report.json"
    data=json.loads(report.read_text())
    data["schema_version"]="1.0"
    report.write_text(json.dumps(data))
    run([cli,"validate",manifest],3)
    print("neck: 8 stages, guarded replay; AT04 exact pair goldens; provider timeout/crash/malformed/cancel; contract v1/v2")


if __name__=="__main__":
    test_intersections()
    with tempfile.TemporaryDirectory() as directory:
        main(Path(directory),*(Path(x).resolve() for x in sys.argv[1:]))
