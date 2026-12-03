"""Author linear data with known formulas, then run the native caster and two-light visual QA."""

import argparse
import copy
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fixtures import fixture, decode_glb, save as write_glb, view, accessor, png_bytes
from oracle import Raw, digest, save
from study import one, NATIVE
from pbr.qa import decoded, effective, CHANNELS


def generate(path, mode, holdout=False, shape=None):
    panel = mode == "panel"
    fixture(path, shape or ("panel" if panel else "triangle"), holdout)
    d, b = decode_glb(path)
    b = bytearray(b)
    x, y = np.meshgrid(np.arange(8), np.arange(8))
    g = (118 - 4 * y if holdout else 40 + 5 * x) if mode != "constant" else np.full((8, 8), 101)
    r = 30 + 6 * x if holdout else 190 - 4 * y
    blue = (
        np.where((y if holdout else x) >= 4, 245, 11)
        if mode == "mask"
        else np.full((8, 8), 161 if holdout else 77)
    )
    if shape:
        blue = np.where(y >= 4, 255, 0)
    buf = np.stack([r, g, blue, np.full((8, 8), 255)], axis=2).astype(np.uint8)

    def image_texture(data):
        im = len(d["images"])
        d["images"].append(dict(mimeType="image/png", bufferView=view(d, b, png_bytes(data))))
        k = len(d["textures"])
        d["textures"].append(dict(source=im, sampler=len(d["samplers"]) - 1))
        return k

    d["samplers"].append(dict(minFilter=9729, magFilter=9729, wrapS=33071, wrapT=33071))
    texture = image_texture(buf)
    split = mode in ("split", "panel")
    occ = texture
    if mode == "split":
        other = buf.copy()
        other[:, :, 1:3] = 255  # unused poison G/B
        occ = image_texture(other)
    for i, m in enumerate(d["materials"]):
        pbr = m["pbrMetallicRoughness"]
        pbr.pop("baseColorTexture", None)
        pbr["baseColorFactor"] = [0.68, 0.42, 0.19, 1]
        pbr.update(roughnessFactor=0.61 + i * 0.11, metallicFactor=0.75 if not holdout else 0.84)
        if mode != "constant":
            pbr["metallicRoughnessTexture"] = dict(index=texture)
        m["occlusionTexture"] = dict(index=occ, strength=0.47 + 0.1 * i)
        if split:
            m["occlusionTexture"]["extensions"] = {
                "KHR_texture_transform": {
                    "texCoord": 1,
                    "offset": [0.12, 0.04],
                    "scale": [0.6, 0.55],
                    "rotation": 0.18 if not holdout else -0.33,
                }
            }
            d["extensionsUsed"] = ["KHR_texture_transform"]
        if mode == "unsupported":
            m["normalTexture"] = dict(index=texture)
    for prim in d["meshes"][0]["primitives"]:
        if split and "TEXCOORD_1" not in prim["attributes"]:
            prim["attributes"]["TEXCOORD_1"] = accessor(d, b, [[0.22, 0.5], [0.55, 0.4], [0.2, 0.7]])
    write_glb(path, d, b)


def landmark(path, mode, hold):
    obj = Raw(path)
    weights = np.array([[0.5, 0.25, 0.25]])
    tri = [0]
    _, attrs, mat = obj.primitive(0, 0)
    for name in CHANNELS:
        u, v = weights[0] @ attrs["TEXCOORD_0"][0]
        x, y = np.clip(np.array([u, v]) * 8 - 0.5, 0, 7)
        m = obj.d["materials"][mat]
        if name == "occlusion":
            if mode in ("panel", "split"):
                uv = weights[0] @ attrs["TEXCOORD_1"][0]
                u, v = uv * [0.6, 0.55]
                a = -0.33 if hold else 0.18
                x, y = np.clip(
                    (
                        np.array(
                            [0.12 + u * np.cos(a) + v * np.sin(a), 0.04 - u * np.sin(a) + v * np.cos(a)]
                        )
                        * 8
                    )
                    - 0.5,
                    0,
                    7,
                )
            expected = (30 + 6 * x if hold else 190 - 4 * y) / 255
        elif mode == "constant":
            expected = 1.0
        elif name == "roughness":
            expected = (118 - 4 * y if hold else 40 + 5 * x) / 255.0
        elif mode == "mask":
            coord = y if hold else x
            expected = (11 + 234 * np.clip(coord - 3, 0, 1)) / 255.0
        else:
            expected = (161 if hold else 77) / 255.0
        got = decoded(obj, 0, 0, tri, weights, name)[0]
        assert abs(got - expected) < 1e-8, (name, got, expected)


def main(folder, hold):
    folder.mkdir(parents=True)
    results = {}
    for mode in ("packed", "split", "mask") if hold else ("constant", "packed", "split", "panel", "mask"):
        path = folder / (mode + ".glb")
        generate(path, mode, hold)
        landmark(path, mode, hold)
        result = one(path, path, folder / mode, "new", 128, linear_pbr=True)
        if mode in ("packed", "split", "constant"):
            assert result["published"], (mode, result["violations"])
        if "linear_pbr" in result:
            obj = Raw(folder / mode / "stage/candidate.glb")
            mat = obj.d["materials"][0]
            occ = mat["occlusionTexture"]["index"]
            mr = mat["pbrMetallicRoughness"].get("metallicRoughnessTexture", {}).get("index")
            if mr is not None:
                assert (mr == occ) == (mode not in ("panel", "split"))
        results[mode] = {
            "published": result["published"],
            "violations": result["violations"],
            "sha": result.get("verified_sha"),
            "linear": result.get("linear_pbr"),
            "lighting": result.get("alternate_lighting", {}).get("passed"),
        }
        print(mode, result["published"], result["violations"], flush=True)
    if not hold:
        path = folder / "unsupported.glb"
        generate(path, "unsupported")
        plan = folder / "veto.json"
        save(
            plan,
            dict(
                linear_pbr=True, source_sha=digest(path), target_sha=digest(path), size=64, strategy="new"
            ),
        )
        dest = folder / "veto"
        proc = subprocess.run([NATIVE, "cast", path, path, plan, dest], capture_output=True, text=True)
        assert (
            proc.returncode == 2
            and "unsupported_material_channel" in proc.stderr
            and not (dest / "candidate.glb").exists()
        )
        results["unsupported"] = proc.stderr.strip()
        for kind in ("between", "far", "near"):
            paths = []
            for shape in ("wall", kind):
                p = folder / (kind + "-" + shape + ".glb")
                generate(p, "packed", shape=shape)
                paths.append(p)
            src, target = paths
            # near shares the nearer sheet, between is ambiguous, far has no source.
            packet = folder / (kind + ".json")
            save(
                packet,
                dict(
                    linear_pbr=True,
                    project=True,
                    size=64,
                    strategy="reuse",
                    source_sha=digest(src),
                    target_sha=digest(target),
                ),
            )
            stage = folder / (kind + "-map")
            q = subprocess.run([NATIVE, "cast", src, target, packet, stage], capture_output=True, text=True)
            report = json.loads((stage / "cast.json").read_text())
            states = report["primitives"][0]["states"]
            if kind != "near":
                assert (
                    q.returncode == 4
                    and states[3 if kind == "between" else 4] > 0
                    and not (stage / "candidate.glb").exists()
                )
            else:
                assert q.returncode == 0 and states[2] > 0
                from pbr.qa import evaluate

                # Only a provenance test: target UV has different meaning; do not publish this projection.
                doc = Raw(stage / "candidate.glb")
                mat = doc.d["materials"][0]
                tex = doc.d["textures"][mat["pbrMetallicRoughness"]["metallicRoughnessTexture"]["index"]]
                image = doc.image(tex["source"])[0]
                from check import DT

                mapping = np.fromfile(stage / "p0.map", DT).reshape(64, 64)
                good = mapping["state"] == 2
                assert np.all(mapping["source"][good] < 2) and np.all(image[good, 2] == 0)
            results[kind] = dict(
                states=states, accepted_mapping=report["accepted_mapping"], published=False
            )
    save(folder / "summary.json", results)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--holdout", action="store_true")
    a = p.parse_args()
    main(a.folder, a.holdout)
