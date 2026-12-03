"""Eliminate the sole active texture transform into float32 UV, retaining its image and all factors."""

from pathlib import Path
import sys
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from oracle import Raw
from fixtures import accessor, save, decode_glb


def flatten(source, dest, mode="normative"):
    obj = Raw(source)
    d, b = decode_glb(source)
    b = bytearray(b)
    assert len(d["materials"]) == 1 and len(d["meshes"]) == 1 and len(d["meshes"][0]["primitives"]) == 1
    m = d["materials"][0]
    p = m["pbrMetallicRoughness"]
    assert (
        not ({"normalTexture", "occlusionTexture", "emissiveTexture", "extensions"} & m.keys())
        and "metallicRoughnessTexture" not in p
    )
    bind = p["baseColorTexture"]
    t = bind["extensions"].pop("KHR_texture_transform")
    assert not bind["extensions"]
    del bind["extensions"]
    at = d["meshes"][0]["primitives"][0]["attributes"]
    i = 0 if mode == "ignore" else t.get("texCoord", bind.get("texCoord", 0))
    u = obj.acc(at["TEXCOORD_" + str(i)]).astype(float)
    ang = t.get("rotation", 0) * (-1 if mode == "opposite" else 1)
    c, s = np.cos(ang), np.sin(ang)
    rotation = np.array([[c, -s], [s, c]])
    scale = t.get("scale", [1, 1])
    q = (u @ rotation * scale if mode == "after" else (u * scale) @ rotation) + t.get("offset", [0, 0])
    at["TEXCOORD_0"] = accessor(d, b, q)
    bind["texCoord"] = 0
    for k in ("extensionsUsed", "extensionsRequired"):
        if "KHR_texture_transform" in d.get(k, []):
            d[k].remove("KHR_texture_transform")
        if d.get(k) == []:
            del d[k]
    save(dest, d, b)


if __name__ == "__main__":
    flatten(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
