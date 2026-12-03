"""Independent stdlib verifier for a portable v13 report; run without -O."""

import csv
import hashlib
import json
from pathlib import Path
import struct
import sys
import zlib


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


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


def verify(root):
    if not __debug__:
        raise RuntimeError("Run without Python -O")

    def data(name):
        return read(root / name)

    manifest = data("reports/digests.json")
    for name, h in manifest.items():
        path = (root / name).resolve()
        assert root.resolve() in path.parents and hashlib.sha256(path.read_bytes()).hexdigest() == h, name
    corpus = data("reports/corpus-inventory.json")["models"]
    identities = data("reports/source-identity.json")
    assert len(corpus) == len(identities) == 26
    assert {r["sha256"] for r in corpus} == {r["after"] for r in identities if r["before"] == r["after"]}
    with (root / "benchmarks/corpus-summary.csv").open() as f:
        assert len(list(csv.DictReader(f))) == 26
    assert all(
        len(r["materials"]) == 1 and list(r["materials"][0]["bindings"]) == ["baseColorTexture"]
        for r in corpus
    )
    assert (
        sum(r["instance_triangles"] > 8192 for r in corpus) == 25
        and sum(r["instance_triangles"] > 12288 for r in corpus) == 2
    )
    selected = data("reports/selection.json")
    real = data("benchmarks/real-world.json")
    mat = data("reports/material-qa.json")
    g = data("reports/geometry-qa.json")
    v = data("reports/visual-qa.json")
    controller = data("reports/strategy.json")
    assert len(selected) == 4 and sum(s["split"] == "validation" for s in selected) == 2
    assert len({s["sha256"] for s in selected}) == 4
    assert sum(len(r["variants"]) for r in real.values()) == 16
    assert {n: r["selected"] for n, r in controller["real"].items()} == {
        "stump": "REJECT",
        "rock-3": "REUSE",
        "bottle-3": "RETAIN_ORIGINAL",
        "carpet-1": "REJECT",
    }
    assert set(controller["controls"].values()) == {
        "REUSE",
        "REPROJECT",
        "REPACK",
        "RETAIN_ORIGINAL",
        "REJECT",
    }
    for name, r in real.items():
        original = r["original"]
        assert original["cost"]["file"] == original["bytes"]
        probes = mat[name]["source_probe"]
        error = max(abs(a - b) for x in probes["samples"] for a, b in zip(x["native"], x["expected"]))
        assert (
            len(probes["samples"]) == 64
            and error <= 2.61e-6
            and abs(error - probes["error_linear_rgba"]["max"]) < 1e-13
        )
        for case, observed in r["variants"].items():
            native = observed["native"]
            qa = mat[name]["casts"][case]
            gates = qa["sampled_surface_rgb"]
            assert qa["artifact_sha"] == observed["cost"]["sha"]
            assert (
                sum(native["states"]) == native["size"] ** 2
                and sum(native["states"][1:3]) == qa["valid_texels"]
            )
            assert not observed["published"] and observed["violations"]
            assert (
                gates["max"] > 0.08
                and abs(max(c["rgb"]["max"] for c in qa["chart_statistics"].values()) - gates["max"]) < 1e-12
            )
            assert g[name]["casts"][case]["geometry_corner_positions_match"]
        assert v[name]["casts"]["new512"]["mae"] <= 0.04
        if r["accepted"]:
            lod = r["accepted"][0]
            assert lod["sha256"] == r["lod_cost"]["sha"] and r["identity_of_all_material_bindings"]
    rock = real["rock-3"]
    assert (
        rock["original"]["triangles"] == 10530
        and rock["accepted"][0]["triangles"] == 9476
        and not rock["accepted"][0]["fallback"]
    )
    assert rock["variants"]["optimized512"]["native"]["states"][3:5] == [6, 43]
    assert real["bottle-3"]["accepted"][0]["fallback"]
    formats = data("reports/real-gltf-validator.json")
    assert len(formats) == 11 and all(not r["errors"] and not r["warnings"] for r in formats)
    assert rock["lod_cost"]["sha"] in {r["sha"] for r in formats if r["variant"] == "production_LOD0"}
    assert len(data("benchmarks/phase-timing.json")) == 4
    renderer = data("reports/renderer.json")["assets"]
    for n in ("TextureTransformTest", "TextureTransformMultiTest"):
        m = renderer[n + "/" + n + ".gltf"]["metrics"]
        assert (
            m["correct"]["changed"] == 0
            and m["reversed"]["mean_rgb8"] > 3
            and m["correct"]["pixels"] > 100000
        )
    for n in ("signed.glb", "positive.glb"):
        m = renderer[n]["metrics"]
        assert m["correct"]["mean_rgb8"] > 12 and m["scale_after_rotation"]["mean_rgb8"] < 0.001
    from collections import Counter

    for name, model, case in (
        ("stump", "stump", "new512"),
        ("rock-3", "rock-3", "new512"),
        ("rock-3", "rock-3", "optimized512"),
        ("bottle-3", "bottle-3", "new512"),
        ("carpet-1", "carpet-1", "new512"),
    ):
        bitmap, lanes = png(root / f"comparisons/states-{name}-{case}.png")
        counts = Counter(b"".join(bitmap))
        assert (
            lanes == 1 and [counts[i] for i in range(7)] == real[model]["variants"][case]["native"]["states"]
        )
    for asset, key in (
        ("TextureTransformTest", "TextureTransformTest/TextureTransformTest.gltf"),
        ("signed", "signed.glb"),
    ):
        original, lanes = png(root / f"comparisons/webgl-{asset}-0.png")
        assert lanes == 4
        for i, comparison in enumerate(("correct", "reversed", "scale_after_rotation"), 1):
            trial, channels = png(root / f"comparisons/webgl-{asset}-{i}.png")
            assert channels == 4
            count = changed = total = 0
            for row, other in zip(original, trial):
                for j in range(0, len(row), 4):
                    if row[j + 3] and other[j + 3]:
                        count += 1
                        delta = sum(abs(row[j + k] - other[j + k]) for k in range(3))
                        changed += bool(delta)
                        total += delta
            observed = renderer[key]["metrics"][comparison]
            assert count == observed["pixels"] and changed == observed["changed"]
            assert abs(total / (3 * count) - observed["mean_rgb8"]) < 1e-12
    pbr = data("benchmarks/pbr-validation.json")
    dev = data("benchmarks/pbr-dev.json")
    assert len(pbr) == 3 and sum(isinstance(r, dict) and r.get("published", False) for r in dev.values()) == 5
    assert {r["source"] for r in pbr.values()}.isdisjoint(
        {r["source"] for r in dev.values() if isinstance(r, dict) and r.get("published")}
    )
    for obj in pbr.values():
        assert obj["published"] and obj["second"]["passed"] and obj["cost"]["sha"] == obj["sha"]
        for prim in obj["linear"]["primitives"]:
            assert prim["coverage"] == 1
            for n, q in prim["channels"].items():
                assert q["stored_max"] <= 0.5 / 255 + 1e-5
                assert all(
                    v["max"] <= 1 / 255 + 1e-5 and v["p95"] <= 0.5 / 255 + 1e-5
                    for v in [q["surface"], q["edge"], *q["chart"].values()]
                )
                assert not q["threshold_flips"]
    rows, n = png(root / "comparisons/pbr-linear-atlas.png")
    landmarks = data("reports/pbr-landmarks.json")
    for pt in landmarks:
        u, v = (min(7, max(0, c * 8 - 0.5)) for c in pt["uv"])
        x, y = pt["pixel"]
        actual = rows[y][n * x : n * x + 3]
        assert max(abs(a - b) for a, b in zip(actual, [30 + 6 * u, 118 - 4 * v, 161])) <= 0.5 + 255e-5
    clean = data("reports/pbr-cleanup.json")
    assert clean["parent_sha"] == pbr["packed"]["sha"] and clean["before"]["file"] > clean["after"]["file"]
    assert clean["validator"]["errors"] == 0 and set(clean["swapped"]) == {
        "linear_roughness",
        "linear_metallic",
    }
    regress = data("reports/regressions.json")
    assert [r["triangles"] for r in regress["lods"]["staged"]["accepted"]][:2] == [23454, 20754]
    assert regress["lods"]["independent"]["accepted"][0]["triangles"] == 23454
    assert [regress["webp"][s]["file"] for s in "ABC"] == [60664, 138216, 137828]
    assert not regress["nearest_override"]["published"] and regress["shell"][1]["new_forbidden"] == 0
    sheets = [s for s in regress["sheets"].values() if isinstance(s, dict) and "states" in s]
    assert [sum(r["states"][i] for r in sheets) for i in (2, 3, 4)] == [12544, 9408, 3136]
    assert all(r["wrong_sheet_ids"] == r["wrong_colors"] == 0 for r in sheets)
    print(
        f"PASS: {len(manifest)} digests, 26 source identities, 256 source probes, 16 real vetoes, 5 strategies, 3 PBR holdouts, {len(landmarks)} raw ORM landmarks, five decoded state masks, two WebGL framebuffer comparisons and regressions."
    )


if __name__ == "__main__":
    verify(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
