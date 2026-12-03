"""Trace selected points through both files; independently intersect rays and retain four taps."""

from pathlib import Path
import json, sys, subprocess
from ab import Raw, save
from oracle import linear
from study import NATIVE
import numpy as np
from PIL import Image


def taps(im, uv):
    xy = uv * np.array(im.shape[1::-1]) - 0.5
    lo = np.floor(xy).astype(int)
    frac = xy - lo
    result = []
    for j in (0, 1):
        for i in (0, 1):
            x, y = np.clip(lo + [i, j], 0, np.array(im.shape[1::-1]) - 1)
            rgba = im[y, x].tolist()
            weight = (frac[0] if i else 1 - frac[0]) * (frac[1] if j else 1 - frac[1])
            result.append(dict(x=int(x), y=int(y), weight=float(weight), rgba8=rgba))
    return result


def trace(work):
    source = work / "regress/webp/webp.glb"
    target = work / "ab/baseline.glb"
    s = Raw(source)
    t = Raw(target)
    path = work / "variants/projected128/stage/candidate.glb"
    v = Raw(path)
    keys = json.loads((path.parent / "keys.json").read_text())
    sp, sn, sm = s.faces(keys["source"])
    ix, attrs, mat = t.primitive(0, 0)
    w = np.array(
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
    ids = np.repeat(np.arange(len(ix)), len(w))
    weights = np.tile(w, (len(ix), 1))
    ref = t.color(0, 0, ids, weights)
    out = v.color(0, 0, ids, weights)
    diff = np.max(abs(ref[:, :3] - out[:, :3]), axis=1)
    uv = np.einsum("ij,ijk->ik", weights, attrs["TEXCOORD_0"][ids])
    delta = ref[:, 0] - ref[:, 2]
    indexes = {
        "red_interior": int(np.argmax(delta)),
        "blue_interior": int(np.argmin(delta)),
        "color_transition": int(np.argmin(np.abs(delta - (delta.max() + delta.min()) / 2))),
        "uv_boundary": int(np.argmin(uv[:, 1])),
        "worst_128": int(np.argmax(diff)),
    }
    q = work / "trace.json"
    save(q, [dict(id=int(ids[i]), bary=weights[i].tolist()) for i in indexes.values()])
    actual = json.loads(subprocess.check_output([NATIVE, "trace", source, target, q]))
    oldq = work / "legacy-probes.json"
    save(oldq, [dict(id=r["source"], bary=r["source_bary"]) for r in actual])
    legacy = json.loads(subprocess.check_output([work / "legacy-material", "probe", source, oldq]))
    rows = []
    for (label, i), r, old in zip(indexes.items(), actual, legacy):
        point = np.array(r["world"])
        normal = np.array(r["normal"])
        e = sp[:, 1] - sp[:, 0]
        f = sp[:, 2] - sp[:, 0]
        qvec = np.cross(point - sp[:, 0], e)
        pvec = np.cross(normal, f)
        det = np.einsum("ij,ij->i", pvec, e)
        b = np.einsum("ij,ij->i", point - sp[:, 0], pvec) / det
        c = qvec @ normal / det
        candidates = np.flatnonzero((b > -1e-8) & (c > -1e-8) & (b + c < 1 + 1e-8))
        assert r["source"] in candidates and r["status"] == "PROJECTED"
        k = r["source"]
        np.testing.assert_allclose([1 - b[k] - c[k], b[k], c[k]], r["source_bary"], atol=2e-6)
        independent = s.color(0, 0, [sm[k, 4]], np.array([r["source_bary"]]))[0]
        np.testing.assert_allclose(independent, r["rgba"], atol=1e-10)
        d = s.d["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["extensions"][
            "KHR_texture_transform"
        ]
        u, vv = np.array(r["source_uv"]) * d["scale"]
        z = complex(u, vv) * np.exp(1j * d["rotation"])
        r.update(
            label=label,
            independent=independent.tolist(),
            legacy_rgba=old["rgba_linear"],
            legacy_uv=(np.array([z.real, z.imag]) + d["offset"]).tolist(),
            source_taps=taps(s.image(0)[0], np.array(r["image_uv"])),
            ray_hit_ids=candidates.tolist(),
            atlases={},
        )
        for name in ("projected128", "projected512"):
            o = Raw(work / "variants" / name / "stage/candidate.glb")
            _, a, _ = o.primitive(0, 0)
            uvout = weights[i] @ a["TEXCOORD_0"][ids[i]]
            r["atlases"][name] = dict(
                uv=uvout.tolist(),
                taps=taps(o.image(1)[0], uvout),
                rgba=o.color(0, 0, [ids[i]], weights[i : i + 1])[0].tolist(),
            )
        r["renderer"] = {}
        for label2 in ("current", "lts"):
            f = work / ("corrected-" + label2)
            graph = json.loads((f / "graphs.json").read_text())
            projection = np.array(graph["projection"])
            x, y = np.rint(projection[0] + point @ (projection[1:] - projection[0])).astype(int)
            r["renderer"][graph["blender"]] = dict(
                pixel=[int(x), int(y)],
                readout={
                    name: np.array(Image.open(f / (name + ".png")))[y, x].tolist()
                    for name in ("original", "fixed128", "fixed512")
                },
            )
        rows.append(r)
    save(work / "samples.json", rows)
    print(
        "world/ray, two barycentric systems, source taps, atlas taps and dual Blender readouts:", len(rows)
    )


if __name__ == "__main__":
    trace(Path(sys.argv[1]))
