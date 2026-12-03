"""Offline audit of the v16 measurements. Python 3.9+, standard library."""

import math
import sys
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


def linear(byte):
    s = byte / 255
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def allowed(view):
    return view["iou"] is None or (
        view["iou"] >= 0.995 and view["masked_rgb_mae_linear"] <= 0.04
        and view["new_enclosed_background_pixels"] <= max(4, 0.0005 * view["reference_pixels"])
    )


def closest(point, triangle):
    def sub(a, b):
        return [x - y for x, y in zip(a, b)]

    def dot(a, b):
        return sum(x * y for x, y in zip(a, b))

    a, b, c = triangle
    u, v, w = sub(b, a), sub(c, a), sub(point, a)
    uu, vv, uv = dot(u, u), dot(v, v), dot(u, v)
    det = uu * vv - uv * uv
    s = (dot(w, u) * vv - dot(w, v) * uv) / det
    t = (dot(w, v) * uu - dot(w, u) * uv) / det
    if min(s, t, 1 - s - t) >= 0:
        return [x + s * y + t * z for x, y, z in zip(a, u, v)]
    points = []
    for start, end in ((a, b), (b, c), (c, a)):
        edge = sub(end, start)
        k = min(1, max(0, dot(sub(point, start), edge) / dot(edge, edge)))
        points.append([x + k * e for x, e in zip(start, edge)])
    return min(points, key=lambda p: math.dist(p, point))


def verify(root):
    if not __debug__:
        raise ValueError("Run without -O")

    def data(name):
        return read(root / (name + ".json"))

    manifest = data("reports/digests")
    files = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    assert set(manifest) == files - {"reports/digests.json", "logs/audit.log"}
    for name, expected in manifest.items():
        path = (root / name).resolve()
        assert root in path.parents and hashlib.sha256(path.read_bytes()).hexdigest() == expected, name
    inv = data("reports/corpus-inventory")
    ids = data("reports/source-identities")
    assert Counter(r["category"] for r in inv) == {"Models": 8, "AI Models by Levels": 12, "AI Tetures models": 26}
    assert len(ids) == len({r["path"] for r in ids}) == 46
    assert {r["path"]: r["sha256"] for r in inv} == {r["path"]: r["before"] for r in ids if r["after"] == r["before"]}
    fbx = data("benchmarks/fbx")
    assert fbx["fixture"]["imported"]["oriented_corner_sha"] == fbx["fixture"]["decoded"]["oriented_corner_sha"]
    assert fbx["robot"]["status"] == "unsupported" and fbx["robot"]["imported"]["armatures"]
    tables = {**data("benchmarks/synthetic"), **data("benchmarks/professional")}
    layouts = data("benchmarks/glb-bytes")
    thresholds = {"surface_p95_over_diagonal": (0.0005, "surface_p95_budget_exceeded"),
                  "sampled_max_over_diagonal": (0.002, "sampled_max_budget_exceeded"),
                  "normal_p95_degrees": (20, "normal_p95_budget_exceeded"), "uv_p95": (0.015, "uv_p95_budget_exceeded")}
    for name, cases in tables.items():
        for key, row in cases.items():
            assert not row["published"]
            if "quality" not in row:
                assert row["status"] == "unavailable" and row["reason"] and not row["pass_common"]
                continue
            q = row["quality"]
            failures = set(row["violations"])
            for primitive in q["primitives"]:
                p = primitive["quality"]
                for m, (limit, reason) in thresholds.items():
                    assert p["limits"][m] == limit
                    if p[m] is not None:
                        assert (p[m] > limit) == (reason in p["violations"]), (name, key, m)
                assert set(p["violations"]) <= failures
            assert ("material_payload" in failures) == (not q["same_payload"])
            assert ("pivots" in failures) == (not q["same_pivots"])
            assert ("world_bounds" in failures) == (q["world_bounds_delta_over_diagonal"] > 0.002)
            scan = row["scan"]
            assert ("intersection" in failures) == bool(scan["status"] != "passed" or scan["new_forbidden"] or scan["new_uncertain"])
            views = row["views"]
            visible = [v for v in views if v["iou"] is not None]
            assert len(views) == 8 and sum(v["holdout"] for v in views) == 2
            vis = bool(visible) and all(allowed(v) for v in visible)
            assert vis == row["visual"] and (not failures and vis) == row["pass_common"]
            layout = layouts[name][key]
            assert row["bytes"] == layout["file"] == 28 + layout["bin"] + layout["json"]
            if row["pass_common"]:
                assert row["material_binding_identical"] and layouts[name]["original"]["active_image_sha"] == layout["active_image_sha"]
    decisions = data("benchmarks/selection")
    assert len(decisions) == 17
    for name, decision in decisions.items():
        ranks = []
        for cand in decision["shortlist"]:
            k = cand["key"]
            row = tables[name][k]
            if "quality" not in row:
                assert "reason" in cand
                continue
            primary = [v for v in row["views"] if not v["holdout"] and v["iou"] is not None]
            valid = bool(primary) and not row["violations"] and all(allowed(v) for v in primary)
            assert cand["selection"] == valid and cand["sha"] == row["sha"]
            if valid:
                out = row["quality"]["output"]
                ranks.append((bool(row.get("fallback")), row["bytes"], out["render_vertices"],
                              max(v["masked_rgb_mae_linear"] for v in primary), out["triangles"], k))
        order = [r[-1] for r in sorted(ranks)]
        assert decision["order"] == order
        selected = None
        for i, final in enumerate(decision["final"]):
            assert selected is None and final["key"] == order[i] and final["sha"] == tables[name][order[i]]["sha"]
            hold = final["holdout"]
            assert len(hold) == 2 and all(v["holdout"] for v in hold)
            ok = any(v["iou"] is not None for v in hold) and all(allowed(v) for v in hold)
            assert ok == final["passed"]
            if ok:
                selected = order[i]
        assert selected == decision["selected"] and (selected or len(decision["final"]) == len(order))
    sphere = tables["sphere"]
    assert sphere["sdk-50"]["quality"]["output"]["triangles"] == 4694
    assert sphere["attr-50"]["sha"] == sphere["endpoints-50"]["sha"] and not sphere["endpoints-50"]["pass_common"]
    assert sphere["decimate-50"]["pass_common"] and sphere["update-50"]["pass_common"] and not sphere["raw-50"]["pass_common"]
    assert all(sphere[k + "-50"]["quality"]["output"]["triangles"] == 2560 for k in ("raw", "attr", "endpoints", "update", "decimate"))
    assert all(sphere[k + "-91.6796875"]["quality"]["output"]["triangles"] == 4694 for k in ("raw", "attr", "endpoints", "update", "decimate"))
    for resource in data("benchmarks/resources"):
        row = tables[resource["name"]][resource["method"] + "-50"]
        assert resource["samples"] > 0 and resource["sampled_tree_rss_bytes"] > 0 and resource["elapsed"] > 0
        assert resource["status"] == row["status"] and resource["sha"] == row.get("sha")
    maps = data("reports/map-samples")
    diag = maps["diagonal"]
    for w in data("reports/displacement-witnesses"):
        movement = max(math.dist(a, b) for a, b in zip(w["endpoints"], w["updated"])) / diag
        assert abs(movement - w["displacement_over_diagonal"]) < 1e-12
        for key, mesh in (("endpoint", "endpoints"), ("update", "updated")):
            center = [sum(axis) / 3 for axis in zip(*w[mesh])]
            p = closest(center, w[key + "_reference_face"])
            assert math.dist(p, w[key + "_closest_point"]) < 1e-12
            assert abs(math.dist(p, center) / diag - w[key + "_distance_over_diagonal"]) < 1e-12
    before, n = png(root / "comparisons/sphere-original-diagonal.png")
    after, m = png(root / "comparisons/sphere-update-diagonal.png")
    assert n == m == 4 and len(before) == len(after) == 256
    union = common = delta = 0
    for a, b in zip(before, after):
        assert len(a) == len(b) == 256 * 4
        for i in range(0, len(a), 4):
            fg, bg = a[i + 3] >= 128, b[i + 3] >= 128
            union += fg or bg
            if fg and bg:
                common += 1
                delta += sum(abs(linear(a[i + j]) - linear(b[i + j])) for j in range(3))
    view = next(v for v in sphere["update-50"]["views"] if v["view"] == "diagonal")
    assert abs(common / union - view["iou"]) < 1e-10 and abs(delta / (3 * common) - view["masked_rgb_mae_linear"]) < 1e-6
    for name, modes in data("benchmarks/lods").items():
        for mode in ("independent", "staged"):
            lod, = modes[mode]["lods"]
            assert lod["fallback"] and lod["sha256"] == tables[name]["sdk-50"]["source_sha"]
    reg = data("reports/regressions")
    assert [x["triangles"] for x in reg["Scoop-staged"]] == [23454, 20754]
    assert reg["webp"][0]["triangles"] == 2560 and reg["rock-3"][0]["triangles"] == 9476
    assert len(reg["sheets"]) == 8 and set(reg["ctest"].values()) == {"6"} and len(reg["blender"]) == 4
    print(f"OK: {len(manifest)} files, 46 original identities, {sum(map(len, tables.values()))} records, 17 decisions, displacement, projected distances, RGBA IoU/MAE and regressions")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
