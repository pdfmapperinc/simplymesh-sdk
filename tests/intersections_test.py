"""Compare production BVH pairs with exhaustive exact rational clipping on tiny meshes."""
import collections
import itertools
import json
import hashlib
import math
import random
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from fixture import decode_glb, encode_glb, grid, position_mesh
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from intersection_oracle import intersection

BASE = [(0,0,0), (4,0,0), (0,4,0)]
GOLDENS = [
    ("separated", [(0,0,1),(4,0,1),(0,4,1)], (3,4,5), "disjoint"),
    ("one vertex", [(-1,0,1),(0,-1,2)], (0,3,4), "shared_vertex"),
    ("one edge", [(0,1,1)], (0,1,3), "shared_edge"),
    ("beyond vertex", [(1,2,-1),(2,1,1)], (0,3,4), "proper_intersection"),
    ("fold past edge", [(2,1,0)], (0,1,3), "coplanar_overlap"),
    ("overlap", [(1,1,0),(5,1,0),(1,5,0)], (3,4,5), "coplanar_overlap"),
    ("coplanar separated", [(3,3,0),(5,3,0),(3,5,0)], (3,4,5), "disjoint"),
    ("coincident", BASE, (3,4,5), "coincident_triangles"),
    ("coincident with two shared IDs", [(0,4,0)], (1,0,3), "coincident_triangles"),
    ("near plane", [(0,0,2**-100),(4,0,2**-100),(0,4,2**-100)], (3,4,5), "disjoint"),
    ("near fold", [(2,1,2**-95)], (0,1,3), "shared_edge"),
    ("independent point", [(0,0,0),(-1,0,1),(0,-1,2)], (3,4,5), "point_contact"),
    ("independent crossing", [(1,-1,1),(1,2,-1),(1,2,1)], (3,4,5), "proper_intersection"),
    ("independent opposite edges", [(4,0,0),(0,0,0),(0,-2,0)], (3,4,5), "boundary_contact"),
    ("tangent edge tips", [(2,0,0),(1,-1,-1),(3,-1,1)], (3,4,5), "point_contact"),
]


def scan(cli, *paths, code=0):
    p = subprocess.run([cli,"intersections",*paths],capture_output=True,text=True,timeout=30)
    assert p.returncode == code, (p.returncode, p.stderr, p.stdout[:350])
    return json.loads(p.stdout)


def folded(path, n, gap):
    """Two curved skins connected by a side wall; the narrow clearance is intentional."""
    pts=[]
    faces=[]
    normals=[]
    for layer in (0,1):
        for y in range(n+1):
            for x in range(n+1):
                u=x/n
                pts.append((u,y/n,.018*math.sin(math.tau*u)*math.sin(math.pi*y/n)+gap*layer))
                dx=.018*math.tau*math.cos(math.tau*u)
                norm=math.sqrt(1+dx**2)
                normals.append(tuple(s*(1 if not layer else -1)/norm for s in (-dx,0,1)))
        start=layer*(n+1)**2
        for y in range(n):
            for x in range(n):
                a=start+y*(n+1)+x
                b=a+1
                c=a+n+1
                d=c+1
                faces.extend([(a,b,c),(b,d,c)] if not layer else [(a,c,b),(b,c,d)])
    stride=(n+1)**2
    for y in range(n):
        a=y*(n+1)
        b=a+n+1
        faces.extend([(a,b,a+stride),(b,b+stride,a+stride)])
    position_mesh(path,pts,faces)
    doc,buf=decode_glb(path)
    idx=len(buf)
    buf+=b''.join(struct.pack('<3f',*v) for v in normals)
    doc['bufferViews'].append(dict(buffer=0,byteOffset=idx,byteLength=12*len(pts),target=34962))
    doc['accessors'].append(dict(bufferView=2,componentType=5126,type='VEC3',count=len(pts)))
    doc['meshes'][0]['primitives'][0]['attributes']['NORMAL']=2
    doc['buffers'][0]['byteLength']=len(buf)
    path.write_bytes(encode_glb(doc,buf))

def controller(cli, root):
    file=root/"two_skin_shell.glb"
    folded(file,20,.00025)
    if len(sys.argv)>2:
        subprocess.run([sys.argv[2],file], check=True)
    digest=hashlib.sha256(file.read_bytes()).digest()
    out=root/"shell_result"
    p=subprocess.run([cli,"optimize",file,"--out",out,"--levels","1"],capture_output=True)
    assert p.returncode==2, p.stderr
    report=json.loads((out/"report.json").read_text())
    thin=json.loads((out/"protection.json").read_text())["thin_pairs_repaired_original_axis_gap"]
    assert len(thin)>=400 and all(0<row[5]<.001 for row in thin)
    candidates=report["lod_candidates"][0]["intersections"]
    assert candidates["LOD0-plan-0"]["native"]["new_forbidden"]>0
    selected,=report["accepted_lods"]
    assert selected["candidate_id"]!="LOD0-plan-0" and not selected["fallback"]
    assert candidates[selected["candidate_id"]]["decoded"]["status"]=="passed"
    assert hashlib.sha256(file.read_bytes()).digest()==digest
    gate=candidates[selected["candidate_id"]]
    if "face_lineage" in gate:
        gate["decoded_original"]["complete"]=False
        (out/"report.json").write_text(json.dumps(report))
        assert subprocess.run([cli,"validate",out/"manifest.json"],capture_output=True).returncode==3
        gate["decoded_original"]["complete"]=True
    gate["decoded"]["complete"]=False
    (out/"report.json").write_text(json.dumps(report))
    validation=subprocess.run([cli,"validate",out/"manifest.json"],capture_output=True)
    assert validation.returncode==3
    # Force the real production finding cap on one instanced triangle.
    # Even an exact-original fallback must not bypass the incomplete inventory.
    position_mesh(file,BASE,[(0,1,2)])
    doc,binary=decode_glb(file)
    doc["nodes"]=[{"mesh":0} for _ in range(365)]
    doc["scenes"][0]["nodes"]=list(range(365))
    file.write_bytes(encode_glb(doc,binary))
    out=root/"exhausted"
    p=subprocess.run([cli,"optimize",file,"--out",out,"--levels","1"],capture_output=True)
    assert p.returncode==4, p.stderr
    report=json.loads((out/"report.json").read_text())
    assert report["intersections"]["original"]["stop_reason"]=="finding_memory_limit"
    assert not report["accepted_lods"] and not list(out.glob("LOD*.glb"))
    assert report["lod_candidates"][0]["intersections"]["LOD0-original_compatible"]["status"]=="reference_unverified"


def main(cli, root):
    file = root / "fixture.glb"
    for name, extra, b, expected in GOLDENS:
        for rotation in range(3):
            for flip in [False, True]:
                a = (0,1,2)
                pair = [a[rotation:]+a[:rotation],b[::-1] if flip else b]
                position_mesh(file, BASE+extra, pair[::-1] if flip else pair)
                r = scan(cli,file)["original"]
                actual = next(iter(r["types"]), "disjoint")
                assert actual == expected, (name, expected, actual, rotation, flip)
    # Combinatorially closed octahedron. Pulling its tip through the underside
    # creates an intersection between faces 2 and 4 with no common vertex.
    pts=[(1,0,0),(0,1,0),(-1,0,0),(0,-1,0),(2,2,-2),(0,0,-1)]
    faces=[(i,(i+1)%4,4) for i in range(4)]+[((i+1)%4,i,5) for i in range(4)]
    position_mesh(file,pts,faces)
    closed=scan(cli,file)["original"]
    assert closed["confirmed"]==3 and any(
        row["type"]=="proper_intersection" and {row["id"][0][3],row["id"][1][3]}=={2,4}
        for row in closed["details"])
    for scale in [2**-80, 2**75]:
        pos = [tuple(x*scale for x in v) for v in BASE+[(1,1,-1),(1,1,1),(2,1,0)]]
        position_mesh(file,pos,[(0,1,2),(3,4,5)])
        assert scan(cli,file)["original"]["types"] == {"proper_intersection":1}
    position_mesh(file,BASE+[(1,1,-1),(1,1,1),(2,1,0)],[(0,1,2),(3,4,5)])
    doc,binary=decode_glb(file)
    doc["nodes"][0]["matrix"]=[-2,0,0,0, .25,.5,0,0, 0,.125,4,0, 32,-16,8,1]
    file.write_bytes(encode_glb(doc,binary))
    assert scan(cli,file)["original"]["types"]=={"proper_intersection":1}
    separated=root/"separate.glb"
    position_mesh(separated,BASE+[(1,1,2),(1,1,4),(2,1,3)],[(0,1,2),(3,4,5)])
    position_mesh(file,BASE+[(1,1,-1),(1,1,1),(2,1,0)],[(0,1,2),(3,4,5)])
    part_report=scan(cli,separated,file,code=4)["candidate"]
    assert part_report["new_uncertain"]==1 and part_report["new_forbidden"]==0
    position_mesh(file,BASE,[(0,1,1)])
    assert scan(cli,file)["original"]["degenerate_faces"] == 1

    # A topological disk folded across edge 0--1 is a manifold with boundary.
    # One defect moves from the left patch to the right with equal total count.
    clean, dirty, moved = [root/(s+".glb") for s in ["clean","dirty","moved"]]
    def panels(path, flags):
        points, faces = [], []
        for j,fold in enumerate(flags):
            pts = BASE+[(1,1 if fold else -1,0)]
            points.extend((x+12*j,y,z) for x,y,z in pts)
            faces.extend([tuple(i+4*j for i in f) for f in [(0,1,2),(1,0,3)]])
        position_mesh(path,points,faces)
    panels(clean,[False,False])
    panels(dirty,[True,False])
    panels(moved,[False,True])
    assert scan(cli,clean,dirty,code=4)["candidate"]["new_forbidden"]==1
    assert scan(cli,dirty,dirty)["candidate"]["remaining_source_forbidden"]==1
    r=scan(cli,dirty,moved,code=4)["candidate"]
    assert r["confirmed"]==1 and r["new_forbidden"]==1 and not r["remaining_source_forbidden"]

    # Replace a folded triangle inside the exact same occupied AABB. Same
    # face counts and shared edge, but the witness no longer has an exact origin.
    position_mesh(dirty,BASE+[(1,1,0)],[(0,1,2),(1,0,3)])
    position_mesh(moved,BASE+[(1,.875,0)],[(0,1,2),(1,0,3)])
    r=scan(cli,dirty,moved,code=4)["candidate"]
    assert r["confirmed"]==r["unmatched_forbidden"]==1 and r["new_forbidden"]==0
    assert r["remaining_source_forbidden"]==0

    grid(file,size=4,seam=True)
    seam=scan(cli,file)["original"]
    assert seam["semantic_unknown"]==seam["confirmed"]==0
    grid(file,size=4,two_materials=True)
    r=scan(cli,file)["original"]
    assert r["semantic_unknown"] and not r["confirmed"]
    assert any(x["id"][0][2]!=x["id"][1][2] for x in r["details"])
    # Same local triangles on two separate nodes. Their exact affine images
    # differ at a huge translation below its double-precision ULP.
    position_mesh(file,BASE,[(0,1,2)])
    doc,binary=decode_glb(file)
    doc["nodes"]=[{"mesh":0,"translation":[2**80,0,0]},
                  {"mesh":0,"matrix":[1,0,0,0, 0,1,0,0, 0,0,1,0, 2**80,0,0,1]}]
    doc["scenes"][0]["nodes"]=[0,1]
    file.write_bytes(encode_glb(doc,binary))
    assert scan(cli,file)["original"]["types"]=={"coincident_triangles":1}
    doc["nodes"][1]["matrix"][14]=2**-90
    file.write_bytes(encode_glb(doc,binary))
    assert not scan(cli,file)["original"]["semantic_unknown"]

    # Every nontrivial triangle pair checked by a different algorithm with
    # Fraction arithmetic. Random open soup uses independent topology IDs.
    counts=collections.Counter()
    for seed in [7321,9073,12143]:
        rng=random.Random(seed)
        pos=[]
        for i in range(16):
            x=rng.randrange(-7,8)
            pts=[(x+rng.randrange(-4,5),rng.randrange(-5,6),0 if seed==7321 else rng.randrange(-4,5)) for _ in range(3)]
            while intersection(pts,(0,1,2),(0,1,2))=="degenerate":
                pts[2]=(x+1,rng.randrange(-8,9),rng.randrange(1,4))
            pos.extend(pts)
        faces=[tuple(range(i,i+3)) for i in range(0,len(pos),3)]
        expected={}
        possible=0
        for i,j in itertools.combinations(range(len(faces)),2):
            points_a=[pos[k] for k in faces[i]]
            points_b=[pos[k] for k in faces[j]]
            possible+=all(max(min(a),min(b))<=min(max(a),max(b)) for a,b in zip(zip(*points_a),zip(*points_b)))
            verdict=intersection(pos,faces[i],faces[j])
            if verdict!="disjoint": expected[(i,j)]=verdict
        position_mesh(file,pos,faces)
        r=scan(cli,file)["original"]
        assert r["potential_pairs"]==possible==r["pair_tests"]
        assert not r["diagnostics_truncated"]
        actual={(row["id"][0][3],row["id"][1][3]):row["type"] for row in r["details"]}
        assert actual.keys()==expected.keys(), (seed, actual.keys() ^ expected.keys())
        aliases={"boundary_contact":"intersection_segment","proper_intersection":"intersection_segment",
                 "coincident_triangles":"coplanar_overlap"}
        assert all(aliases.get(v,v)==expected[k] for k,v in actual.items()), (seed,actual,expected)
        counts.update({"brute_pairs":120,"aabb_pairs":r["potential_pairs"],"intersecting_pairs":len(actual)})
    controller(cli,root)
    print("15 pair goldens x 6 permutations, exact scale/affine, seam, parts, preserved/moved/new defects")
    print(json.dumps(dict(counts,seeds=[7321,9073,12143]),sort_keys=True))


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(sys.argv[1]).resolve(),Path(tmp))
