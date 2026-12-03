"""Constant UV removes projection, screen footprint, atlas and transform from the filter-order test."""

from pathlib import Path
import sys
from ab import accessor, decode_glb, write_glb, view, png_bytes
from fixtures import fixture
from oracle import linear, save
import numpy as np
from PIL import Image


def generate(d):
    d.mkdir()
    witness = np.array([[[0, 0, 0, 255], [255, 255, 255, 255]]] * 2, dtype="uint8")
    for case in ("image", "linear_reference", "encoded_reference"):
        p = d / (case + ".glb")
        fixture(p, "triangle", True)
        doc, blob = decode_glb(p)
        b = bytearray(blob)
        a = doc["meshes"][0]["primitives"][0]["attributes"]
        a["TEXCOORD_0"] = accessor(doc, b, [[0.5, 0.25]] * 3)
        doc["samplers"][0].update(magFilter=9729, minFilter=9729, wrapS=33071, wrapT=33071)
        doc["images"][0] = dict(bufferView=view(doc, b, png_bytes(witness)), mimeType="image/png")
        if case != "image":
            pbr = doc["materials"][0]["pbrMetallicRoughness"]
            pbr.pop("baseColorTexture")
            factor = 0.5 if case == "linear_reference" else float(linear(0.5))
            pbr["baseColorFactor"] = [factor, factor, factor, 1]
        write_glb(p, doc, b)


def collect(d):
    data = {}
    for version in ("current", "lts"):
        group = {}
        for case in ("image", "linear_reference", "encoded_reference"):
            p = np.asarray(Image.open(d / version / (case + ".png")))
            group[case] = np.median(p[p[:, :, 3] == 255, :3], axis=0).tolist()
        data[version] = group
    save(d / "filter-order.json", data)
    print(data)


if __name__ == "__main__":
    (generate if sys.argv[1] == "generate" else collect)(Path(sys.argv[2]))
