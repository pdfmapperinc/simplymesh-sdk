"""Offline audit of the v15 measurements. Python 3.9+, standard library."""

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


def verify(root):
    if not __debug__:
        raise RuntimeError("Run without -O")

    def data(path):
        return read(root / (path + ".json"))

    def raster(name):
        return png(root / "comparisons" / (name + ".png"))

    manifest = data("reports/digests")
    assert set(manifest) == {f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file()} - {
        "reports/digests.json",
        "logs/audit.log",
    }
    for name, h in manifest.items():
        f = (root / name).resolve()
        assert root in f.parents and hashlib.sha256(f.read_bytes()).hexdigest() == h, name
    ids = data("reports/source-identities")
    assert len({x["before"] for x in ids if x["before"] == x["after"]}) == len(ids) == 27
    inventory = data("reports/inventory")
    assert not inventory["owner"]["files"] and inventory["professional_validation"] == "BLOCKED"
    rows = data("benchmarks/clean-comparison")
    layouts = data("benchmarks/glb-layout")
    resources = data("benchmarks/resources")
    for name, cases in rows.items():
        ref = inventory["synthetic"][name]["analysis"]["analysis"][0]
        assert len(cases) == 20 and len(resources[name]) == 12
        for key, r in cases.items():
            geo = r["geometry"]
            q = geo["quality"]
            b = q["input"]
            a = q["output"]
            assert a["triangles"] == r["triangles"] and a["render_vertices"] == r["render_vertices"]
            p = q["primitives"][0]["quality"]
            bad = set()
            for metric, limit, reason in (
                ("surface_p95_over_diagonal", 0.0005, "surface_p95_budget_exceeded"),
                ("sampled_max_over_diagonal", 0.002, "sampled_max_budget_exceeded"),
                ("local_bounds_delta_over_diagonal", 0.002, "bounds_changed"),
                ("normal_p95_degrees", 20, "normal_p95_budget_exceeded"),
                ("uv_p95", 0.015, "uv_p95_budget_exceeded"),
            ):
                if p[metric] is not None and p[metric] > limit:
                    bad.add(reason)
            for metric, reason in (
                ("degenerate_uv_triangles", "degenerate_uvs_added"),
                ("degenerate_triangles", "degenerate_faces_added"),
                ("nonmanifold_edges", "nonmanifold_edges_added"),
                ("inconsistent_winding_edges", "winding_conflicts_added"),
            ):
                if a[metric] > b[metric]:
                    bad.add(reason)
            if a["components"] != b["components"]:
                bad.add("component_count_changed")
            # The native check compares the whole oriented boundary segment inventory.
            if a["boundary_edges"] != b["boundary_edges"]:
                bad.add("boundary_edges_changed")
            if "boundary_edges_changed" in p["violations"]:
                bad.add("boundary_edges_changed")
            assert bad == set(p["violations"]), (key, bad, p["violations"])
            topo = geo["analysis"][0]
            bad.update(
                k for k in ("bow_tie_vertices", "nonmanifold_edges", "coincident_faces") if topo[k] > ref[k]
            )
            if topo["edge_components"] != ref["edge_components"]:
                bad.add("edge_components")
            if not q["same_payload"]:
                bad.add("material_payload")
            if not q["same_pivots"]:
                bad.add("pivots")
            if q["world_bounds_delta_over_diagonal"] > 0.002:
                bad.add("world_bounds")
            scan = geo["scan"]
            if scan["status"] != "passed" or scan["new_forbidden"] or scan["new_uncertain"]:
                bad.add("intersection")
            assert bad == set(geo["violations"]), (name, key, bad)
            views = r["visual"]["views"]
            assert len(views) == 8 and sum(v["holdout"] for v in views) == 2
            valid = [v for v in views if v["iou"] is not None]
            vis = bool(valid) and all(
                v["iou"] >= 0.995
                and v["masked_rgb_mae_linear"] <= 0.04
                and v["new_enclosed_background_pixels"] <= max(4, 0.0005 * v["reference_pixels"])
                for v in valid
            )
            assert vis == r["visual"]["passed_sampled_views"] and (vis and not bad) == r["pass_common"]
            layout = layouts[name][key]
            assert (
                r["sha"] == layout["sha"]
                and r["bytes"] == layout["bytes"] == 28 + layout["json"] + layout["bin"]
            )
            assert sum(v["size"] for v in layout["views"]) + layout["alignment"] == layout["bin"]
            assert r["image_bytes"] == layout["image_bytes"] == layouts[name]["original"]["image_bytes"]
        for key, t in resources[name].items():
            base = cases[key if key.startswith("sdk-") else key + "-requested"]
            assert t["code"] == 0 and t["samples"] > 0 and t["sampled_tree_rss_bytes"] > 0
            assert (t["sha"], t["common_gate"]) == (base["sha"], base["pass_common"])
    assert (
        rows["plane"]["sdk-10"]["triangles"] == 204
        and rows["sphere"]["decimate-50-requested"]["triangles"] == 2560
    )
    before, n = raster("sphere-source")
    after, m = raster("sphere-decimate")
    assert n == m == 4
    union = common = 0
    delta = 0
    for a, b in zip(before, after):
        for i in range(0, len(a), 4):
            fg, bg = a[i + 3] >= 128, b[i + 3] >= 128
            union += fg or bg
            if fg and bg:
                common += 1
                delta += sum(abs(linear(a[i + j]) - linear(b[i + j])) for j in range(3))
    view = next(
        v for v in rows["sphere"]["decimate-50-requested"]["visual"]["views"] if v["view"] == "diagonal"
    )
    assert (
        abs(common / union - view["iou"]) < 1e-10
        and abs(delta / (3 * common) - view["masked_rgb_mae_linear"]) < 1e-6
    )
    observed = data("reports/decoded")
    for name, strategies in observed["lods"].items():
        assert strategies["independent"] == strategies["staged"]
        for lod in strategies["independent"]:
            assert lod["pivots"] and lod["payload"] and lod["scan"]["complete"]
            assert lod["scan"]["status"] == "passed" and not (
                lod["scan"]["new_uncertain"] or lod["scan"]["new_forbidden"]
            )
    repairs = observed["repair_against_original"]
    assert repairs["Scoop"]["A"]["new_uncertain"] == 8
    assert repairs["gap"]["E"]["status"] == "passed" and repairs["gap"]["C"]["new_uncertain"] == 3
    witnesses = data("reports/weld-witnesses")

    def gap(z):
        points = [
            {idx for tri, mat in zip(z["triangles"], z["material"]) if mat == i for idx in tri}
            for i in (0, 1)
        ]
        return min(math.dist(z["world"][a], z["world"][b]) for a in points[0] for b in points[1])

    for name, b, c in (
        ("gap", 0.00005, 0),
        ("scale-check/large", 0.0002, 0),
        ("scale-check/small", 0.00005, 0.00005),
    ):
        case = witnesses[name]
        assert abs(gap(case["B"]) - b) < 1e-9 and abs(gap(case["C"]) - c) < 1e-9
    layers = witnesses["layers"]
    assert Counter(layers["B"]["material"]) == {0: 2, 1: 2} and layers["C"]["material"] == [1, 1]
    assert layers["D"]["triangles"] == [[a, c, b] for a, b, c in layers["C"]["triangles"]]
    repair = data("reports/repair")
    for name, lost in (("Scoop", 0), ("rock-3", 801), ("bottle-3", 2711)):
        sample = repair[name]
        stages = sample["blender"]["stages"]
        assert (
            stages["B"][0]["vertices"] - stages["C"][0]["vertices"] == lost
            and not sample["pairs"]["near_nonexact_pairs"]
        )
    assert repair["bottle-3"]["transitions"]["BC"]["shading_angle_deg"]["above"] == 43
    assert repair["Scoop"]["transitions"]["CD"]["orientation_flips"] == 2
    admissions = data("reports/reconstruction-admission")
    assert admissions["regions"] == 124 and admissions["admitted"] == 0
    modes = data("benchmarks/provenance")
    traces = data("reports/provenance-vetoes")
    assert len(set(tuple(v["pixel"]) for v in traces)) == 49 and Counter(v["state"] for v in traces) == {
        "UNMAPPED": 43,
        "AMBIGUOUS": 6,
    }
    for t in traces:
        assert t["decision"] == "preserve_spatial_veto"
        for h in t["ray_candidates"]:
            assert h["proposed"] == (h["face"] in t["candidate_faces"])
    for i, n in enumerate((512, 1024, 2048)):
        a, b, c = [modes[k]["rows"][i] for k in "ABC"]
        assert a["resolution"] == b["resolution"] == c["resolution"] == n
        assert (
            a["confirmed"]
            == c["confirmed"]
            == sum(c["counts"][k] for k in ("verified_exact", "supported_spatial", "spatial_fallback"))
        )
        assert (
            a["counts"]["unmapped"] == c["counts"]["unmapped"]
            and a["counts"]["ambiguous"] == c["counts"]["ambiguous"]
        )
        assert a["confirmed"] - b["confirmed"] == b["counts"]["unmapped"] - a["counts"]["unmapped"]
        assert (c["counts"]["ambiguous"], c["counts"]["unmapped"]) == ((6, 43), (28, 140), (105, 607))[i]
    v = modes["C"]
    assert v["corner_bytes"] == (v["certified_faces"] + v["changed_or_unproven"]) * 3 * 4 == 113712
    sample = data("reports/sample-4113")
    focus = v["rows"][0]["face4113"]
    assert (
        v["lod"] == sample["target_sha"]
        and v["source"] == sample["source_sha"]
        and focus["source"] == -1
        and len(focus["votes"]) == 16
    )
    crop, channels = raster("sample-4113-raw")
    assert channels == 4
    ax, ay = [z * 512 - 0.5 for z in sample["target_uv"]]
    color = [0.0] * 4
    for tap in sample["taps"]:
        x, y = tap["x"], tap["y"]
        rgba = crop[y - 231][4 * (x - 125) : 4 * (x - 124)]
        assert list(rgba) == tap["rgba8"]
        weight = (1 - abs(x - ax)) * (1 - abs(y - ay))
        for j, ch in enumerate(rgba):
            color[j] += weight * (linear(ch) if j < 3 else ch / 255)
    assert max(abs(a - b) for a, b in zip(color, focus["actual"])) < 1e-10
    assert modes["A"]["rows"][0]["rgb"] == v["rows"][0]["rgb"] and v["rows"][0]["rgb"]["max"] > 0.08
    reg = data("reports/regressions")
    for k, expected in (
        ("Scoop-independent", [23454]),
        ("Scoop-staged", [23454, 20754]),
        ("rock-3", [9476]),
        ("webp", [2560]),
    ):
        assert [r["triangles"] for r in reg[k]] == expected and not any(r["fallback"] for r in reg[k])
    assert reg["rock-3"][0]["sha256"] == v["lod"] and all(reg["ctest"].values()) and len(reg["ctest"]) == 3
    assert len(reg["blender"]) == 4 and all(reg["blender"].values())
    assert reg["shell"][0]["new_forbidden"] == 12 and reg["shell"][1]["new_forbidden"] == 0
    assert (
        reg["repack-LOD0"]["required_taps"] == 2615101
        and reg["repack-LOD0"]["sha"] == "fa0eabfbdb6b88cd7d764f76d1a103188334cc46129aa5589474117b40e54ddc"
    )
    print(
        "PASS: 60 comparisons, 36 timed repeats, raw Cycles pixels, weld/scale witnesses, 49 vetoes, 4113 bilinear, regressions, 27 source identities and archive digests"
    )


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
