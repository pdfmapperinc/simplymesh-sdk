"""Scalar-channel QA over independently decoded GLB. Reference RGB bytes are linear data."""

import numpy as np
from check import DT, bary, metrics
from oracle import Raw, read

LIMITS = {"stored_max": 0.5 / 255 + 1e-5, "surface_max": 1 / 255 + 1e-5, "surface_p95": 0.5 / 255 + 1e-5}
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
CHANNELS = {
    "occlusion": ("occlusionTexture", 0),
    "roughness": ("metallicRoughnessTexture", 1),
    "metallic": ("metallicRoughnessTexture", 2),
}


def slot(material, name):
    key, _ = CHANNELS[name]
    return (material if name == "occlusion" else material.get("pbrMetallicRoughness", {})).get(key)


def effective(material, name, values):
    if name == "occlusion":
        strength = material.get("occlusionTexture", {}).get("strength", 1)
        return 1 + strength * (values - 1)
    return material.get("pbrMetallicRoughness", {}).get(name + "Factor", 1) * values


def decoded(raw, m, p, faces, weights, name):
    _, attributes, mid = raw.primitive(m, p)
    mat = raw.d["materials"][mid]
    binding = slot(mat, name)
    if binding is None:
        return np.ones(len(faces))
    tr = binding.get("extensions", {}).get("KHR_texture_transform", {})
    uv = np.einsum(
        "ij,ijk->ik",
        weights,
        attributes["TEXCOORD_" + str(tr.get("texCoord", binding.get("texCoord", 0)))][faces],
    )
    uv = uv * np.array(tr.get("scale", [1, 1]))
    angle = tr.get("rotation", 0)
    z = (uv[:, 0] - 1j * uv[:, 1]) * np.exp(1j * angle)
    uv = np.column_stack((z.real, -z.imag)) + tr.get("offset", [0, 0])
    tex = raw.d["textures"][binding["index"]]
    s = raw.d["samplers"][tex["sampler"]] if "sampler" in tex else {}
    pic = raw.image(tex.get("extensions", {}).get("EXT_texture_webp", {}).get("source", tex.get("source")))[
        0
    ]
    channel = CHANNELS[name][1]
    h, w = pic.shape[:2]
    xy = uv * [w, h]

    def address(index, size, mode):
        if mode == 33071:
            return np.clip(index, 0, size - 1)
        if mode == 10497:
            return index % size
        if mode == 33648:
            return size - 1 - abs((index % (2 * size)) - (size - 0.5)) + 0.5
        raise ValueError("unknown wrap")

    def tap(coords):
        x = address(coords[:, 0], w, s.get("wrapS", 10497)).astype(int)
        y = address(coords[:, 1], h, s.get("wrapT", 10497)).astype(int)
        return pic[y, x, channel] / 255.0

    if s.get("magFilter", 9729) == 9728:
        return tap(np.floor(xy).astype(int))
    q = xy - 0.5
    b = np.floor(q).astype(int)
    f = q - b
    return sum(
        tap(b + [i, j]) * (f[:, 0] if i else 1 - f[:, 0]) * (f[:, 1] if j else 1 - f[:, 1])
        for j in (0, 1)
        for i in (0, 1)
    )


def evaluate(src, dst, stage, candidate=None):
    source, target, out = Raw(src), Raw(dst), Raw(candidate or stage / "candidate.glb")
    keys = read(stage / "keys.json")
    report = read(stage / "cast.json")
    errors = []
    rows = []
    assert source.sha == report["source_sha"] and target.sha == report["target_sha"]
    if candidate is None:
        assert out.sha == report["candidate_sha"]
    for prim in report["primitives"]:
        m, p, mid, n = prim["mesh"], prim["primitive"], prim["material"], report["size"]
        tmat = target.d["materials"][mid]
        omat = out.d["materials"][mid]
        grid = np.fromfile(stage / (prim["stem"] + ".map"), DT).reshape(n, n)
        inside = grid["target"] >= 0
        good = np.isin(grid["state"], [1, 2])
        rec = grid[good]
        if not len(rec):
            raise ValueError("no known surface")
        y, x = np.where(good)
        source_faces = np.array([k["triangle"] for k in keys["source"]])[rec["source"]]
        target_faces = np.array([k["triangle"] for k in keys["target"]])[rec["target"]]
        tri = np.repeat(np.arange(len(target.primitive(m, p)[0])), len(PROBES))
        weights = np.tile(PROBES, (len(tri) // len(PROBES), 1))
        chart_face = np.full(len(tri) // len(PROBES), -1)
        chart_face[target_faces] = rec["chart"]
        charts = chart_face[tri]
        # Every face is sampled near all three edges, a conservative superset of material boundaries.
        edge = np.min(weights, axis=1) <= 0.021
        stats = {}
        for name, (_, j) in CHANNELS.items():
            new = slot(omat, name)
            old = slot(tmat, name)
            assert (new is None) == (old is None)
            assert effective(tmat, name, 0) == effective(omat, name, 0) and effective(
                tmat, name, 1
            ) == effective(omat, name, 1)
            stored = 0.0
            if new is not None:
                assert new.get("texCoord", 0) == 0 and "extensions" not in new
                tex = out.d["textures"][new["index"]]
                assert out.d["samplers"][tex["sampler"]] == dict(
                    wrapS=33071, wrapT=33071, minFilter=9729, magFilter=9729
                )
                val = out.image(tex["source"])[0][y, x, j] / 255.0
                expected = decoded(source, m, p, source_faces, bary(rec, "sb", "sc"), name)
                stored = float(abs(expected - val).max())
            a = effective(tmat, name, decoded(target, m, p, tri, weights, name))
            b = effective(omat, name, decoded(out, m, p, tri, weights, name))
            diff = abs(a - b)
            dist = metrics(diff)
            by_chart = {str(c): metrics(diff[charts == c]) for c in np.unique(charts)}
            flips = int(np.sum((a >= 0.5) != (b >= 0.5))) if name == "metallic" else 0
            stats[name] = dict(
                surface=dist,
                stored_max=stored,
                chart=by_chart,
                edge=metrics(diff[edge]),
                threshold_flips=flips,
            )
            if (
                stored > LIMITS["stored_max"]
                or flips
                or any(
                    d["max"] > LIMITS["surface_max"] or d["p95"] > LIMITS["surface_p95"]
                    for d in by_chart.values()
                )
            ):
                errors.append("linear_" + name)
        if not np.all(good[inside]):
            errors.append("linear_incomplete_mapping")
        rows.append(dict(material=mid, coverage=float(good.sum() / inside.sum()), channels=stats))
    return dict(
        passed=not errors,
        violations=sorted(set(errors)),
        limits=LIMITS,
        primitives=rows,
        candidate_sha=out.sha,
    )
