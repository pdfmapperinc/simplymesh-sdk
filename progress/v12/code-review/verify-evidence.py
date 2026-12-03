"""Stdlib-only standalone checks for v12. Run from any directory with the archive path."""

import subprocess
import sys
import tempfile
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


def verify(root):
    if not __debug__:
        raise RuntimeError("Run without -O")
    expected_files = read(root / "reports/digests.json")
    for name, expected in expected_files.items():
        assert sha((root / name).read_bytes()) == expected, name
    reports, images = root / "reports", root / "comparisons"
    stages = read(reports / "strict-bindings.json")
    assert len({a["world_corners_sha256"] for a in stages.values()}) == 1
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "original.glb"
        subprocess.run([sys.executable, root / "code-review/make-webp.py", path], check=True)
        assert sha(path.read_bytes()) == read(reports / "bindings.json")["original"]["file_sha256"]
    for name, count in (("uv-final", 14), ("uv-holdout", 17)):
        rows = read(reports / (name + ".json"))
        assert len(rows) == count
        for row in rows:
            assert max(abs(a - b) for a, b in zip(row["expected_uv"], row["observed_uv"])) < 1e-7
            assert (
                max(abs(a - b) for key in ("native", "oracle") for a, b in zip(row[key], row["expected"]))
                < 1e-7
            )
    for row in read(reports / "samples.json"):
        assert row["source"] in row["ray_hit_ids"] and abs(sum(row["source_bary"]) - 1) < 1e-8
        for obj, name, color in [
            (row["source_taps"], "original.png", row["rgba"]),
            *[
                (
                    value["taps"],
                    "atlas-" + ("128.png" if key == "projected128" else "v12.png"),
                    value["rgba"],
                )
                for key, value in row["atlases"].items()
            ],
        ]:
            bitmap, channels = png(images / name)
            result = [0.0] * 4
            for tap in obj:
                x, y = tap["x"], tap["y"]
                data = list(bitmap[y][x * channels : (x + 1) * channels])
                if len(data) == 3:
                    data.append(255)
                assert data == tap["rgba8"]
                for k, v in enumerate(data):
                    result[k] += tap["weight"] * (linear(v / 255) if k < 3 else v / 255)
            assert max(abs(a - b) for a, b in zip(result, color)) < 1e-8
    for name, row in read(reports / "sheets.json").items():
        if "states" not in row:
            continue
        bitmap, channels = png(images / ("states-" + name + ".png"))
        counts = Counter(p for scanline in bitmap for p in scanline)
        assert channels == 1 and [counts[i] for i in range(7)] == row["states"]
        assert row["wrong_sheet_ids"] == row["wrong_colors"] == 0
    grid = read(root / "benchmarks/strict-resolution.json")
    assert not any(grid["projected" + str(n)]["published"] for n in [64, 128, 256])
    best = grid["projected512"]
    assert best["published"] and best["max"] <= 0.08 and best["p95"] <= 0.028 and best["cycles_max"] <= 0.04
    cleaned = read(reports / "strict-cleanup.json")
    assert all(v["errors"] == 0 for v in cleaned["validator"].values())
    assert cleaned["material"]["passed"] and cleaned["intersection"] == "passed"
    costs = cleaned["cost"]
    assert (
        costs["A"]["file"] < costs["C"]["file"] < costs["B"]["file"]
        and costs["C"]["inactive_image_bytes"] == 0
    )
    assert sha((images / "atlas-512-strict.png").read_bytes()) == stages["C"]["active_image_sha256"]
    profiles = read(reports / "strict-profile.json")
    assert all(profiles[v]["B_vs_C"]["all_rgba_equal"] for v in ("current", "lts"))
    for version in read(reports / "renderer.json").values():
        assert (
            version["unlit"]["png"]["all_rgba_equal"]
            and version["unlit"]["flat_opposite"]["mean_rgb8"] > 50
        )
    assert {k for k, v in profiles["holdout"].items() if not v["published"]} == {"override"}
    print(
        f"{len(expected_files)} file digests, source GLB, geometry identity, UV landmarks, source/atlas taps, sheet masks, gates, cleanup and dual renderer verified"
    )


if __name__ == "__main__":
    verify(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
