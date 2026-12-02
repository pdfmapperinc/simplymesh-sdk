"""Account for bytes in the supported, single-buffer static GLB adapter."""
import argparse
import json
import struct
from pathlib import Path

COMPONENT_BYTES = {5120:1,5121:1,5122:2,5123:2,5125:4,5126:4}
WIDTH = {"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4}


def layout(path):
    blob = path.read_bytes()
    json_size = struct.unpack_from("<I",blob,12)[0]
    raw = blob[20:20+json_size]
    text = raw.decode("utf-8")
    d = json.loads(text)
    decoder = json.JSONDecoder()
    end = decoder.raw_decode(text)[1]
    metadata = len(text[:end].encode("utf-8"))
    offset = text.index("{")+1
    material_json = 0
    while offset < end:
        while text[offset] in " \t\n\r,":
            offset += 1
        if text[offset] == "}":
            break
        key_start = offset
        key,offset = decoder.raw_decode(text,offset)
        offset = text.index(":",offset)+1
        while text[offset].isspace():
            offset += 1
        _,offset = decoder.raw_decode(text,offset)
        if key in {"materials","textures","samplers","images"}:
            material_json += len(text[key_start:offset].encode("utf-8"))
    totals = dict(container_headers=28,other_json=metadata-material_json,appearance_json=material_json,
                  json_padding=json_size-metadata,indices=0,positions=0,attributes=0,images=0)
    seen = {}
    for mesh in d["meshes"]:
        for p in mesh["primitives"]:
            if "indices" in p:
                seen[p["indices"]]="indices"
            for key,identifier in p["attributes"].items():
                seen[identifier]="positions" if key=="POSITION" else "attributes"
    for identifier,kind in seen.items():
        a=d["accessors"][identifier]
        totals[kind]+=a["count"]*WIDTH[a["type"]]*COMPONENT_BYTES[a["componentType"]]
    views = {i["bufferView"] for i in d.get("images",[]) if "bufferView" in i}
    totals["images"] = sum(d["bufferViews"][v]["byteLength"] for v in views)
    # The residual includes per-vertex stride, view/chunk padding and any unused binary bytes.
    totals["stride_padding_or_unused_bin"] = len(blob)-sum(totals.values())
    if totals["stride_padding_or_unused_bin"] < 0:
        raise ValueError("Overlapping accessors require a different accounting")
    return {"bytes":len(blob),"breakdown":totals, "accessors":[{k:a[k] for k in ("componentType","type","count")} for a in d["accessors"]]}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("files",nargs="+",type=Path)
    args=parser.parse_args()
    print(json.dumps([{"name":p.name,**layout(p)} for p in args.files],indent=2))
