"""A/B/C shadow experiment. Replayed corner lineage may propose, never override, a spatial veto."""

from collections import defaultdict
import sys
import time
import numpy as np
from common import ROOT, BASE, ai_sources, read, save, digest, run, BLENDER

sys.path[:0] = [
    str(ROOT / "research/material/density"),
    str(ROOT / "research/material"),
    str(ROOT / "research/material/real"),
    str(ROOT / "research/material/reliability"),
]
from analyze import effective, world
from check import DT, bary, metrics
from real.assessment import PROBES
from fixtures import decode_glb, view, png_bytes, save as write
from oracle import Raw, encode


def table(src, lod, path):
    s, t = Raw(src), Raw(lod)
    ix = s.primitive(0, 0)[0]
    c = np.fromfile(path, "<u4").reshape(-1, 3)
    wedges = ix.reshape(-1)[c]
    oriented = defaultdict(list)
    incident = defaultdict(set)
    for i, face in enumerate(ix):
        for j in range(3):
            incident[int(face[j])].add(i)
            oriented[tuple(np.roll(face, -j))].append((i, j))
    sw, tw = world(s), world(t)
    suv, tuv = effective(s)[1], effective(t)[1]
    normals = []
    for obj in (s, t):
        data = obj.primitive(0, 0)[1]["NORMAL"]
        normals.append(data / np.linalg.norm(data, axis=2, keepdims=True))
    assert (
        s.d["materials"] == t.d["materials"]
        and s.d.get("samplers", []) == t.d.get("samplers", [])
        and s.d["textures"] == t.d["textures"]
    )
    assert s.image(effective(s)[2])[1] == t.image(effective(t)[2])[1]
    code = np.full(len(c), -1, int)
    rot = np.zeros(len(c), int)
    support = []
    assert len(c) == len(tw)
    for i, key in enumerate(wedges):
        support.append(set.union(*(incident[int(v)] for v in key)))
        matches = oriented[tuple(key)]
        if len(matches) != 1:
            continue
        f, j = matches[0]
        # Same oriented triangle, same bound material and texture verified by the byte-identical production replay.
        # Check positions and all three effective corner UVs independently of the simplifier IDs.
        if (
            np.max(np.abs(np.roll(sw[f], -j, axis=0) - tw[i])) <= 1e-8
            and np.max(np.abs(np.roll(normals[0][f], -j, axis=0) - normals[1][i])) <= 2e-6
            and np.max(np.abs(np.roll(suv[f], -j, axis=0) - tuv[i])) * 2048 < 0.001
        ):
            code[i] = f
            rot[i] = j
    return code, rot, support


def pad(states, charts, pixels):
    n = len(states)
    valid = np.isin(states, [1, 2])
    best = np.full(states.shape, 10, np.int8)
    owner = np.full(states.shape, -1, np.int32)
    tie = np.zeros(states.shape, bool)
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            d = dx * dx + dy * dy
            if not (0 < d <= 9):
                continue
            dst = (slice(max(0, -dy), min(n, n - dy)), slice(max(0, -dx), min(n, n - dx)))
            src = (slice(max(0, dy), min(n, n + dy)), slice(max(0, dx), min(n, n + dx)))
            ok = (states[dst] == 0) & valid[src]
            replace = ok & (d < best[dst])
            same = ok & (d == best[dst])
            tie[dst] |= same & (owner[dst] != charts[src])
            best[dst][replace] = d
            owner[dst][replace] = charts[src][replace]
            tie[dst][replace] = False
            pixels[dst][replace] = pixels[src][replace]
    good = (states == 0) & (best <= 9) & ~tie
    states[good] = 5
    charts[good] = owner[good]
    pixels[(states == 0)] = 0


def method(label, folder, src, lod, out, code, rot, support, n):
    start = time.monotonic()
    stage = folder / "stage"
    native = read(stage / "cast.json")
    assert native["source_sha"] == digest(src) and native["target_sha"] == digest(lod)
    model = Raw(src)
    reference = Raw(lod)
    original = stage / "diagnostic-only.glb"
    g = np.memmap(stage / "p0.map", DT, mode="r", shape=(n, n))
    make = n == 512
    if make:
        obj = Raw(original)
        idx = effective(obj)[2]
        image = obj.image(idx)[0]
        pixels = image.copy()
        states = g["state"].copy()
        charts = g["chart"].copy()
        outside = states == 5
        states[outside] = 0
        charts[outside] = -1
        pixels[outside] = 0
    stats = defaultdict(int)
    unknown = defaultdict(int)
    for y in range(0, n, 16):
        band = g[y : y + 16]
        for where, state in (("ambiguous", 3), ("unmapped", 4)):
            faces = band["target"][band["state"] == state]
            stats[where] += len(faces)
            for f in faces:
                unknown[(where, int(f), bool(code[f] >= 0))] += 1
        yy, xx = np.where(band["state"] == 2)
        records = band[yy, xx]
        gy = y + yy
        faces = records["target"]
        sources = records["source"]
        agree = (code[faces] >= 0) & (code[faces] == sources)
        stats["spatial_valid"] += len(faces)
        stats["verified_exact"] += int(agree.sum())
        stats["different_spatial_id_on_certifiable_face"] += int(((code[faces] >= 0) & ~agree).sum())
        if label == "C":
            supported = np.fromiter(
                (int(f) in support[int(t)] for t, f in zip(faces, sources)), bool, count=len(faces)
            )
            stats["supported_spatial"] += int((supported & ~agree).sum())
            stats["spatial_fallback"] += int((~supported & ~agree).sum())
        if make and label == "B":
            states[gy[~agree], xx[~agree]] = 4
            pixels[gy[~agree], xx[~agree]] = 0
        if make and label != "A" and agree.any():
            actual = bary(records[agree], "tb", "tc")
            tr = faces[agree]
            shifted = np.take_along_axis(actual, (np.arange(3)[None, :] - rot[tr, None]) % 3, axis=1)
            vals = model.color(0, 0, code[tr], shifted)
            pixels[gy[agree], xx[agree]] = np.column_stack([encode(vals[:, :3]), np.rint(vals[:, 3] * 255)])
            states[gy[agree], xx[agree]] = 1
    confirmed = stats["verified_exact"] if label == "B" else stats["spatial_valid"]
    if label == "B":
        stats["unmapped"] += stats["spatial_valid"] - confirmed
    result = dict(
        method=label,
        resolution=n,
        confirmed=confirmed,
        counts=dict(stats),
        original_unknowns=[
            dict(state=k[0], face=k[1], topological_certificate=k[2], count=v)
            for k, v in sorted(unknown.items())
        ],
        false_promotions_of_spatial_veto=0,
        wrong_sources_on_changed_real_faces="NOT_MEASURED",
        published=False,
    )
    if make:
        pad(states, charts, pixels)
        if label == "A":
            assert np.array_equal(image, pixels) and np.array_equal(states, g["state"])
            candidate = original
        else:
            d, b = decode_glb(original)
            b = bytearray(b)
            d["images"][idx]["bufferView"] = view(d, b, png_bytes(pixels))
            candidate = out / (label + "-diagnostic.glb")
            write(candidate, d, b)
        obj = Raw(candidate)
        ids = np.repeat(np.arange(len(code)), 7)
        w = np.tile(PROBES, (len(code), 1))
        errors = abs(reference.color(0, 0, ids, w) - obj.color(0, 0, ids, w))
        focus = np.array([[0.1, 0.15, 0.75]])
        result.update(
            rgb=metrics(errors[:, :3]),
            alpha=metrics(errors[:, 3]),
            face4113=dict(
                source=int(code[4113]),
                votes=sorted(support[4113]),
                reference=reference.color(0, 0, [4113], focus)[0].tolist(),
                actual=obj.color(0, 0, [4113], focus)[0].tolist(),
            ),
            atlas_equal_A=bool(np.array_equal(pixels, image)),
            sha=digest(candidate),
        )
        assert sum(np.isin(states, [1, 2]).ravel()) == confirmed
        render = out / ("render-" + label)
        result["algorithm_seconds"] = time.monotonic() - start
        result["render_timing"] = run(
            [
                sys.executable,
                ROOT / "tools/visual_qa.py",
                "--blender",
                BLENDER,
                "--source",
                src,
                "--candidate",
                candidate,
                "--out",
                render,
                "--size",
                256,
            ],
            out / (label + "-render.log"),
        )
        result["visual"] = next(iter(read(render / "visual_report.json")["comparisons"].values()))
    result["total_seconds"] = time.monotonic() - start
    return result


if __name__ == "__main__":
    import resource

    src = ai_sources()["rock-3"]
    lod = BASE / "ai/rock-3/independent/LOD0.glb"
    out = BASE / "provenance"
    assert (
        digest(out / "replay.glb")
        == digest(lod)
        == "dcec7fc3b73a93232295bd71df0654acfa57bb5604b5a548ad3649c5fc015645"
    )
    start = time.monotonic()
    code, rot, support = table(src, lod, out / "corners.u32")
    label = sys.argv[1]
    if label == "C":
        traces = read(BASE / "material/reports/spatial-vetoes.json")
        save(
            out / "veto-audit.json",
            [
                dict(
                    pixel=r["pixel"],
                    face=r["target"],
                    state=r["status"],
                    original_reason=r["reason"],
                    exact_source=int(code[r["target"]]),
                    candidate_faces=sorted(support[r["target"]]),
                    ray_candidates=[
                        dict(
                            face=x["triangle"],
                            dot=x["dot"],
                            distance=x["distance"],
                            material=x["material"],
                            proposed=x["triangle"] in support[r["target"]],
                        )
                        for x in r["rays"]
                    ],
                    decision="preserve_spatial_veto",
                )
                for r in traces
            ],
        )

    report = dict(
        source=digest(src),
        lod=digest(lod),
        corner_bytes=(out / "corners.u32").stat().st_size,
        corner_sha=digest(out / "corners.u32"),
        certified_faces=int(sum(code >= 0)),
        changed_or_unproven=int(sum(code < 0)),
        table_seconds=time.monotonic() - start,
        rows=[],
    )
    for n in (512, 1024, 2048):
        report["rows"].append(
            method(label, BASE / "material" / f"E-{n}", src, lod, out, code, rot, support, n)
        )
    report["max_python_process_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )
    save(out / (label + ".json"), report)
