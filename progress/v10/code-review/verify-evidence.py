"""Verify a standalone v10 archive using Python's standard library only."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct

def encoded_digest(vertices, triangles):
    points = b"".join(struct.pack("<3f", *v) for v in vertices)
    indices = b"".join(struct.pack("<3I", *tri) for tri in triangles)
    binary = points + indices
    doc = dict(asset={"version": "2.0"}, scene=0, scenes=[{"nodes": [0]}],
               nodes=[{"mesh": 0}], meshes=[{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
               buffers=[{"byteLength": len(binary)}],
               bufferViews=[{"buffer": 0, "byteLength": len(points), "target": 34962},
                            {"buffer": 0, "byteOffset": len(points), "byteLength": len(indices), "target": 34963}],
               accessors=[{"bufferView": 0, "type": "VEC3", "componentType": 5126, "count": len(vertices),
                           "min": list(map(min, zip(*vertices))), "max": list(map(max, zip(*vertices)))},
                          {"bufferView": 1, "type": "SCALAR", "componentType": 5125, "count": 3 * len(triangles)}])
    meta = json.dumps(doc, separators=(",", ":")).encode()
    meta += b" " * (-len(meta) % 4)
    blob = (struct.pack("<4sII", b"glTF", 2, 28 + len(meta) + len(binary))
            + struct.pack("<I4s", len(meta), b"JSON") + meta
            + struct.pack("<I4s", len(binary), b"BIN\0") + binary)
    return hashlib.sha256(blob).hexdigest()



def subtract(a,b):
    return [x-y for x,y in zip(a,b)]


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def cross(a,b):
    return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])


def direct_winding(vertices,faces,q):
    relative=[subtract(v,q) for v in vertices]
    lengths=[math.sqrt(dot(v,v)) for v in relative]
    angles=[]
    for i,j,k in faces:
        a,b,c=relative[i],relative[j],relative[k]
        la,lb,lc=lengths[i],lengths[j],lengths[k]
        denominator=la*lb*lc+dot(a,b)*lc+dot(b,c)*la+dot(c,a)*lb
        angles.append(2*math.atan2(dot(a,cross(b,c)),denominator))
    return math.fsum(angles)/(4*math.pi)


def main(archive):
    def load(name):
        return json.loads((archive/name).read_text())
    results={r["split"]+"/"+r["case"]:r for r in load("benchmarks/synthetic.json")}
    fixtures=load("reports/synthetic-geometry.json")
    qa=load("reports/decoded-qa.json")
    assert len(results)==len(fixtures)==26
    probes=accepted=0
    for key,f in fixtures.items():
        r=results[key]
        vertices=f["truth_vertices"][:]
        faces=f["truth_faces"]
        assert encoded_digest(vertices,faces)==f["truth_sha"]
        for index,v in f["damaged_vertices"]:
            vertices[index]=v
        faces=f.get("input_faces",faces)
        assert encoded_digest(vertices,faces)==r["input_sha"]
        for q in r["probes"]:
            measured=direct_winding(vertices,faces,q["point"])
            assert abs(measured-q["w"])<1.e-8,(key,q,measured)
            probes+=1
        if not r["accepted"]:
            assert r["input_sha"]==r["output_sha"]
            continue
        report=qa[key]
        org=report["origins"]
        kept=[i for i in org["faces"] if i is not None]
        assert sorted(kept+org["removed"])==list(range(len(faces)))
        new_faces=dict(zip(org["new_region_faces"],f["patch"]["faces"]))
        assert set(new_faces)=={i for i,v in enumerate(org["faces"]) if v is None}
        vertices+=f["patch"]["vertices"]
        output=[faces[v] if v is not None else new_faces[i] for i,v in enumerate(org["faces"])]
        assert encoded_digest(vertices,output)==r["output_sha"]==report["output_sha"]
        assert report["intersection"]["effect"]["passed"] and report["visual"]["passed_sampled_views"]
        assert r["reevaluation"]["stale_plan_blocked"] and not report["rim_t_junctions"]
        accepted+=1
    for split in ("development","validation"):
        left,right=[split+"/"+x for x in ("authored_hole","missing_cap")]
        assert results[left]["input_sha"]==results[right]["input_sha"]
        assert fixtures[left]["truth_sha"]!=fixtures[right]["truth_sha"]
        assert not results[left]["accepted"] and not results[right]["accepted"]
    rr=load("reports/scoop-regions.json")
    assert len(rr["admissions"])==124 and len(rr["conflicts"])==54
    counts=[sum(x["sign_supported"] for x in rr["admissions"]),
            sum(x["boundary_supported"] for x in rr["admissions"]),
            sum(x["sign_supported"] and x["boundary_supported"] for x in rr["admissions"]),
            sum(not x["reasons"] for x in rr["admissions"])]
    assert counts==[20,45,8,0]
    print(f"{len(fixtures)*2} source/truth GLB hashes, {accepted} joined GLB hashes, "
          f"{len(fixtures)-accepted} unchanged outputs, {probes} independent solid-angle sums, "
          f"two ambiguous aperture pairs, 124 Scoop admissions and 54 conflicts verified.")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("archive",type=Path)
    main(p.parse_args().archive)
