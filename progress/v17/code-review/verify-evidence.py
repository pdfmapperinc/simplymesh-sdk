"""Offline audit of the v17 measurements. Python 3.9+, standard library."""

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
        assert (
            zlib.crc32(tag + s) & 0xFFFFFFFF
            == struct.unpack_from(">I", b, i + 8 + n)[0]
        )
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


def visible_pass(views):
    valid = [r for r in views if r["iou"] is not None]
    return bool(valid) and all(
        r["iou"] >= 0.995
        and r["masked_rgb_mae_linear"] <= 0.04
        and r["new_enclosed_background_pixels"]
        <= max(4, 0.0005 * r["reference_pixels"])
        for r in valid
    )


def thresholds(rows):
    for q in rows:
        assert not q["violations"]
        for metric, limit in (
            ("p95", 0.0005),
            ("max", 0.002),
            ("bounds_delta", 0.002),
            ("normal_p95", 20),
            ("uv_p95", 0.015),
        ):
            if q[metric] is not None:
                assert 0 <= q[metric] <= limit


def geometry_witness(w):
    def sub(a, b):
        return [x - y for x, y in zip(a, b)]

    def dot(a, b):
        return sum(x * y for x, y in zip(a, b))

    def cross(a, b):
        return [
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        ]

    f = w["candidate_face"]
    p = w["probe"]
    n = cross(sub(f[1], f[0]), sub(f[2], f[0]))
    s = [dot(sub(v, f[0]), n) for v in p]
    assert min(s) < 0 < max(s)
    hits = 0
    for i in range(3):
        j = (i + 1) % 3
        if s[i] * s[j] >= 0:
            continue
        t = s[i] / (s[i] - s[j])
        x = [a + t * (b - a) for a, b in zip(p[i], p[j])]
        inside = all(
            dot(n, cross(sub(f[(k + 1) % 3], f[k]), sub(x, f[k]))) > 0 for k in range(3)
        )
        hits += inside
    assert hits == 2
    center = [sum(a) / 3 for a in zip(*p)]
    assert abs(w["probe_radius"] - max(math.dist(v, center) for v in p)) < 1e-12
    assert abs(w["center_distance"] - math.dist(w["closest"], center)) < 1e-12
    assert w["center_distance"] > w["probe_radius"] and w["source_faces_tested"] == 5120


def verify(root):
    if not __debug__:
        raise RuntimeError("Run without -O")

    def data(name):
        return read(root / (name + ".json"))

    manifest = data("reports/digests")
    files = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    assert files - {"reports/digests.json", "logs/audit.log"} == set(manifest)
    for name, h in manifest.items():
        path = (root / name).resolve()
        assert (
            root in path.parents and hashlib.sha256(path.read_bytes()).hexdigest() == h
        ), name
    ids = data("reports/source-before")
    assert len(ids) == 46 and ids == data("reports/source-after")
    classification = data("reports/classification")
    graphs = data("reports/graphs")
    qa = data("reports/global-qa")
    decisions = data("benchmarks/decisions")
    observed = {**data("benchmarks/professional"), **data("benchmarks/synthetic")}
    for name, strategies in classification.items():
        graph = graphs[name]
        nodes = graph["nodes"]
        complete = graph["scan"]["complete"]
        assert complete == graph["narrow_complete"] and len(nodes) == len(set(nodes))
        assert (
            sum(sum(e["types"].values()) for e in graph["findings"])
            == graph["scan"]["retained_findings"]
        )
        assert all(
            0 <= a < b < len(nodes) and 0 <= gap <= graph["margin_world"]
            for a, b, gap in graph["proximity"]
        )
        assert all(0 <= e["a"] <= e["b"] < len(nodes) for e in graph["findings"])
        for mode, parts in strategies.items():
            row = observed[name][mode]
            assert [p["id"] for p in parts] == nodes
            if ("Models/" + name + ".glb") in ids:
                assert row["source_sha"] == ids["Models/" + name + ".glb"]
            assert sum(p["triangles"] for p in parts) == row["input_triangles"]
            assert sum(p["action"] != "preserve" for p in parts) == row["changed"]
            prims = {}
            for p in parts:
                runs = p["source_face_runs"]
                assert (
                    sum(l for _, l in runs) == p["triangles"]
                    and runs[0][0] == p["first_face"]
                )
                prims.setdefault(p["primitive"], []).extend(
                    f for a, l in runs for f in range(a, a + l)
                )
                if not complete:
                    assert p["class"] == "UNKNOWN" and not any(p["strategies"].values())
                if p["action"] == "preserve":
                    assert p["after_triangles"] == p["triangles"]
                else:
                    assert (
                        p["after_triangles"] < p["triangles"]
                        and p["strategies"]["endpoint"]
                    )
                    thresholds([p["local"]])
                if p["action"] == "vertex_update":
                    assert (
                        p["strategies"]["update"]
                        and p["convex_thickness_certificate"]
                        and not p["normal_map"]
                    )
                    assert p["protected_faces"] == 0 and not p["neighbor_or_contact"]
            for slots in prims.values():
                assert sorted(slots) == list(range(len(slots)))
            if row["status"].startswith("verified"):
                q = qa[name][mode]
                glob = q["global"]
                thresholds(glob["geometry"])
                assert (
                    q["exact_assembled_readback"]
                    and glob["passed"]
                    and glob["same_payload"]
                    and glob["same_pivots"]
                    and glob["world_bounds_delta"] <= 0.002
                )
                contact = glob["intersection"]
                assert (
                    contact["complete"]
                    and contact["status"] == "passed"
                    and contact["new_uncertain"]
                    == contact["new_forbidden"]
                    == contact["unmatched_forbidden"]
                    == 0
                )
                if row["status"] == "verified_reduction":
                    assert (
                        row["triangles"] < row["input_triangles"]
                        and row["changed"]
                        and q["assembled_intersection"]["status"] == "passed"
                    )
                else:
                    assert (
                        row["candidate_sha"] == row["source_sha"] and not row["changed"]
                    )
                a, b = row["before"], row["after"]
                assert all(
                    a[k] == b[k]
                    for k in ("materials", "textures", "samplers", "active_image_sha")
                )
                assert all(x["before"] == x["after"] for x in row["corner_witness"])
                primary = [v for v in row["selection"] if not v["holdout"]]
                assert (
                    len(primary) == 6
                    and visible_pass(primary)
                    and len(row["final"]) == 2
                    and visible_pass(row["final"])
                )
        if name in decisions:
            r = decisions[name]
            ranks = []
            for mode in ("endpoint", "mixed"):
                row = observed[name][mode]
                views = [v for v in row.get("selection", []) if not v["holdout"]]
                if visible_pass(views):
                    ranks.append(
                        (
                            row["after"]["file"],
                            row["triangles"],
                            max(
                                v["masked_rgb_mae_linear"]
                                for v in views
                                if v["iou"] is not None
                            ),
                            mode,
                        )
                    )
            order = [v[-1] for v in sorted(ranks)]
            assert r["order"] == order
            seen = set()
            eligible = []
            for mode in order:
                sha = observed[name][mode]["candidate_sha"]
                if sha not in seen:
                    eligible.append(mode)
                seen.add(sha)
            passed = None
            for i, last in enumerate(r["final"]):
                assert passed is None and last["mode"] == eligible[i]
                assert (
                    last["sha"] == observed[name][last["mode"]]["candidate_sha"]
                    and len(last["holdout"]) == 2
                )
                assert visible_pass(last["holdout"]) == last["passed"]
                if last["passed"]:
                    passed = last["mode"]
            assert r["selected"] == passed and (
                passed or len(r["final"]) == len(eligible)
            )
    b = observed["buterfly"]["endpoint"]
    assert (
        b["input_triangles"] == 476
        and b["triangles"] == 474
        and b["changed"] == 1
        and b["before"]["file"] - b["after"]["file"] == 60
    )
    assert b["corner_witness"][0]["unchanged_faces"] == 389
    assert all(
        decisions[n]["selected"] is None
        for n in ("cargo", "pet_bed", "mauser", "gap", "touch", "cross", "probe")
    )
    assert (
        observed["wall"]["mixed"]["changed"] == 1
        and observed["materials"]["mixed"]["changed"] == 1
    )
    assert qa["damaged"]["mixed"]["assembled_intersection"]["status"] == "rejected"
    assert (
        b["before"]["render_vertex_entries"],
        b["after"]["render_vertex_entries"],
    ) == (410, 409)
    normal = next(p for p in classification["normalframe"]["mixed"] if p["normal_map"])
    assert (
        normal["class"] == "MATERIAL_SENSITIVE"
        and normal["triangles"] == normal["after_triangles"] == 768
    )
    assert observed["normalframe"]["mixed"]["triangles"] == 3328
    affine = next(
        p for p in classification["affineframe"]["endpoint"] if p["normal_map"]
    )
    assert (
        affine["affine_frame_proven"]
        and affine["strategies"]["endpoint"]
        and not affine["strategies"]["update"]
    )
    assert (
        affine["action"] == "preserve"
        and "degenerate_faces_added" in affine["local"]["violations"]
    )
    assert decisions["affineframe"]["selected"] is None
    cost = data("reports/intersection-memory")
    assert (
        cost["retained"] == 512
        and cost["scan"]["stop_reason"] == "finding_memory_limit"
        and not cost["scan"]["complete"]
    )
    assert cost["map_node_requested_bytes"] > cost["map_value_bytes"] * 512
    probe = data("reports/probe-negative")
    assert not probe["passed"] and probe["intersection"]["new_uncertain"] == 1
    geometry_witness(data("reports/probe-witness"))
    before, n = png(root / "comparisons/buterfly-original.png")
    after, m = png(root / "comparisons/buterfly-candidate.png")
    assert n == m == 4 and len(before) == len(after) == 256
    union = common = delta = 0
    for a, b in zip(before, after):
        assert len(a) == len(b) == 1024
        for i in range(0, len(a), 4):
            x, y = a[i + 3] >= 128, b[i + 3] >= 128
            union += x or y
            if x and y:
                common += 1
                delta += sum(abs(linear(a[i + j]) - linear(b[i + j])) for j in range(3))
    view = next(
        v
        for v in decisions["buterfly"]["final"][0]["holdout"]
        if v["view"] == "diagonal"
    )
    assert (
        abs(common / union - view["iou"]) < 1e-9
        and abs(delta / (3 * common) - view["masked_rgb_mae_linear"]) < 1e-6
    )
    again = data("reports/repeated-series")
    assert set(again["decisions"]) == set(decisions)
    assert again["strategies"] == 2 * len(decisions)
    assert (
        again["matched_sdk_decimate_baselines"] == 8
        and again["matched_external_decimate"] == 2
    )
    for name, rec in again["decisions"].items():
        winner = decisions[name]["selected"]
        assert winner == rec["selected"]
        assert rec["sha"] == (
            observed[name][winner]["candidate_sha"] if winner else None
        )
    resources = data("benchmarks/resources")
    for r in resources.values():
        assert (
            r["code"] == 0
            and r["samples"] > 0
            and r["sampled_tree_rss_bytes"] > 0
            and r["elapsed"] > 0
        )
    reg = data("reports/regressions")
    assert (
        [r["triangles"] for r in reg["Scoop-staged"]] == [23454, 20754]
        and reg["webp"][0]["triangles"] == 2560
        and reg["rock-3"][0]["triangles"] == 9476
    )
    assert (
        len(reg["pbr-dev"]) == 5
        and len(reg["pbr-validation"]) == 3
        and len(reg["sheets"]) == 8
    )
    assert all(reg["ctest-" + k] == 6 for k in ("release", "debug", "sanitized"))
    print(
        f"OK: {len(manifest)} file digests, {len(ids)} source identities, {len(graphs)} graphs, {len(decisions)} decisions, {len(resources)} timed records, professional corner signatures, RGBA and independent triangle crossing."
    )


if __name__ == "__main__":
    verify(
        Path(sys.argv[1]).resolve()
        if len(sys.argv) > 1
        else Path(__file__).resolve().parents[1]
    )
