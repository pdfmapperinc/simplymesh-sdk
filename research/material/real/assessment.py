"""Decode entire real targets and veto artifacts independently. No publication from this path."""

import json
from pathlib import Path
import subprocess
import sys
import time
import hashlib

import numpy as np
from PIL import Image
from inventory import Raw, sha, material_slots
from oracle import encode, overlap_pairs, save, read, cross
from check import DT, metrics, bary
from study import NATIVE, CLI, BLENDER, geometry

PROBES = np.array(
    [
        [1 / 3] * 3,
        [0.49, 0.49, 0.02],
        [0.02, 0.49, 0.49],
        [0.49, 0.02, 0.49],
        [0.72, 0.17, 0.11],
        [0.1, 0.15, 0.75],
        [0.18, 0.67, 0.15],
    ]
)


def bindings(obj):
    return dict(
        materials=obj.d.get("materials", []),
        textures=obj.d.get("textures", []),
        samplers=obj.d.get("samplers", []),
        images=[hashlib.sha256(obj.image(i)[1]).hexdigest() for i in range(len(obj.d.get("images", [])))],
    )


def cost(raw):
    paths = material_slots(raw.d)
    used = {s["image"] for m in paths for s in m["bindings"].values()} | {
        s["fallback"] for m in paths for s in m["bindings"].values() if s["fallback"] is not None
    }
    return dict(
        materials=len(paths),
        textures=len(raw.d.get("textures", [])),
        active_bytes=sum(len(raw.image(i)[1]) for i in used),
        inactive_bytes=sum(
            len(raw.image(i)[1]) for i in range(len(raw.d.get("images", []))) if i not in used
        ),
        estimated_active_rgba8=sum(raw.image(i)[0].size for i in used),
    )


def uv_stats(raw):
    ix, a, mat = raw.primitive(0, 0)
    uv = a["TEXCOORD_0"]
    t = material_slots(raw.d)[mat]["bindings"]["baseColorTexture"]
    x = t["transform"]
    scale = np.array(x.get("scale", [1, 1]))
    offset = np.array(x.get("offset", [0, 0]))
    z = uv * scale
    angle = -x.get("rotation", 0)
    cs, sn = np.cos(angle), np.sin(angle)
    coords = z @ np.array([[cs, sn], [-sn, cs]]) + offset
    pos = a["POSITION"]
    node = next(i for i in raw.world if raw.d["nodes"][i].get("mesh") == 0)
    pos = pos @ raw.world[node][:3, :3].T
    area = np.linalg.norm(np.cross(pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0]), axis=1).sum() * 0.5
    rgb = raw.image(t["image"])[0]
    image_area = rgb.shape[0] * rgb.shape[1]
    twice_area = cross(coords[:, 1] - coords[:, 0], coords[:, 2] - coords[:, 0])
    return dict(
        positive_overlap_pairs=overlap_pairs(uv),
        world_area_m2=area,
        texels_per_m_pre_wrap=np.sqrt(image_area * abs(twice_area).sum() / (2 * area)),
        transformed_uv_bounds=[coords.min(axis=(0, 1)).tolist(), coords.max(axis=(0, 1)).tolist()],
        effective_tiled=bool(((coords < 0) | (coords > 1)).any()),
    )


def source_samples(src, work):
    raw = Raw(src)
    ix, a, mat = raw.primitive(0, 0)
    ids = np.linspace(0, len(ix) - 1, 64, dtype=int)
    w = np.resize(PROBES, (len(ids), 3))
    query = work / "requests.json"
    save(query, [{"id": int(i), "bary": v.tolist()} for i, v in zip(ids, w)])
    rows = json.loads(subprocess.check_output([NATIVE, "probe", src, query], timeout=75))
    ref = raw.color(0, 0, ids, w)
    observed = np.array([r["rgba_linear"] for r in rows])
    error = abs(observed - ref)
    assert all(
        r["key"]["snapshot"] == raw.sha and r["key"]["ordered_wedges"] == ix[i].tolist()
        for i, r in zip(ids, rows)
    )
    mat_uv = np.einsum("ij,ijk->ik", w, a["TEXCOORD_0"][ids])
    uv_err = float(abs(np.array([r["uv"] for r in rows]) - mat_uv).max())
    return dict(
        count=len(ids),
        error_linear_rgba=metrics(error),
        corner_uv_max=uv_err,
        source_key_verified=True,
        samples=[
            dict(
                face=int(i),
                bary=v.tolist(),
                native=row["rgba_linear"],
                expected=c.tolist(),
                image_uv=row["image_uv"],
            )
            for i, v, row, c in zip(ids, w, rows, ref)
        ],
    )


def reviewed_render(src, candidate, work):
    cmd = [
        sys.executable,
        "tools/visual_qa.py",
        "--blender",
        BLENDER,
        "--size",
        "256",
        "--source",
        src,
        "--candidate",
        candidate,
        "--out",
        work,
    ]
    start = time.monotonic()
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, timeout=180)
    r = next(iter(read(work / "visual_report.json")["comparisons"].values()))
    return dict(
        seconds=time.monotonic() - start,
        passed=r["passed_sampled_views"],
        iou=r["worst_iou"],
        mae=max(x["masked_rgb_mae_linear"] or 0 for x in r["views"]),
        views=r["views"],
    )


def diagnose(src, target, d, render=False):
    job = read(d / "result.json")
    native = job["cast"]
    p = native["primitives"][0]
    n = native["size"]
    stage = d / "stage"
    candidate = stage / ("candidate.glb" if native["accepted_mapping"] else "diagnostic-only.glb")
    assert sha(candidate) == native.get("candidate_sha", native.get("diagnostic_sha"))
    decode_start = time.monotonic()
    old, tar, out = map(Raw, (src, target, candidate))
    qa_start = time.monotonic()
    maps = np.fromfile(stage / "p0.map", DT).reshape(n, n)
    good = np.isin(maps["state"], [1, 2])
    y, x = np.where(good)
    samples = maps[good]
    keys = read(stage / "keys.json")
    face = np.array([s["triangle"] for s in keys["source"]])[samples["source"]]
    rgba = old.color(0, 0, face, bary(samples, "sb", "sc"))
    encoded = np.column_stack((encode(rgba[:, :3]), np.rint(rgba[:, 3] * 255)))
    data = np.array(Image.open(stage / "p0.png").convert("RGBA"))
    tap_errors = abs(data[y, x].astype(float) - encoded)
    idx, a, _ = tar.primitive(0, 0)
    _, attrs, _ = out.primitive(0, 0)
    attribute_delta = {
        key: float(abs(a[key] - attrs[key]).max()) for key in a if key not in ("TEXCOORD_0", "COLOR_0")
    }
    assert attribute_delta["POSITION"] == 0
    normal_degrees = None
    if "NORMAL" in a:
        old_n = a["NORMAL"]
        new_n = attrs["NORMAL"]
        dot = (old_n * new_n).sum(-1) / (np.linalg.norm(old_n, axis=-1) * np.linalg.norm(new_n, axis=-1))
        normal_degrees = float(np.degrees(np.arccos(np.clip(dot, -1, 1))).max())
    assert tar.d["nodes"] == out.d["nodes"]
    ids = np.repeat(np.arange(len(idx)), len(PROBES))
    weights = np.tile(PROBES, (len(idx), 1))
    ref = tar.color(0, 0, ids, weights)
    got = out.color(0, 0, ids, weights)
    errors = abs(got - ref)
    charts_by_face = np.full(len(idx), -1)
    inside = maps["target"] >= 0
    charts_by_face[maps["target"][inside]] = maps["chart"][inside]
    charts = charts_by_face[ids]
    worst = int(np.argmax(errors[:, :3].max(1)))
    summary = dict(
        valid_texels=len(x),
        stored_rgba8_max=float(tap_errors.max()) if len(x) else None,
        sampled_surface_rgb=metrics(errors[:, :3]),
        sampled_alpha=metrics(errors[:, 3]),
        probes=len(ids),
        chart_statistics={},
        worst=dict(
            face=int(ids[worst]),
            bary=weights[worst].tolist(),
            reference=ref[worst].tolist(),
            actual=got[worst].tolist(),
        ),
        geometry_corner_positions_match=True,
        corner_attribute_delta=attribute_delta,
        normal_direction_max_deg=normal_degrees,
        artifact_sha=out.sha,
        **cost(out),
    )
    # A chart ID can only be attributed to sampled faces with an observed raster record.
    for chart in np.unique(charts):
        sel = charts == chart
        summary["chart_statistics"][str(chart)] = dict(samples=int(sel.sum()), rgb=metrics(errors[sel, :3]))
    summary["uv"] = uv_stats(out) if render else None
    summary["native"] = dict(
        size=n,
        states=p["states"],
        empty_charts=p["chart_samples"].count(0),
        charts=p["chart_count"],
        degenerate_uv=p["degenerate"],
        subpixel_faces=p["subpixel_faces"],
        overlap=p["overlap_samples"],
        stretch=p["max_stretch_ratio"],
        times_ms={k: v for k, v in {**p, **native}.items() if "_ms" in k},
        peak_native_rss_bytes=job["peak_native_rss_bytes"],
    )
    summary["independent_decode_ms"] = (qa_start - decode_start) * 1000
    summary["independent_surface_qa_ms"] = (time.monotonic() - qa_start) * 1000
    summary["published"] = job["published"]
    summary["bytes"] = candidate.stat().st_size
    summary["violations"] = job["violations"]
    summary["cast_run_elapsed"] = read(d / "elapsed.json")["seconds"]
    if render:
        summary["visual"] = reviewed_render(src, candidate, d / "diagnostic-render")
        summary["geometry"] = geometry([CLI, "quality", target, candidate])
    return summary


def run(root, work, selection):
    for item in read(selection):
        src = root / item["path"]
        model = item["id"]
        out = work / "assessment" / model
        out.mkdir(parents=True)
        job = work / "baseline" / model
        report = read(job / "report.json")
        raw = Raw(src)
        row = dict(
            source_sha=raw.sha,
            real_probe=source_samples(src, out),
            source_uv=uv_stats(raw),
            source_cost=cost(raw),
            production={
                "status": report["status"],
                "errors": report["errors"],
                "accepted": report["accepted_lods"],
                "quality": report["quality"],
                "repair": report["repair"]["actions"],
                "performance": report["performance"],
                "resources": report["resource_accounting"],
                "attempts": [
                    len(p["attempts"]) for lod in report["lod_candidates"] for p in lod.get("primitives", [])
                ],
                "intersection": {
                    phase: {k: v for k, v in data.items() if k not in ("details", "representatives")}
                    for phase, data in report["intersections"].items()
                },
            },
            casts={},
        )
        if report["accepted_lods"]:
            entry = report["accepted_lods"][0]
            lod = job / entry["file"]
            obj = Raw(lod)
            assert obj.sha == entry["sha256"] and bindings(raw) == bindings(obj)
            row["production"].update(
                binding_identity=True,
                cost=cost(obj),
                visual=reviewed_render(src, lod, out / "baseline-render"),
            )
        for d in sorted((work / "cast" / model).iterdir()):
            if (d / "error.json").exists():
                row["casts"][d.name] = read(d / "error.json")
                continue
            target = job / report["accepted_lods"][0]["file"] if d.name.startswith("optimized") else src
            start = time.monotonic()
            res = diagnose(src, target, d, d.name in ("new512", "optimized512"))
            res["diagnostic_assessment_seconds"] = time.monotonic() - start
            row["casts"][d.name] = res
            for func in (Raw.acc, Raw.primitive, Raw.image):
                func.cache_clear()
        save(out / "result.json", row)
        print(model, len(row["casts"]), row["real_probe"]["error_linear_rgba"], flush=True)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
