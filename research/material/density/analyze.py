"""Independent streaming texel and surface measurements for a single real single-material primitive."""

import hashlib, sys, time

try:
    import resource
except ImportError:
    resource = None
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from oracle import Raw, read, save, cross, encode
from check import DT, bary, metrics
from real.assessment import PROBES
from reliability.cleanup import cost


def effective(raw):
    _, a, mi = raw.primitive(0, 0)
    m = raw.d["materials"][mi]
    b = m["pbrMetallicRoughness"]["baseColorTexture"]
    tr = b.get("extensions", {}).get("KHR_texture_transform", {})
    uv = a["TEXCOORD_" + str(tr.get("texCoord", b.get("texCoord", 0)))]
    angle = tr.get("rotation", 0)
    c = np.cos(angle)
    s = np.sin(angle)
    tex = raw.d["textures"][b["index"]]
    idx = tex.get("extensions", {}).get("EXT_texture_webp", {}).get("source", tex.get("source"))
    return uv, uv * tr.get("scale", [1, 1]) @ np.array([[c, -s], [s, c]]) + tr.get("offset", [0, 0]), idx


def world(raw):
    a = raw.primitive(0, 0)[1]["POSITION"]
    transform = next(raw.world[i] for i in raw.world if raw.d["nodes"][i].get("mesh") == 0)
    return a @ transform[:3, :3].T + transform[:3, 3]


def uv_area(uv):
    return abs(cross(uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0])) * 0.5


def density(raw):
    base, uv, im = effective(raw)
    img = raw.image(im)[0]
    size = np.array(img.shape[1::-1])
    xyz = world(raw)
    a, b = xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0]
    area = np.linalg.norm(np.cross(a, b), axis=1) * 0.5
    lengths = np.linalg.norm(a, axis=1)
    w = np.zeros((len(a), 2, 2))
    w[:, 0, 0] = lengths
    w[:, 0, 1] = (a * b).sum(1) / lengths
    w[:, 1, 1] = 2 * area / lengths
    u = np.stack((uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]), axis=-1)
    singular = np.linalg.svd(u @ np.linalg.inv(w), compute_uv=False)
    # Local texture change per source pixel, sampled at the face centroid (a proxy for detail).
    q = np.floor(uv.mean(1) * size).astype(int) % size
    delta = np.maximum(
        abs(img[q[:, 1], (q[:, 0] + 1) % size[0], :3].astype(int) - img[q[:, 1], q[:, 0], :3]),
        abs(img[(q[:, 1] + 1) % size[1], q[:, 0], :3].astype(int) - img[q[:, 1], q[:, 0], :3]),
    ).max(1)
    return dict(
        raw_area=uv_area(base),
        texel_area=uv_area(uv) * size.prod(),
        world_area=area,
        anisotropy=singular[:, 0] / np.maximum(1e-30, singular[:, 1]),
        gradient=delta,
        uv_bounds=[uv.min((0, 1)).tolist(), uv.max((0, 1)).tolist()],
        size=list(map(int, size)),
    )


def analyze(src, dst, folder, save_to):
    t = time.monotonic()
    stage = folder / "stage"
    rep = read(stage / "cast.json")
    n = rep["size"]
    pr = rep["primitives"][0]
    file = stage / ("candidate.glb" if rep["accepted_mapping"] else "diagnostic-only.glb")
    source, target, candidate = map(Raw, (src, dst, file))
    assert [source.sha, target.sha, candidate.sha] == [
        rep["source_sha"],
        rep["target_sha"],
        rep.get("candidate_sha", rep.get("diagnostic_sha")),
    ]
    assert target.d["nodes"] == candidate.d["nodes"]
    _, old, _ = target.primitive(0, 0)
    _, new, _ = candidate.primitive(0, 0)
    assert np.array_equal(old["POSITION"], new["POSITION"])
    uv = new["TEXCOORD_0"]
    ct = len(uv)
    keys = read(stage / "keys.json")
    charts = np.asarray(read(stage / "p0.charts.json"))
    nc = pr["chart_count"]
    den = density(target)
    source_stats = density(source)
    g = np.memmap(stage / "p0.map", DT, mode="r", shape=(n, n))
    cim = candidate.image(effective(candidate)[2])[0]
    assert candidate.image(effective(candidate)[2])[1] == (stage / "p0.png").read_bytes()
    counts = np.zeros((nc, 7), int)
    interior = np.zeros(nc, int)
    coverage = np.zeros(ct, int)
    validfaces = np.zeros(ct, int)
    stored = 0
    bad_queries = []
    chart = g["chart"]
    states = g["state"]
    labels = np.arange(nc)
    for y in range(0, n, 16):
        lo = max(0, y - 1)
        hi = min(n, y + 17)
        tile = np.fromfile(stage / "p0.map", DT, count=(hi - lo) * n, offset=lo * n * DT.itemsize).reshape(
            -1, n
        )
        sub = tile[y - lo : min(n, y + 16) - lo]
        valid = np.isin(sub["state"], [1, 2])
        owned = sub["chart"] >= 0
        np.add.at(counts, (sub["chart"][owned], sub["state"][owned]), 1)
        interior_hit = sub["target"] >= 0
        np.add.at(coverage, sub["target"][interior_hit], 1)
        ly, lx = np.where(valid)
        gy = y + ly
        rec = sub[valid]
        np.add.at(validfaces, rec["target"], 1)
        if len(rec):
            exp = source.color(0, 0, rec["source"], bary(rec, "sb", "sc"))
            rgb = np.column_stack((encode(exp[:, :3]), np.rint(exp[:, 3] * 255)))
            stored = max(stored, int(np.max(abs(rgb - cim[gy, lx]))))
            inside = (lx > 0) & (lx < n - 1) & (gy > 0) & (gy < n - 1)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                xx = np.clip(lx + dx, 0, n - 1)
                yy = np.clip(gy + dy, 0, n - 1)
                inside &= (tile["chart"][yy - lo, xx] == rec["chart"]) & np.isin(
                    tile["state"][yy - lo, xx], [1, 2]
                )
            np.add.at(interior, rec["chart"][inside], 1)
        miss = sub[np.isin(sub["state"], [3, 4])]
        if len(miss):
            bad_queries.append((miss["target"].copy(), bary(miss, "tb", "tc")))
    ids = np.repeat(np.arange(ct), 7)
    weights = np.tile(PROBES, (ct, 1))

    def probe(ids, w):
        ref = target.color(0, 0, ids, w)
        act = candidate.color(0, 0, ids, w)
        xy = np.einsum("ij,ijk->ik", w, uv[ids]) * n - 0.5
        low = np.floor(xy).astype(int)
        f = xy - low
        foreign = np.zeros(len(w), bool)
        unknown = foreign.copy()
        for i, j in ((0, 0), (1, 0), (0, 1), (1, 1)):
            x, y = np.clip(low + [i, j], 0, n - 1).T
            used = (f[:, 0] if i else 1 - f[:, 0]) * (f[:, 1] if j else 1 - f[:, 1]) > 1e-8
            foreign |= used & (chart[y, x] >= 0) & (chart[y, x] != charts[ids])
            unknown |= used & (~np.isin(states[y, x], [1, 2, 5]))
        diff = abs(ref - act)
        return diff, dict(
            rgb=metrics(diff[:, :3]),
            alpha=metrics(diff[:, 3]),
            count=len(w),
            foreign_chart=int(foreign.sum()),
            unknown_taps=int(unknown.sum()),
        )

    errors, legacy = probe(ids, weights)
    extremes = np.argmax(errors[:, :3].max(1))
    edge = np.array([[0.001, 0.499, 0.5], [0.499, 0.001, 0.5], [0.499, 0.5, 0.001]])
    _, edges = probe(np.repeat(np.arange(ct), 3), np.tile(edge, (ct, 1)))
    focus = np.unique(
        np.r_[
            np.flatnonzero(den["gradient"] >= np.percentile(den["gradient"], 95)),
            np.flatnonzero(coverage <= 2),
            ids[extremes],
        ]
    )
    ew = np.array([[0.75, 0.24, 0.01], [0.01, 0.75, 0.24], [0.24, 0.01, 0.75], [0.22, 0.46, 0.32]])
    _, detail = probe(np.repeat(focus, 4), np.tile(ew, (len(focus), 1)))
    near = (
        None
        if not bad_queries
        else probe(np.concatenate([k for k, v in bad_queries]), np.concatenate([v for k, v in bad_queries]))[
            1
        ]
    )
    rows = []
    for i in labels:
        sel = charts == i
        wa = den["world_area"][sel].sum()
        ta = uv_area(uv[sel]).sum() * n * n
        sa = den["texel_area"][sel].sum()
        c = counts[i]
        rows.append(
            dict(
                id=int(i),
                faces=int(sel.sum()),
                world_area=float(wa),
                effective_source_texel_area=float(sa),
                target_texel_area=float(ta),
                density_per_m=float(np.sqrt(ta / wa)),
                target_source_area_ratio=float(ta / sa) if sa else None,
                source_anisotropy_max=float(den["anisotropy"][sel].max()),
                gradient_p95_rgb8=float(np.percentile(den["gradient"][sel], 95)),
                states=c.tolist(),
                valid=int(c[1:3].sum()),
                interior=int(interior[i]),
                boundary=int(c[1:3].sum() - interior[i]),
                padding=int(c[5]),
                empty=not bool(c[1:3].sum()),
                no_centers=int(sum(coverage[sel] == 0)),
                no_valid_centers=int(sum(validfaces[sel] == 0)),
                rgb=metrics(errors.reshape(ct, 7, 4)[sel, :, :3]),
            )
        )
    row = dict(
        plan=read(folder / "plan.json"),
        native=read(folder / "run.json"),
        source_area=float(sum(source_stats["texel_area"])),
        raw_source_uv_area=float(sum(source_stats["raw_area"])),
        effective_bounds=source_stats["uv_bounds"],
        target_sha=target.sha,
        candidate_sha=candidate.sha,
        cost=cost(file),
        triangles=ct,
        charts=rows,
        states=pr["states"],
        subpixel=pr["subpixel_faces"],
        overlap=pr["overlap_samples"],
        native_ok=rep["accepted_mapping"],
        layout_sha=hashlib.sha256(uv.astype("<f4").tobytes()).hexdigest(),
        stored_rgba8_max=stored,
        legacy=legacy,
        seam_probes=edges,
        detail_probes=detail,
        unknown_probes=near,
        worst_face=int(ids[extremes]),
        worst_bary=weights[extremes].tolist(),
        native_ms=rep["total_ms"],
        phase_ms={k: v for k, v in pr.items() if "_ms" in k},
        qa_s=time.monotonic() - t,
        published=False,
    )
    row["independent_material_pass"] = bool(
        rep["accepted_mapping"]
        and stored <= 1
        and all(
            not s["foreign_chart"]
            and not s["unknown_taps"]
            and s["rgb"]["max"] <= 0.08
            and s["rgb"]["p95"] <= 0.028
            and s["alpha"]["max"] <= 0.08
            for s in [legacy, edges, detail]
        )
    )
    row["qa_peak_rss_bytes"] = (
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        if resource
        else None
    )
    save(save_to, row)
    print(folder.name, legacy["rgb"], edges["rgb"], stored, row["independent_material_pass"], flush=True)


if __name__ == "__main__":
    analyze(*map(Path, sys.argv[1:]))
