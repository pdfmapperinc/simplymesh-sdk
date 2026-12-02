"""Position-only research meshes. Keep real single-node mesh placement during roundtrip."""
import json
import sys
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from fixture import decode_glb, encode_glb


def mesh(vertices, faces):
    return trimesh.Trimesh(vertices=np.asarray(vertices, dtype=np.float32),
                           faces=np.asarray(faces, dtype=np.int64), process=False)


def read(path):
    doc, binary = decode_glb(Path(path))
    primitive, = doc["meshes"][0]["primitives"]
    if len(doc["meshes"]) != 1 or set(primitive["attributes"]) != {"POSITION"}:
        raise ValueError("research adapter requires one position-only primitive")

    def accessor(index, columns):
        a = doc["accessors"][index]
        view = doc["bufferViews"][a["bufferView"]]
        dtype = np.dtype({5121:"u1",5123:"<u2",5125:"<u4",5126:"<f4"}[a["componentType"]])
        if a.get("normalized") or "sparse" in a:
            raise ValueError("unsupported research accessor")
        return np.ndarray((a["count"],columns), dtype=dtype, buffer=binary,
                          offset=view.get("byteOffset",0)+a.get("byteOffset",0),
                          strides=(view.get("byteStride",columns*dtype.itemsize),dtype.itemsize)).copy()

    return mesh(accessor(primitive["attributes"]["POSITION"],3), accessor(primitive["indices"],1).reshape(-1,3))


def write(path, model, template=None):
    vs = np.asarray(model.vertices, dtype="<f4")
    ix = np.asarray(model.faces, dtype="<u4")
    binary = vs.tobytes()+ix.tobytes()
    doc = dict(asset={"version":"2.0"}, scene=0, scenes=[{"nodes":[0]}], nodes=[{"mesh":0}])
    if template is not None:
        source,_ = decode_glb(Path(template))
        for k in ("scene","scenes","nodes"):
            if k in source:
                doc[k] = source[k]
    doc.update(meshes=[{"primitives":[{"attributes":{"POSITION":0},"indices":1}]}],
               buffers=[{"byteLength":len(binary)}],
               bufferViews=[{"buffer":0,"byteLength":vs.nbytes,"target":34962},
                            {"buffer":0,"byteOffset":vs.nbytes,"byteLength":ix.nbytes,"target":34963}],
               accessors=[{"bufferView":0,"type":"VEC3","componentType":5126,"count":len(vs),
                           "min":vs.min(0).tolist(),"max":vs.max(0).tolist()},
                          {"bufferView":1,"type":"SCALAR","componentType":5125,"count":ix.size}])
    Path(path).write_bytes(encode_glb(doc,binary))


def save(path, data):
    Path(path).write_text(json.dumps(data, indent=2, allow_nan=False)+"\n",encoding="utf-8")
