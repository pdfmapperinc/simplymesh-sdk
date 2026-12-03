"""Procedural GLBs. The evaluation path reads raw glTF accessors independently."""

import io
from pathlib import Path
import sys
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from fixture import decode_glb, encode_glb, grid


def png_bytes(a):
    out = io.BytesIO()
    Image.fromarray(a).save(out, format="PNG")
    return out.getvalue()


def view(d, b, data, target=None):
    b.extend(b"\0" * (-len(b) % 4))
    v = dict(buffer=0, byteOffset=len(b), byteLength=len(data))
    if target:
        v["target"] = target
    index = len(d["bufferViews"])
    d["bufferViews"].append(v)
    b.extend(data)
    return index


def save(path, d, b):
    d["buffers"] = [{"byteLength": len(b)}]
    path.write_bytes(encode_glb(d, b))


def accessor(d, b, values, indices=False, position=False):
    a = np.array(values, dtype="<u4" if indices else "<f4")
    count = len(a)
    shape = "SCALAR" if indices else "VEC" + str(a.shape[1])
    j = dict(
        bufferView=view(d, b, a.tobytes(), 34963 if indices else 34962),
        componentType=5125 if indices else 5126,
        type=shape,
        count=count,
    )
    if position:
        j.update(min=a.min(axis=0).tolist(), max=a.max(axis=0).tolist())
    d["accessors"].append(j)
    return len(d["accessors"]) - 1


def pixels(which, val):
    y, x = np.indices((8, 8))
    dark = 26 + 8 * int(val)
    if which == 0:
        rgb = [105 + 10 * x, 44 + 6 * y, dark + 2 * x]
    else:
        rgb = [dark + 2 * y, 80 + 11 * y, 80 + 6 * x]
    return np.stack([*rgb, np.full_like(x, 255)], axis=2).astype("uint8")


def quad(x0, x1, z=0):
    return [[x0, -0.45, z], [x1, -0.45, z], [x1, 0.45, z], [x0, 0.45, z]]


UV = [[0, 0], [1, 0], [1, 1], [0, 1]]


def charts(a, b):
    return [[a, 0.1], [b, 0.1], [b, 0.9], [a, 0.9]]


def fixture(path, case, val):
    base = dict(
        asset={"version": "2.0"},
        scene=0,
        scenes=[{"nodes": [0]}],
        nodes=[{"mesh": 0}],
        meshes=[{"primitives": []}],
        bufferViews=[],
        accessors=[],
        images=[],
        samplers=[],
        textures=[],
        materials=[],
    )
    d = base
    b = bytearray()

    def material(i):
        arr = pixels(i, val)
        if case == "islands":
            arr[:, :4] = [255, 0, 0, 255]
            arr[:, 4:] = [0, 0, 255, 255]
        if case in ("wall", "between", "near", "far"):
            arr[:] = [255, 0, 0, 255]
            arr[:4] = [0, 0, 255, 255]
        if case == "mask":
            arr[:4, :, 3] = 0
        idx = view(d, b, png_bytes(arr))
        d["images"].append(dict(bufferView=idx, mimeType="image/png"))
        filt = 9728 if case in ("triangle", "wall", "between", "near", "far", "mask", "islands") else 9729
        d["samplers"].append(dict(magFilter=filt, minFilter=filt, wrapS=33648, wrapT=10497))
        d["textures"].append(dict(source=i, sampler=i))
        bind = dict(index=i)
        if case == "panel":
            bind["extensions"] = {
                "KHR_texture_transform": dict(
                    texCoord=1, offset=[0.115, 0.09], scale=[0.64, 0.68], rotation=0.10
                )
            }
            d["extensionsUsed"] = ["KHR_texture_transform"]
        pbr = dict(
            baseColorTexture=bind,
            baseColorFactor=[0.8, 0.9, 1.0, 1.0] if case == "panel" else [1, 1, 1, 1],
            metallicFactor=0.0,
            roughnessFactor=0.7,
        )
        m = dict(pbrMetallicRoughness=pbr, doubleSided=True)
        if case == "mask":
            m.update(alphaMode="MASK", alphaCutoff=0.5)
        if case == "blend":
            m.update(alphaMode="BLEND")
        if case == "pbr":
            m["normalTexture"] = {"index": i}
        d["materials"].append(m)

    material(0)

    def prim(pos, idx, uv, mat=0, uv1=None, tint=False):
        attrs = {"POSITION": accessor(d, b, pos, position=True), "TEXCOORD_0": accessor(d, b, uv)}
        if uv1 is not None:
            attrs["TEXCOORD_1"] = accessor(d, b, uv1)
        if tint:
            attrs["COLOR_0"] = accessor(
                d, b, [[0.6 + 0.06 * (i % 4), 0.85, 0.9, 1.0] for i in range(len(pos))]
            )
        d["meshes"][0]["primitives"].append(
            dict(attributes=attrs, indices=accessor(d, b, idx, True), material=mat)
        )

    if case == "panel":
        material(1)
        prim(
            quad(-1, -0.4) + quad(-0.4, 0.2),
            [0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7],
            charts(0.03, 0.44) + charts(0.56, 0.97),
            uv1=UV + [[1 - u, v] for u, v in UV],
            tint=True,
        )
        prim(quad(0.2, 0.9), [0, 1, 2, 0, 2, 3], charts(0.07, 0.93), 1, UV, True)
    elif case == "wall":
        pos = quad(-0.5, 0.5, 0) + quad(-0.5, 0.5, 0.046 if val else 0.035)
        prim(pos, [0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6], [[0.2, 0.2]] * 4 + [[0.2, 0.8]] * 4)
    elif case in ("between", "near", "far"):
        z = {"between": 0.031 if val else 0.025, "near": 0.006, "far": 1.0}[case]
        prim(quad(-0.5, 0.5, z), [0, 1, 2, 0, 2, 3], charts(0.05, 0.95))
    elif case == "overlap":
        prim(quad(-1, 0) + quad(0, 1), [0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7], UV + UV)
    elif case == "cube":
        pos = [
            [x, y, z] for z in (-0.5, 0.5) for x, y in [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
        ]
        quads = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        indices = [q[j] for q in quads for j in (0, 1, 2, 0, 2, 3)]
        prim(pos, indices, [[0.5 + 0.38 * x + 0.15 * z, 0.5 + 0.4 * y + 0.12 * z] for x, y, z in pos])
    elif case == "triangle":
        prim(
            [[-0.4, -0.4, 0], [0.6, -0.4, 0], [-0.4, 0.6, 0]],
            [0, 1, 2],
            [[0.125, 0.125], [0.625, 0.125], [0.125, 0.625]],
        )
    elif case == "islands":
        prim(
            quad(-1, -0.04) + quad(0.04, 1),
            [0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7],
            charts(0.04, 0.43) + charts(0.57, 0.96),
        )
    else:
        uv = UV
        if case == "tile":
            uv = [[2 * u, 2 * v] for u, v in UV]
        if case == "degenerate":
            uv = [[0, 0]] * 4
        if case == "tiny":
            uv = [[0.1001 + 0.0002 * u, 0.1001 + 0.0002 * v] for u, v in UV]
        prim(quad(-0.5, 0.5), [0, 1, 2, 0, 2, 3], uv)
    if case == "panel" and val:
        d["nodes"][0].update(scale=[1.15, 0.82, 1.3], rotation=[0, 0, 0.13052619222, 0.99144486137])
    if case == "instances":
        d["nodes"].append(
            dict(
                mesh=0,
                scale=[-1.4, 0.65, 1.3],
                translation=[1.65, 0.25, 0.1],
                rotation=[0, 0.2588190451, 0, 0.9659258263],
            )
        )
        d["scenes"][0]["nodes"].append(1)
    save(path, d, b)


def generate(root, split):
    dest = root / split
    dest.mkdir(parents=True, exist_ok=True)
    val = split == "validation"
    for case in (
        "triangle",
        "panel",
        "wall",
        "tile",
        "degenerate",
        "tiny",
        "mask",
        "instances",
        "islands",
        "blend",
        "pbr",
        "near",
        "far",
        "between",
        "overlap",
    ):
        fixture(dest / (case + ".glb"), case, val)
    grid(dest / "optimized-source.glb", size=20 if val else 16, curvature=0.0)
    d, blob = decode_glb(dest / "optimized-source.glb")
    b = bytearray(blob)
    d["images"][0] = dict(bufferView=view(d, b, png_bytes(pixels(1, val))), mimeType="image/png")
    save(dest / "optimized-source.glb", d, b)


if __name__ == "__main__":
    generate(Path(sys.argv[1]), sys.argv[2])
