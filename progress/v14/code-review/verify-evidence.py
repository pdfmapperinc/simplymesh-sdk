"""Standalone v14 evidence audit. Run with Python 3.9+ and assertions on."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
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
        raise RuntimeError("Run with assertions enabled")

    def data(name):
        return read(root / (name + ".json"))

    def raster(name):
        return png(root / "comparisons" / (name + ".png"))

    manifest = data("reports/digests")
    for name, h in manifest.items():
        f = (root / name).resolve()
        assert root in f.parents and hashlib.sha256(f.read_bytes()).hexdigest() == h, name
    ids = data("reports/source-identity")
    assert len({v["before"] for v in ids if v["before"] == v["after"]}) == len(ids) == 26
    sample = data("reports/sample-4113")
    assert sample["triangle"] == 4113 and sample["chart"] == 9
    fx, fy = [x * 512 - 0.5 for x in sample["target_uv"]]
    color = [0.0] * 4
    crop, channels = raster("sample-4113-raw")
    states, one = raster("baseline-states")
    assert channels == 4 and one == 1
    for tap in sample["taps"]:
        x, y = tap["x"], tap["y"]
        assert list(crop[y - 231][4 * (x - 125) : 4 * (x - 124)]) == tap["rgba8"]
        assert states[y][x] == tap["state"]
        w = (1 - abs(tap["x"] - fx)) * (1 - abs(tap["y"] - fy))
        assert abs(w - tap["weight"]) < 1e-12
        for j, c in enumerate(tap["rgba8"]):
            s = c / 255
            color[j] += w * (s if j == 3 else s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4)
    assert max(abs(x - y) for x, y in zip(color, sample["observed"])) < 1e-12
    bad = [p for p in sample["taps"] if p["state"] == 4]
    assert len(bad) == 1 and bad[0]["rgba8"] == [0] * 4 and abs(1 - bad[0]["weight"] - color[3]) < 1e-12
    spatial = data("reports/spatial-vetoes")
    assert len({tuple(x["pixel"]) for x in spatial}) == 49
    assert Counter(x["reason"] for x in spatial) == {"no_compatible_ray": 43, "competing_surface": 6}
    assert {tuple(v["pixel"]) for v in spatial} == {
        (x, y) for y, row in enumerate(states) for x, n in enumerate(row) if n in (3, 4)
    }
    for v in spatial:
        x, y = v["pixel"]
        assert states[y][x] == v["state"]
        assert v["ray_count"] == len(v["rays"]) and v["nearest_distance_m"] >= 0
        if v["state"] == 4:
            assert 0 < max(q["dot"] for q in v["rays"]) < 0.85
        else:
            assert v["state"] == 3 and len(v["rays"]) >= 2
    lineage = data("reports/lineage-audit")
    assert sum(x["count"] for x in lineage) == 49 and not any(
        v["also_identical_effective_corner_uv"] for v in lineage
    )
    a, b = data("reports/glb-size").values()
    for d in (a, b):
        assert sum(v["bytes"] for v in d["views"]) + d["alignment_or_unclaimed"] == d["bin_chunk"]
        assert d["header_and_chunk_headers"] + d["bin_chunk"] + d["json_chunk"] == d["file"]
    assert (
        b["file"] - a["file"]
        == sum(b["accessors"][k]["bytes"] - v["bytes"] for k, v in a["accessors"].items())
        + b["json_chunk"]
        - a["json_chunk"]
        == 51632
    )
    ladder = data("benchmarks/resolution-ladder")
    charts = data("benchmarks/charts")
    assert len(ladder) == 12
    for kind in "CE":
        assert len({ladder[f"{kind}-{n}-512-3"]["layout_sha"] for n in (512, 1024, 2048)}) == 1
        for n in (1024, 2048):
            assert ladder[f"{kind}-{n}-{n}-3"]["layout_sha"] != ladder[f"{kind}-{n}-512-3"]["layout_sha"]
    for k, v in ladder.items():
        assert (
            sum(v["states"]) == v["plan"]["size"] ** 2
            and not v["published"]
            and not v["independent_material_pass"]
        )
        assert (
            v["legacy"]["rgb"]["max"] > 0.08
            and abs(max(c["rgb"]["max"] for c in charts[k]) - v["legacy"]["rgb"]["max"]) < 1e-12
        )
        assert sum(c["valid"] for c in charts[k]) == sum(v["states"][1:3])
    assert ladder["E-512-512-3"]["candidate_sha"] == sample["artifact_sha"]
    assert abs(ladder["C-512-512-3"]["source_area"] - 2568965.25) < 0.01
    assert data("reports/effective-uv")["image_identical"]
    repack = data("benchmarks/repack")
    rows, ch = raster("lattice-landmarks")
    for i, (k, v) in enumerate(repack.items()):
        clean = v["clean"]
        cert = clean["certificate"]
        assert cert["candidate_sha"] == clean["sha"] and cert["required_taps"] == 2615101
        assert not (
            clean["new_forbidden"]
            or clean["new_uncertain"]
            or clean["validator"]["errors"]
            or clean["cost"]["inactive_image_bytes"]
        )
        assert (
            clean["scan"] == "passed"
            and clean["visual"]["passed"]
            and clean["target_visual"]["passed"]
            and max(clean["visual"]["mae"], clean["target_visual"]["mae"]) <= 0.04
        )
        assert v["qa"]["independent_material_pass"] and v["qa"]["legacy"]["rgb"]["max"] < 0.08
        marks = cert["landmarks"]
        assert ch == 4 and len(marks) == 128
        assert rows[i * 2] == rows[i * 2 + 1]
        for j, m in enumerate(marks):
            assert list(rows[i * 2][4 * j : 4 * j + 4]) == m["rgba8"]
            assert [(x - d) % 2048 for x, d in zip(m["target"], v["translations"][m["chart"]])] == m[
                "source"
            ]
    synthetic = data("reports/synthetic")
    assert not synthetic["tiny"]["accepted_mapping"] and synthetic["tiny"]["subpixel"] == 1
    assert (
        synthetic["foreign_padding_control"]["rejected"]
        and synthetic["short"]["empty_inside"]
        and synthetic["sheet"]["empty_inside"]
    )
    assert (
        synthetic["linear_padding"]["passed"]
        and synthetic["tile_halo"]
        and synthetic["tamper"] == "identity_changed"
    )
    owners, ch = raster("synthetic-ownership")
    pixels, rgba = raster("synthetic-atlas")
    offsets = data("reports/synthetic-translations")
    count = 0
    for y, row in enumerate(owners):
        for x in range(64):
            chart, state = row[ch * x : ch * x + 2]
            if state not in (1, 5):
                continue
            dx, dy = offsets[chart - 1]
            sx, sy = max(0, min(63, x - dx)), max(0, min(63, y - dy))
            assert list(pixels[y][rgba * x : rgba * x + 4]) == [
                246 if sx < 32 else 7,
                22 if sy < 32 else 230,
                2 * sx + sy,
                255,
            ], ("synthetic texel", x, y)
            count += 1
    assert count >= 1300 and len(offsets) == 2
    for n, cleaned in data("benchmarks/diagnostic-cleanup").items():
        before = ladder[f"E-{n}-512-3"]
        assert cleaned["parent"] == before["candidate_sha"] and cleaned["rgb"] == before["legacy"]["rgb"]
        assert (
            cleaned["identical_active_bytes"]
            and not cleaned["published"]
            and cleaned["cost"]["inactive_image_bytes"] == 0
        )
    hold = data("benchmarks/holdout")
    assert "no_collision_free_placement" in hold["lattice-2048"]["refusal"]
    assert not any(v["qa"]["independent_material_pass"] for v in hold.values() if "qa" in v)
    assert not data("benchmarks/downsample")["numeric_pass"]
    frame, c = raster("babylon-signed")
    for variant in ("normative", "after", "ignore"):
        compare, d = raster("babylon-signed-" + variant)
        n = total = changed = 0
        assert c == d == 4
        for a, b in zip(frame, compare):
            for k in range(0, len(a), 4):
                if a[k + 3] and b[k + 3]:
                    diff = sum(abs(a[k + i] - b[k + i]) for i in (0, 1, 2))
                    total += diff
                    n += 1
                    changed += diff > 0
        expected = data("reports/babylon")["signed"][variant]
        assert (
            n == expected["pixels"]
            and changed == expected["changed"]
            and abs(total / (3 * n) - expected["mean_rgb8"]) < 1e-12
        )
    reg = data("reports/regressions")
    assert all(reg["sdk"].values()) and len(reg["sdk"]) == 3
    assert len(reg["blender"]) == 4 and all(reg["blender"].values()) and len(reg["analytic"]) == 17
    assert all(
        len({v for k, v in reg["strict"].items() if k.startswith(prefix)}) == 1
        for prefix in ("orm", "lattice")
    )
    assert (
        reg["independent"]["lods"][0][0] == 23454
        and reg["staged"]["lods"][1][0] == 20754
        and reg["webp/result"]["lods"][0][0] == 2560
    )
    assert all(
        x["published"] and x["lighting"] and x["linear"]["passed"]
        for cases in reg["pbr"].values()
        for x in cases.values()
    )
    assert set(reg["pbr-cleanup"]["swapped"]) == {"linear_roughness", "linear_metallic"}
    print(
        f"OK: {len(manifest)} digests, 26 source identities, 49 spatial vetoes, 12 trials, 256 decoded landmarks, {count} analytic texels, 3 Babylon framebuffer comparisons, 8 PBR cases"
    )


if __name__ == "__main__":
    verify(Path(__file__).resolve().parents[1])
