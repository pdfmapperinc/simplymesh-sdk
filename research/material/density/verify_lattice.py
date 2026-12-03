"""Verify a source-lattice repack without using the packer's SAT mask or its reported success."""

import sys, subprocess
from pathlib import Path
import numpy as np
from analyze import effective
from oracle import Raw, save, read, digest, overlap_pairs
from check import DT
from study import publish, CLI, geometry
from real.assessment import reviewed_render
from reliability.cleanup import compact, validator, cost


def certify(source, candidate, folder):
    a, b = Raw(source), Raw(candidate)
    n = read(folder / "plan.json")["size"]
    stage = folder / "stage"
    old, suv, im = effective(a)
    _, uv, newim = effective(b)
    src = a.image(im)[0]
    dst = b.image(newim)[0]
    charts = np.asarray(read(stage / "p0.charts.json"))
    plan = read(stage / "cast.json")
    pr = plan["primitives"][0]
    offsets = np.asarray(pr["island_shifts"])
    assert src.shape == dst.shape == (n, n, 4)
    ma = a.d["materials"][0]
    mb = b.d["materials"][0]
    bind = mb["pbrMetallicRoughness"]["baseColorTexture"]
    assert set(bind) <= {"index", "texCoord"} and bind.get("texCoord", 0) == 0
    for k in set(ma) | set(mb):
        if k != "pbrMetallicRoughness":
            assert ma.get(k) == mb.get(k)
    for k in set(ma["pbrMetallicRoughness"]) | set(mb["pbrMetallicRoughness"]):
        if k != "baseColorTexture":
            assert ma["pbrMetallicRoughness"].get(k, [1] * 4 if k == "baseColorFactor" else None) == mb[
                "pbrMetallicRoughness"
            ].get(k)
    image = b.d["textures"][bind["index"]]
    assert b.d["samplers"][image["sampler"]] == dict(minFilter=9729, magFilter=9729, wrapS=33071, wrapT=33071)
    ix, aa, _ = a.primitive(0, 0)
    _, bb, _ = b.primitive(0, 0)
    assert np.array_equal(aa["POSITION"], bb["POSITION"]) and a.d["nodes"] == b.d["nodes"]
    assert set(aa) == set(bb)
    for key in set(aa) - {"POSITION", "NORMAL", "TEXCOORD_0"}:
        assert np.array_equal(aa[key], bb[key])
    if "NORMAL" in aa:
        np.testing.assert_allclose(
            aa["NORMAL"] / np.linalg.norm(aa["NORMAL"], axis=2)[:, :, None],
            bb["NORMAL"] / np.linalg.norm(bb["NORMAL"], axis=2)[:, :, None],
            atol=2e-6,
            rtol=0,
        )
    precision = float(abs(uv * n - suv * n - offsets[charts, None, :]).max())
    assert precision < 0.001
    assert np.all(uv >= 0) and np.all(uv <= 1)
    assert overlap_pairs(uv) == 0
    scalar = read(folder / "qa.json")
    assert scalar["independent_material_pass"] and scalar["stored_rgba8_max"] <= 1
    g = np.memmap(stage / "p0.map", DT, mode="r", shape=(n, n))
    footprint = np.full((n, n), -1, np.int16)
    # Sweep each decoded triangle through horizontal 2-pixel strips. Clip to the strip,
    # then enumerate the horizontal interval of centres whose bilinear kernel touches it.
    for f, t in enumerate(uv * n):
        chart = int(charts[f])
        lo = max(0, int(np.ceil(t[:, 1].min() - 1.5)))
        hi = min(n - 1, int(np.floor(t[:, 1].max() + 0.5)))
        ys = np.arange(lo, hi + 1)
        low = ys - 0.5
        high = ys + 1.5
        left = np.full(len(ys), np.inf)
        right = -left.copy()
        for k in range(3):
            x, y = t[k]
            xx, yy = t[(k + 1) % 3]
            valid = (y >= low) & (y <= high)
            left[valid] = np.minimum(left[valid], x)
            right[valid] = np.maximum(right[valid], x)
            if abs(yy - y) > 1e-15:
                for bound in (low, high):
                    u = (bound - y) / (yy - y)
                    valid = (u >= 0) & (u <= 1)
                    points = x + u[valid] * (xx - x)
                    left[valid] = np.minimum(left[valid], points)
                    right[valid] = np.maximum(right[valid], points)
        for y, x0, x1 in zip(ys, left, right):
            if x0 > x1:
                continue
            span = footprint[y, max(0, int(np.ceil(x0 - 1.5))) : min(n, int(np.floor(x1 + 0.5)) + 1)]
            if np.any((span >= 0) & (span != chart)):
                raise ValueError("independent_chart_collision")
            span[:] = chart
    binding = ma["pbrMetallicRoughness"]["baseColorTexture"]
    texture = a.d["textures"][binding["index"]]
    sampler = a.d["samplers"][texture["sampler"]] if "sampler" in texture else {}

    def address(x, mode):
        if mode == 10497:
            return x % n
        if mode == 33071:
            return np.clip(x, 0, n - 1)
        if mode == 33648:
            return np.minimum(x % (2 * n), 2 * n - 1 - x % (2 * n))
        raise ValueError("unsupported_wrap")

    count = 0
    landmarks = []
    for y0 in range(0, n, 16):
        patch = footprint[y0 : y0 + 16]
        dy, x = np.where(patch >= 0)
        y = y0 + dy
        ids = patch[dy, x]
        d = offsets[ids]
        sx = address(x - d[:, 0], sampler.get("wrapS", 10497))
        sy = address(y - d[:, 1], sampler.get("wrapT", 10497))
        assert np.array_equal(dst[y, x], src[sy, sx])
        rr = g[y, x]
        assert np.array_equal(rr["chart"], ids) and np.all(np.isin(rr["state"], [1, 5]))
        if len(x):
            i = len(x) // 2
            landmarks.append(
                dict(
                    target=[int(x[i]), int(y[i])],
                    source=[int(sx[i]), int(sy[i])],
                    chart=int(ids[i]),
                    rgba8=dst[y[i], x[i]].tolist(),
                )
            )
        count += len(x)
    counts = scalar["charts"]
    assert not any(c["empty"] for c in counts)
    probes = pr["subpixel_source_probes"]
    assert len(probes) == sum(c["no_centers"] for c in counts)
    for z in probes:
        assert z["source"] == z["face"] and z["known"]
        ref = a.color(0, 0, [z["face"]], np.array([z["bary"]]))
        act = b.color(0, 0, [z["face"]], np.array([z["bary"]]))
        assert abs(ref - act).max() <= 1 / 255
    return dict(
        candidate_sha=b.sha,
        source_sha=a.sha,
        required_taps=count,
        permitted_centerless_probes=len(probes),
        max_pixel_shift_roundoff=precision,
        landmarks=landmarks,
        exact_all_footprint_bytes=True,
    )


def verify(source, reference, folder, clean=False):
    if not __debug__:
        raise RuntimeError("QA needs assertions")
    stage = folder / "stage"
    native = read(stage / "cast.json")
    parent = stage / "candidate.glb"
    assert native["accepted_mapping"] and digest(parent) == native["candidate_sha"]
    if clean:
        assert digest(folder / "verified.glb") == digest(parent)
        out = folder / "cleanup"
        out.mkdir()
        candidate = out / "candidate.glb"
        graph = compact(parent, candidate)
        save(out / "graph.json", graph)
    else:
        out = folder
        candidate = parent
    hashes = [digest(source), digest(reference), digest(candidate)]
    if reference != source:
        manifest = read(source.parent / "manifest.json")
        subprocess.run(
            [CLI, "validate", source.parent / "manifest.json"], check=True, stdout=subprocess.DEVNULL
        )
        assert any(v["sha256"] == hashes[0] and not v["fallback"] for v in manifest["lods"])
        assert digest(source.parent / "source_original.glb") == hashes[1]
    cert = certify(source, candidate, folder)
    assert cert["candidate_sha"] == hashes[2]
    geom = geometry([CLI, "quality", source, candidate])
    scan = geometry([CLI, "intersections", source, candidate])
    assert geom["same_pivots"] and geom["world_bounds_delta_over_diagonal"] == 0
    assert all(not (set(p["quality"]["violations"]) - {"uv_p95_budget_exceeded"}) for p in geom["primitives"])
    assert (
        scan["sha256"] == hashes[2]
        and scan["candidate"]["status"] == "passed"
        and not (scan["candidate"]["new_forbidden"] or scan["candidate"]["new_uncertain"])
    )
    visual = reviewed_render(reference, candidate, out / "render")
    other = reviewed_render(source, candidate, out / "render-target") if source != reference else visual
    assert visual["passed"] and other["passed"] and max(visual["mae"], other["mae"]) <= 0.04
    checked = validator(candidate)
    assert not checked["errors"]
    publish(
        source,
        reference,
        candidate,
        dict(passed=True, hashes=hashes),
        out / "verified.glb",
        folder / "cancel",
    )
    save(
        out / "accepted.json",
        dict(
            certificate=cert,
            visual=visual,
            target_visual=other,
            geometry=geom,
            scan=scan["candidate"]["status"],
            new_forbidden=scan["candidate"]["new_forbidden"],
            new_uncertain=scan["candidate"]["new_uncertain"],
            validator=checked,
            cost=cost(candidate),
            source=hashes[0],
            reference=hashes[1],
            sha=hashes[2],
        ),
    )
    print(out, cert["required_taps"], visual["mae"], hashes[2], flush=True)


if __name__ == "__main__":
    verify(*map(Path, sys.argv[1:4]), clean="--clean" in sys.argv[4:])
