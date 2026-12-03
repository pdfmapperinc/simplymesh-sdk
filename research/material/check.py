"""Independently decode the candidate, reconstruct texel lineage and measure local appearance."""

import numpy as np
from PIL import Image
from oracle import Raw, read, linear, encode, overlap_pairs, cross

DT = np.dtype(
    [(k, "<i4") for k in ("target", "source", "chart", "state")]
    + [(k, "<f4") for k in ("tb", "tc", "sb", "sc", "distance", "dot")]
    + [(k, "<i4") for k in ("alternatives", "reason", "first_hypothesis", "other_hypothesis")]
)
MASK = np.uint8(
    [
        [24, 25, 28],
        [42, 166, 102],
        [40, 133, 219],
        [240, 140, 30],
        [215, 45, 105],
        [120, 118, 150],
        [245, 20, 20],
    ]
)
LIMITS = dict(
    texel_rgb_bytes=1,
    texel_alpha_bytes=1,
    local_max_linear=0.08,
    local_p95_linear=0.028,
    alpha_max=0.08,
    mask_flips=0,
    overlap=0,
)


def bary(rec, x, y):
    u = rec[x].astype(float)
    v = rec[y].astype(float)
    return np.column_stack((1 - u - v, u, v))


def coverage(uv, n, ids, grid):
    # Strict interiors have unique ownership. Native top-left can choose either face exactly on the shared edge.
    missing = 0
    for face, id_ in zip(uv * n, ids):
        a, b, c = face
        lo = np.maximum(0, np.ceil(face.min(0) - 0.5).astype(int))
        hi = np.minimum(n - 1, np.floor(face.max(0) - 0.5).astype(int))
        x, y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
        p = np.stack((x + 0.5, y + 0.5), axis=-1)
        den = cross(b - a, c - a)
        if abs(den) < 1e-12:
            continue
        v = cross(p - a, c - a) / den
        w = cross(b - a, p - a) / den
        interior = (v > 1e-7) & (w > 1e-7) & (v + w < 1 - 1e-7)
        missing += int(np.sum(interior & (grid["target"][y, x] != id_)))
    return missing


def metrics(diff):
    return dict(
        max=float(diff.max(initial=0)),
        p95=float(np.quantile(diff, 0.95)) if diff.size else 0.0,
        p99=float(np.quantile(diff, 0.99)) if diff.size else 0.0,
    )


def evaluate(src, dst, work, linear_pbr=False):
    native = read(work / "cast.json")
    n = native["size"]
    keys = read(work / "keys.json")
    old, target, out = Raw(src), Raw(dst), Raw(work / "candidate.glb")
    assert (
        old.sha == native["source_sha"]
        and target.sha == native["target_sha"]
        and out.sha == native["candidate_sha"]
    )
    sp, sn, sm = old.faces(keys["source"])
    tp, tn, tm = target.faces(keys["target"])
    assert target.d["nodes"] == out.d["nodes"] and len(target.d["meshes"]) == len(out.d["meshes"])
    rows = []
    violations = []
    for pr in native["primitives"]:
        m, p, mat = (pr[k] for k in ("mesh", "primitive", "material"))
        ix, a, _ = target.primitive(m, p)
        jx, b, jmat = out.primitive(m, p)
        assert jmat == mat and set(a) == set(b)
        for k in a:
            if k not in ("COLOR_0", "TEXCOORD_0"):
                np.testing.assert_array_equal(a[k], b[k])
        if "COLOR_0" in b:
            assert np.all(b["COLOR_0"] == 1)
        oldmat = target.d["materials"][mat]
        newmat = out.d["materials"][mat]
        pbr = newmat["pbrMetallicRoughness"]
        metadata_skip = (
            {"pbrMetallicRoughness", "occlusionTexture"} if linear_pbr else {"pbrMetallicRoughness"}
        )
        assert {k: v for k, v in oldmat.items() if k not in metadata_skip} == {
            k: v for k, v in newmat.items() if k not in metadata_skip
        }
        skip = {"baseColorTexture", "baseColorFactor"}
        if linear_pbr:
            skip.add("metallicRoughnessTexture")
        assert {k: v for k, v in oldmat["pbrMetallicRoughness"].items() if k not in skip} == {
            k: v for k, v in pbr.items() if k not in skip
        }
        binding = pbr["baseColorTexture"]
        assert binding == dict(index=binding["index"], texCoord=0) and pbr["baseColorFactor"] == [1] * 4
        tex = out.d["textures"][binding["index"]]
        image = tex["source"]
        original_binding = oldmat["pbrMetallicRoughness"].get("baseColorTexture", {})
        original_tex = target.d["textures"][original_binding["index"]] if original_binding else {}
        nearest = (
            oldmat.get("alphaMode") == "MASK"
            and "sampler" in original_tex
            and target.d["samplers"][original_tex["sampler"]].get("magFilter") == 9728
        )
        filt = 9728 if nearest else 9729
        assert out.d["images"][image]["mimeType"] == "image/png" and out.d["samplers"][
            tex["sampler"]
        ] == dict(wrapS=33071, wrapT=33071, minFilter=filt, magFilter=filt)
        atlas, data = out.image(image)
        assert data == (work / (pr["stem"] + ".png")).read_bytes()
        grid = np.fromfile(work / (pr["stem"] + ".map"), DT).reshape(n, n)
        covered = np.isin(grid["state"], [1, 2])
        yy, xx = np.where(covered)
        r = grid[covered]
        ti = r["target"]
        si = r["source"]
        w = bary(r, "tb", "tc")
        v = bary(r, "sb", "sc")
        assert min(w.min(), v.min()) >= -2e-6
        assert np.all(sm[si, :4] == tm[ti, :4])
        sample = np.einsum("ij,ijk->ik", w, b["TEXCOORD_0"][tm[ti, 4]])
        np.testing.assert_allclose(sample * n, np.column_stack((xx + 0.5, yy + 0.5)), atol=1.8e-5, rtol=0)
        coord = np.einsum("ij,ijk->ik", w, tp[ti])
        orig = np.einsum("ij,ijk->ik", v, sp[si])
        assert np.max(np.linalg.norm(coord + r["distance"][:, None] * tn[ti] - orig, axis=1)) < 2e-5 * max(
            1, np.ptp(tp, axis=(0, 1)).max()
        )
        np.testing.assert_allclose(r["dot"], np.sum(tn[ti] * sn[si], axis=1), atol=1e-6)
        if old.sha == target.sha:
            assert np.all(ti == si) and np.all(w == v) and np.all(r["state"] == 1)
        rgba = old.color(m, p, sm[si, 4], v)
        expected = np.column_stack((encode(rgba[:, :3]), np.uint8(np.rint(255 * rgba[:, 3]))))
        errors = np.abs(atlas[covered].astype(int) - expected)
        # Independently sample points on both sides of every triangle edge, including the chart perimeter.
        probes = np.array(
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
        tri = np.repeat(np.arange(len(ix)), len(probes))
        weights = np.tile(probes, (len(ix), 1))
        ref = target.color(m, p, tri, weights)
        observed = out.color(m, p, tri, weights)
        diff = np.abs(ref - observed)
        unlit = np.hstack(
            (
                encode(ref[:, :3]).reshape(len(ix), -1, 3),
                encode(observed[:, :3]).reshape(len(ix), -1, 3),
                np.uint8(np.minimum(255, 8 * 255 * diff[:, :3])).reshape(len(ix), -1, 3),
            )
        )
        Image.fromarray(unlit).save(work / (pr["stem"] + "-surface.png"))
        groups = {}
        for chart in np.unique(r["chart"]):
            which = r["chart"] == chart
            group_faces = np.unique(tm[ti[which], 4])
            sel = np.isin(tri, group_faces)
            groups[str(chart)] = dict(
                texels=int(which.sum()),
                rgb_byte_max=int(errors[which, :3].max()),
                rgb_linear=metrics(np.abs(linear(atlas[covered][which, :3] / 255.0) - rgba[which, :3])),
                near_edges=metrics(diff[sel & (np.min(weights, axis=1) < 0.03), :3]),
                surface_rgb=metrics(diff[sel, :3]),
                worst_samples=[
                    dict(
                        triangle=int(tri[j]),
                        bary=weights[j].tolist(),
                        reference=ref[j].tolist(),
                        atlas=observed[j].tolist(),
                    )
                    for j in np.flatnonzero(sel)[np.argsort(diff[sel, :3].max(1))[-3:][::-1]]
                ],
            )
        cutoff = oldmat.get("alphaCutoff", 0.5)
        flips = (
            int(np.sum((ref[:, 3] >= cutoff) != (observed[:, 3] >= cutoff)))
            if oldmat.get("alphaMode") == "MASK"
            else 0
        )
        ids = np.where((tm[:, 0] == tm[ti[0], 0]) & (tm[:, 1] == m) & (tm[:, 2] == p))[0]
        overlap = overlap_pairs(b["TEXCOORD_0"])
        missing = coverage(b["TEXCOORD_0"], n, ids, grid)
        padding_errors = 0
        for y, x in zip(*np.where(grid["state"] == 5)):
            yi, xi = np.ogrid[max(0, y - 3) : min(n, y + 4), max(0, x - 3) : min(n, x + 4)]
            ok = covered[yi, xi]
            d = (yi - y) ** 2 + (xi - x) ** 2
            nearest = ok & (d == np.min(d[ok]))
            ay, ax = np.where(nearest)
            ay += yi.min()
            ax += xi.min()
            if np.any(grid["chart"][ay, ax] != grid["chart"][y, x]) or not np.any(
                np.all(atlas[ay, ax] == atlas[y, x], axis=1)
            ):
                padding_errors += 1
        row = dict(
            material=mat,
            charts=groups,
            source_positive_overlap_pairs=overlap_pairs(a["TEXCOORD_0"]),
            atlas_positive_overlap_pairs=overlap,
            strict_interior_misses=missing,
            padding_errors=padding_errors,
            decoded_byte_max=errors.max(0).tolist(),
            surface_rgb=metrics(diff[:, :3]),
            surface_alpha=metrics(diff[:, 3]),
            mask_flips=flips,
            per_face_probes=len(probes),
            atlas_bytes=len(data),
            target_sha=target.sha,
        )
        if (
            errors[:, :3].max() > LIMITS["texel_rgb_bytes"]
            or errors[:, 3].max() > LIMITS["texel_alpha_bytes"]
        ):
            violations.append("decoded_texel")
        if overlap or missing or padding_errors:
            violations.append("uv_coverage_or_padding")
        if any(
            g["surface_rgb"]["p95"] > LIMITS["local_p95_linear"]
            or g["surface_rgb"]["max"] > LIMITS["local_max_linear"]
            for g in groups.values()
        ):
            violations.append("local_surface_color")
        if row["surface_alpha"]["max"] > LIMITS["alpha_max"] or flips:
            violations.append("alpha_coverage")
        rows.append(row)
    return dict(passed=not violations, violations=sorted(set(violations)), primitives=rows)
