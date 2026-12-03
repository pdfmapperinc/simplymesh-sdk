"""Download pinned public reference assets and author controlled nonuniform/override cases."""

import argparse
import json
import sys
import urllib.request
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reliability"))
from analytic import texture
from ab import decode_glb, write_glb, accessor, view, png_bytes
from fixtures import grid

REVISION = "e124e8d8d7330a5372bc2b4d00d39a4a9d7997ea"


def prepare(root):
    for name in ("TextureTransformTest", "TextureTransformMultiTest"):
        folder = root / name
        folder.mkdir(exist_ok=True)

        def fetch(file):
            if Path(file).name != file:
                raise ValueError("expected local resource")
            url = f"https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/{REVISION}/Models/{name}/glTF/{file}"
            (folder / file).write_bytes(urllib.request.urlopen(url, timeout=30).read())

        fetch(name + ".gltf")
        model = json.loads((folder / (name + ".gltf")).read_text())
        for buf in model["buffers"] + model["images"]:
            fetch(buf["uri"])
    for name, scale, angle in [
        ("signed", [-1.7, 1.2], 0.51),
        ("axis", [-1.7, 1.2], 0),
        ("uniform", [1.2, 1.2], 0.51),
        ("positive", [1.7, 1.2], 0.51),
    ]:
        p = root / (name + ".glb")
        grid(p, size=8)
        d, b = decode_glb(p)
        b = bytearray(b)
        attrs = d["meshes"][0]["primitives"][0]["attributes"]
        attrs["TEXCOORD_1"] = attrs["TEXCOORD_0"]
        attrs["TEXCOORD_0"] = accessor(d, b, np.zeros((d["accessors"][attrs["POSITION"]]["count"], 2)))
        d["images"][0]["bufferView"] = view(d, b, png_bytes(texture(True)))
        d["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["extensions"] = {
            "KHR_texture_transform": {
                "texCoord": 1,
                "scale": scale,
                "rotation": angle,
                "offset": [0.81, 0.02],
            }
        }
        d["extensionsUsed"] = ["KHR_texture_transform"]
        write_glb(p, d, b)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
