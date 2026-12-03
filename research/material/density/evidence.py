"""Curate bounded numerical witnesses, complete-chart summaries, masks, and comparison plates."""

import shutil, sys
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from asset_corpus import TEXTURES

from collections import defaultdict
import numpy as np
from PIL import Image
from analyze import effective, world
from oracle import Raw, read, save, digest
from check import DT, MASK, metrics
from real.assessment import PROBES
from reliability.evidence import plate


def rendering(folder):
    comp = next(iter(read(folder / "visual_report.json")["comparisons"].values()))
    return dict(
        iou=comp["worst_iou"],
        mae=max(v["masked_rgb_mae_linear"] or 0 for v in comp["views"]),
        passed=comp["passed_sampled_views"],
        views=comp["views"],
    )


def prim_stats(target, out, chart_ids):
    ix, attrs, m = out.primitive(0, 0)
    uv = attrs["TEXCOORD_0"]
    p = world(out)
    charts = np.asarray(chart_ids)
    adjacency = defaultdict(list)
    for t in range(len(ix)):
        for j, k in ((0, 1), (1, 2), (2, 0)):
            a, b = p[t, j], p[t, k]
            adjacency[tuple(sorted((tuple(a), tuple(b))))].append((t, j, k))
    ids = []
    ww = []
    for edge, faces in adjacency.items():
        if len(faces) == 2 and charts[faces[0][0]] == charts[faces[1][0]]:
            continue
        for f, j, k in faces:
            w = np.array([0.001] * 3)
            w[j] = 0.499
            w[k] = 0.5
            ids.append(f)
            ww.append(w)
    ids = np.array(ids)
    ww = np.array(ww)
    if len(ids):
        error = metrics(abs(target.color(0, 0, ids, ww) - out.color(0, 0, ids, ww))[:, :3])
    else:
        error = None
    a, b = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    l = np.linalg.norm(a, axis=1)
    mat = np.zeros((len(p), 2, 2))
    mat[:, 0, 0] = l
    mat[:, 0, 1] = (a * b).sum(1) / l
    mat[:, 1, 1] = np.linalg.norm(np.cross(a, b), axis=1) / l
    jac = np.stack([uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]], axis=2) @ np.linalg.inv(mat)
    sv = np.linalg.svd(jac, compute_uv=False)
    aniso = sv[:, 0] / np.maximum(1e-30, sv[:, 1])
    return dict(
        seam_local=dict(count=len(ids), rgb=error),
        target_anisotropy_max_by_chart=[float(aniso[charts == j].max()) for j in range(charts.max() + 1)],
    )


def collect(work, archive, src, target, holdout):
    assert digest(holdout) == read(archive / "reports/holdout-selection.json")["sha256"]
    b, r, c = archive / "benchmarks", archive / "reports", archive / "comparisons"
    records = {}
    charts = {}
    plots = []
    masks = []
    for folder in sorted((work / "rock").iterdir()):
        key = folder.name
        qa = read(folder / "qa.json")
        target_path = target if key.startswith("E") else src
        cur = Raw(target_path)
        f = next((folder / "stage").glob("*.glb"))
        candidate = Raw(f)
        labels = read(folder / "stage/p0.charts.json")
        extra = prim_stats(cur, candidate, labels)
        charts[key] = qa.pop("charts")
        rows = charts[key]
        for row, d in zip(rows, extra["target_anisotropy_max_by_chart"]):
            row["target_anisotropy_max"] = d
        qa.update(
            visual=rendering(folder / "render"),
            geometry=read(folder / "geometry.json"),
            intersection={
                k: v
                for k, v in read(folder / "intersections.json")["candidate"].items()
                if k
                in ("status", "new_forbidden", "new_uncertain", "confirmed", "remaining_source_forbidden")
            },
            seam_local=extra["seam_local"],
            empty_charts=sum(z["empty"] for z in rows),
            num_charts=len(labels) and len(rows),
            padding_conflicts=read(folder / "stage/cast.json")["primitives"][0]["padding_conflicts"],
            qa_tree=read(folder / "qa-tree.json"),
            visual_tree=read(folder / "visual-tree.json"),
        )
        records[key] = qa
        if key.startswith("E-") and key.endswith("-512-3"):
            n = qa["plan"]["size"]
            grid = np.memmap(folder / "stage/p0.map", DT, mode="r", shape=(n, n))
            states = grid["state"][:: max(1, n // 384), :: max(1, n // 384)]
            masks.append((key + " | coverage", Image.fromarray(MASK[states])))
            uv = candidate.primitive(0, 0)[1]["TEXCOORD_0"]
            ct = len(uv)
            ids = np.repeat(np.arange(ct), 7)
            ww = np.tile(PROBES, (ct, 1))
            err = (
                abs(cur.color(0, 0, ids, ww)[:, :3] - candidate.color(0, 0, ids, ww)[:, :3])
                .max(1)
                .reshape(ct, 7)
                .max(1)
            )
            face = grid["target"][:: max(1, n // 384), :: max(1, n // 384)]
            heat = np.zeros((*face.shape, 3), np.uint8)
            valid = face >= 0
            v = err[face[valid]]
            heat[valid] = np.column_stack(
                (np.minimum(255, v / 0.08 * 255), np.minimum(200, v / 0.3 * 200), np.zeros_like(v))
            ).astype(np.uint8)
            masks.append((key + " | face max / red at 0.08", Image.fromarray(heat)))
            owner = grid["chart"][:: max(1, n // 384), :: max(1, n // 384)]
            o = np.zeros((*owner.shape, 3), np.uint8)
            ok = owner >= 0
            o[ok] = (np.array([37, 71, 131]) * (owner[ok, None] + 1)) % 224 + 20
            masks.append((key + " | chart ownership", Image.fromarray(o)))
            preview = (
                Image.open(folder / "stage/p0.png").convert("RGBA").resize((192, 192), Image.Resampling.BOX)
            )
            plots.extend(
                [
                    (key + " | atlas (veto)", preview),
                    (
                        key + " | render",
                        Image.open(next((folder / "render").glob("candidate-0-*")) / "diagonal.png"),
                    ),
                    (
                        key + " | difference",
                        Image.open(next((folder / "render").glob("difference-*")) / "diagonal.png"),
                    ),
                ]
            )
        for fun in (Raw.image, Raw.acc, Raw.primitive):
            fun.cache_clear()
    save(b / "resolution-ladder.json", records)
    save(b / "charts.json", charts)
    plate(c / "density-and-veto.png", plots, 3)
    plate(c / "coverage-errors-ownership.png", masks, 3)
    verified = {}
    panels = []
    for name in ("original", "LOD0"):
        folder = work / ("repack-" + name)
        summ = read(folder / "qa.json")
        small = read(folder / "cleanup/accepted.json")
        parent = read(folder / "accepted.json")
        verified[name] = dict(
            native=read(folder / "run.json"),
            qa={k: v for k, v in summ.items() if k != "charts"},
            parent=parent,
            clean=small,
            translations=read(folder / "stage/cast.json")["primitives"][0]["island_shifts"],
            phases={k: read(folder / (k + "-tree.json")) for k in ("qa", "verify", "cleanup")},
        )
        pic = folder / "cleanup/render"
        panels.extend(
            [
                (name + " | original", Image.open(pic / "before/diagonal.png")),
                (name + " | verified repack", Image.open(next(pic.glob("candidate-0-*")) / "diagonal.png")),
                (name + " | difference", Image.open(next(pic.glob("difference-*")) / "diagonal.png")),
            ]
        )
    pic = work / "repack-LOD0/cleanup/render-target"
    panels.extend(
        [
            ("LOD0 | pass-through", Image.open(pic / "before/diagonal.png")),
            ("LOD0 | same geometry", Image.open(next(pic.glob("candidate-0-*")) / "diagonal.png")),
            ("LOD0 | difference", Image.open(next(pic.glob("difference-*")) / "diagonal.png")),
        ]
    )
    plate(c / "accepted-repacks.png", panels, 3)
    save(b / "repack.json", verified)
    # Evidence for independent UV convention from the third glTF implementation.
    bab = {}
    panels = []
    for name in ("signed", "positive", "axis", "uniform"):
        before = np.asarray(Image.open(work / "babylon" / (name + ".png")).convert("RGBA"))
        bab[name] = {}
        for variant in ("normative", "after", "opposite", "ignore"):
            q = np.asarray(Image.open(work / "babylon" / (name + "-" + variant + ".png")).convert("RGBA"))
            mask = (before[:, :, 3] > 0) & (q[:, :, 3] > 0)
            assert mask.sum() > 1000
            d = abs(before[mask, :3].astype(int) - q[mask, :3])
            bab[name][variant] = dict(
                mean_rgb8=float(d.mean()),
                max_rgb8=int(d.max()),
                pixels=int(mask.sum()),
                changed=int(sum(d.max(1) > 0)),
            )
        if name in ("signed", "positive"):
            for suffix in ("", "-normative", "-after", "-ignore"):
                p = work / "babylon" / (name + suffix + ".png")
                panels.append((name + (suffix or "-bound"), Image.open(p)))
                if name == "signed":
                    shutil.copyfile(p, c / ("babylon-" + p.name))
    plate(c / "third-renderer.png", panels, 4)
    save(r / "babylon.json", bab)
    h = {}
    for folder in sorted((work / "holdout").iterdir()):
        row = dict(run=read(folder / "run.json"))
        if (folder / "qa.json").exists():
            row["qa"] = read(folder / "qa.json")
        if (folder / "render/visual_report.json").exists():
            row["visual"] = rendering(folder / "render")
        if (folder / "cleanup/accepted.json").exists():
            row["accepted"] = read(folder / "cleanup/accepted.json")
        if row["run"]["code"] == 2:
            row["refusal"] = (folder / "native.log").read_text().splitlines()[0]
        h[folder.name] = row
    save(b / "holdout.json", h)
    original = Raw(src)
    lod = Raw(target)
    sp = world(original)
    tp = world(lod)
    _, suv, _ = effective(original)
    _, tuv, _ = effective(lod)
    table = defaultdict(list)

    def ordered(points):
        return tuple(map(tuple, points))

    for i, p in enumerate(sp):
        for rot in (0, 1, 2):
            table[ordered(np.roll(p, rot, axis=0))].append((i, rot))
    spatial = read(r / "spatial-vetoes.json")
    lineage = []
    for f in sorted({row["target"] for row in spatial}):
        matches = table.get(ordered(tp[f]), [])
        exact = [i for i, k in matches if np.array_equal(np.roll(suv[i], k, axis=0), tuv[f])]
        lineage.append(
            dict(
                target=f,
                identical_oriented_geometry=[i for i, k in matches],
                also_identical_effective_corner_uv=exact,
                count=sum(row["target"] == f for row in spatial),
            )
        )
    save(r / "lineage-audit.json", lineage)
    save(b / "e2e.json", {p.stem: read(p) for p in sorted((work / "e2e").glob("*.json"))})
    shutil.copyfile(work / "downsample/result.json", b / "downsample.json")
    shutil.copyfile(work / "density-controls/checks.json", r / "synthetic.json")
    sources = read(Path("progress/v13/reports/source-identity.json"))
    for row in sources:
        p = TEXTURES / row["path"]
        assert row["before"] == row["after"] == digest(p)
    save(r / "source-identity.json", sources)


if __name__ == "__main__":
    collect(*map(Path, sys.argv[1:]))
