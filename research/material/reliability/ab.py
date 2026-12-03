"""Single-factor controls on the immutable pass-through LOD. Only UV/image descriptors change."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fixtures import decode_glb, accessor, save as write_glb, png_bytes, view
from oracle import Raw, save, digest
import numpy as np


def variants(work):
    folder = work / "ab"
    folder.mkdir(parents=True, exist_ok=False)
    baseline = work / "regress/webp/result/LOD0.glb"
    raw = Raw(baseline)
    rows = {}
    for name in (
        "baseline",
        "png",
        "flat_ccw",
        "flat_opposite",
        "uv1",
        "flip_v",
        "rotation_zero",
        "scale_one",
        "offset_zero",
        "nearest",
        "explicit_linear",
    ):
        d, data = decode_glb(baseline)
        b = bytearray(data)
        bind = d["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]
        tex = d["textures"][bind["index"]]
        tf = bind["extensions"]["KHR_texture_transform"]
        attrs = d["meshes"][0]["primitives"][0]["attributes"]
        uv = raw.acc(attrs["TEXCOORD_0"]).copy()
        if name == "png":
            i = tex.pop("extensions")["EXT_texture_webp"]["source"]
            tex["source"] = i
            d["images"][i] = dict(bufferView=view(d, b, png_bytes(raw.image(i)[0])), mimeType="image/png")
            for key in ("extensionsUsed", "extensionsRequired"):
                d[key].remove("EXT_texture_webp")
        if name.startswith("flat"):
            # glTF T points down. In the published lower-left quadrant example +90 sends right to up.
            angle = tf["rotation"] * (-1 if name == "flat_ccw" else 1)
            phase = np.exp(1j * angle)
            scaled = uv * tf["scale"]
            z = (scaled[:, 0] + 1j * scaled[:, 1]) * phase
            uv = np.stack([z.real, z.imag], axis=1) + tf["offset"]
            attrs["TEXCOORD_0"] = accessor(d, b, uv)
            del bind["extensions"]
            for key in ("extensionsUsed", "extensionsRequired"):
                d[key].remove("KHR_texture_transform")
        if name == "uv1":
            attrs["TEXCOORD_1"] = attrs["TEXCOORD_0"]
            attrs["TEXCOORD_0"] = accessor(d, b, uv * 0.25)
            tf["texCoord"] = 1
        if name == "flip_v":
            uv[:, 1] = 1 - uv[:, 1]
            attrs["TEXCOORD_0"] = accessor(d, b, uv)
        if name == "rotation_zero":
            tf["rotation"] = 0.0
        if name == "scale_one":
            tf["scale"] = [1, 1]
        if name == "offset_zero":
            tf["offset"] = [0, 0]
        if name in ("nearest", "explicit_linear"):
            f = 9728 if name == "nearest" else 9729
            d["samplers"][0].update(magFilter=f, minFilter=f)
        path = folder / (name + ".glb")
        if name == "baseline":
            path.write_bytes(baseline.read_bytes())
        else:
            write_glb(path, d, b)
        obj = Raw(path)
        _, a, _ = obj.primitive(0, 0)
        assert np.array_equal(a["POSITION"], raw.primitive(0, 0)[1]["POSITION"])
        assert np.array_equal(obj.image(0)[0], raw.image(0)[0])
        rows[name] = dict(
            sha=digest(path),
            material=d["materials"],
            textures=d["textures"],
            samplers=d["samplers"],
            uv_sets=sorted(a),
            rgba_sha=__import__("hashlib").sha256(obj.image(0)[0].tobytes()).hexdigest(),
        )
    save(folder / "variants.json", rows)


if __name__ == "__main__":
    variants(Path(sys.argv[1]))
