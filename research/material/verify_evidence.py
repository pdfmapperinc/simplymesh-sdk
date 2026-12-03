"""Stdlib-only standalone checks for v11. Run from any directory with the archive path."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import zlib
from collections import Counter


def read(p):
    return json.loads(p.read_text())


def sha(b):
    return hashlib.sha256(b).hexdigest()


def linear(x):
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4


def png(path):
    b = path.read_bytes()
    assert b[:8] == b"\x89PNG\r\n\x1a\n"
    i = 8
    data = bytearray()
    while i < len(b):
        n, tag = struct.unpack_from(">I4s", b, i)
        s = b[i + 8 : i + 8 + n]
        assert zlib.crc32(tag + s) & 0xFFFFFFFF == struct.unpack_from(">I", b, i + 8 + n)[0]
        if tag == b"IHDR":
            w, h, depth, color, c, f, interlace = struct.unpack(">IIBBBBB", s)
            assert depth == 8 and c == f == interlace == 0
        if tag == b"IDAT":
            data += s
        i += 12 + n
    channels = {0: 1, 2: 3, 6: 4}[color]
    raw = zlib.decompress(data)
    stride = w * channels
    rows = []
    prev = bytearray(stride)
    for y in range(h):
        off = y * (stride + 1)
        kind = raw[off]
        r = bytearray(raw[off + 1 : off + 1 + stride])
        for j in range(stride):
            a = r[j - channels] if j >= channels else 0
            b = prev[j]
            c = prev[j - channels] if j >= channels else 0
            p = a + b - c
            ds = [abs(p - a), abs(p - b), abs(p - c)]
            f = [0, a, b, (a + b) // 2, [a, b, c][ds.index(min(ds))]][kind]
            r[j] = (r[j] + f) & 255
        rows.append(r)
        prev = r
    return rows, channels


def triangle(source_png):
    # Rebuild the entire original analytical triangle snapshot from known geometry and PNG.
    binary = bytearray()
    views = []
    acc = []

    def view(data, target=None):
        binary.extend(b"\0" * (-len(binary) % 4))
        v = dict(buffer=0, byteOffset=len(binary), byteLength=len(data))
        if target:
            v["target"] = target
        views.append(v)
        binary.extend(data)
        return len(views) - 1

    view(source_png)
    xyz = [-0.4, -0.4, 0, 0.6, -0.4, 0, -0.4, 0.6, 0]
    for values, fmt, width, typ in [
        (xyz, "f", 3, "VEC3"),
        ([0.125, 0.125, 0.625, 0.125, 0.125, 0.625], "f", 2, "VEC2"),
        ([0, 1, 2], "I", 1, "SCALAR"),
    ]:
        buf = struct.pack("<" + str(len(values)) + fmt, *values)
        a = dict(
            bufferView=view(buf, 34963 if fmt == "I" else 34962),
            componentType=5125 if fmt == "I" else 5126,
            type=typ,
            count=3,
        )
        if width == 3:
            v = struct.unpack("<9f", buf)
            a.update(min=[min(v[i::3]) for i in range(3)], max=[max(v[i::3]) for i in range(3)])
        acc.append(a)
    prim = dict(attributes={"POSITION": 0, "TEXCOORD_0": 1}, indices=2, material=0)
    doc = dict(
        asset={"version": "2.0"},
        scene=0,
        scenes=[{"nodes": [0]}],
        nodes=[{"mesh": 0}],
        meshes=[{"primitives": [prim]}],
        bufferViews=views,
        accessors=acc,
        images=[dict(bufferView=0, mimeType="image/png")],
        samplers=[dict(magFilter=9728, minFilter=9728, wrapS=33648, wrapT=10497)],
        textures=[dict(source=0, sampler=0)],
        materials=[
            dict(
                pbrMetallicRoughness=dict(
                    baseColorTexture=dict(index=0),
                    baseColorFactor=[1, 1, 1, 1],
                    metallicFactor=0.0,
                    roughnessFactor=0.7,
                ),
                doubleSided=True,
            )
        ],
        buffers=[{"byteLength": len(binary)}],
    )
    meta = json.dumps(doc, separators=(",", ":")).encode()
    meta += b" " * (-len(meta) % 4)
    binary += b"\0" * (-len(binary) % 4)
    return sha(
        struct.pack("<4sIII4s", b"glTF", 2, 28 + len(meta) + len(binary), len(meta), b"JSON")
        + meta
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )


def verify(root):
    if not __debug__:
        raise RuntimeError("Verification requires Python assertions enabled")
    for rel, d in read(root / "reports/digests.json").items():
        assert sha((root / rel).read_bytes()) == d, rel
    samples = read(root / "reports/map-samples.json")
    img = root / "comparisons"
    for split in ("development", "validation"):
        controls = read(root / ("reports/" + split + "-controls.json"))
        manual = controls["manual"]
        tex = img / (split + "-triangle-source.png")
        assert triangle(tex.read_bytes()) == manual["key"]["snapshot"]
        uv = [sum(w * t[k] for w, t in zip(manual["bary"], manual["corner_uv"])) for k in (0, 1)]
        assert max(abs(t - 0.225) for t in uv) < 1e-12
        x, y = (math.floor(t * 8) for t in uv)
        r, c = png(tex)
        rgba = r[y][x * c : (x + 1) * c]
        assert list(rgba) == manual["expected_srgb"]
        assert (
            max(abs(linear(byte / 255) - v) for byte, v in zip(rgba[:3], manual["observed_linear"])) < 1e-12
        )
        assert (
            controls["between"]["sample"]["first_hypothesis"]
            != controls["between"]["sample"]["other_hypothesis"]
        )
        assert controls["far"]["sample"]["first_hypothesis"] == -1
    rows = read(root / "benchmarks/validation.json")
    assert all(rows[k]["published"] for k in ("A", "B", "C", "triangle", "islands", "mask"))
    assert (
        set(rows["webp"]["violations"]) == {"cycles", "local_surface_color"}
        and not rows["webp"]["published"]
    )
    for k, row in rows.items():
        for p in row["cast"]["primitives"]:
            name = k + "-" + p["stem"]
            before, _ = png(img / (name + "-before.png"))
            after, _ = png(img / (name + "-after.png"))
            counts = Counter(b"".join(after))
            assert [counts[i] for i in range(7)] == p["states"]
            assert all(
                a == (0 if b == 5 else b) for old, new in zip(before, after) for a, b in zip(old, new)
            )
            atlas, c = png(img / (name + "-atlas.png"))
            for s in samples[name]:
                x, y = s["x"], s["y"]
                pix = s["pixel"]
                assert after[y][x] == pix["state"] and list(atlas[y][c * x : c * x + c]) == s["rgba"]
                assert (
                    s["source_key"]["snapshot"] == row["plan"]["source_sha"]
                    and s["target_key"]["snapshot"] == row["plan"]["target_sha"]
                )
                if pix["state"] == 1:
                    assert s["source_key"] == s["target_key"]
    for name, state in [("near", 2), ("between", 3), ("far", 4)]:
        mask, _ = png(img / (name + "-states.png"))
        tex, c = png(img / (name + "-rgba.png"))
        assert c == 4
        inside = 0
        for y, row in enumerate(mask):
            for x, v in enumerate(row):
                if v != state:
                    continue
                inside += 1
                assert list(tex[y][x * 4 : x * 4 + 4]) == ([0, 0, 255, 255] if state == 2 else [0] * 4)
        assert inside == 3016
    print(
        "Two source GLB hashes reconstructed, analytical UV and RGBA verified; all validation mask counts, padding transitions, recorded samples and 9048 thin-wall texels checked."
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=Path, nargs="?", default=Path(__file__).resolve().parents[1])
    verify(p.parse_args().archive)
