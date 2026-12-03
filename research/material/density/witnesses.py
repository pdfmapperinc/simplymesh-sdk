"""Export small, independently decodable witnesses for the v14 report."""

import shutil
import sys
from pathlib import Path
import numpy as np
from PIL import Image
from analyze import effective
from oracle import Raw, read, save, digest
from check import DT


def landmarks(work, archive, source, lod):
    panels = []
    for name, target in (("original", source), ("LOD0", lod)):
        folder = work / ("repack-" + name) / "cleanup"
        rows = read(folder / "accepted.json")["certificate"]["landmarks"]
        for path, key in ((target, "source"), (folder / "verified.glb", "target")):
            obj = Raw(path)
            img = obj.image(effective(obj)[2])[0]
            coords = np.array([r[key] for r in rows])
            panels.append(img[coords[:, 1], coords[:, 0]])
    Image.fromarray(np.stack(panels)).save(archive / "comparisons/lattice-landmarks.png")
    f = work / "density-controls/scale16/stage"
    grid = np.fromfile(f / "p0.map", DT).reshape(64, 64)
    Image.fromarray(
        np.stack((grid["chart"] + 1, grid["state"], np.zeros((64, 64))), axis=2).astype(np.uint8)
    ).save(archive / "comparisons/synthetic-ownership.png")
    shutil.copyfile(f / "p0.png", archive / "comparisons/synthetic-atlas.png")
    save(
        archive / "reports/synthetic-translations.json",
        read(f / "cast.json")["primitives"][0]["island_shifts"],
    )


def worst_identity(work, archive, source):
    obj = Raw(source)
    rows = {}
    for folder in sorted((work / "rock").glob("C-*")):
        qa = read(folder / "qa.json")
        stage = folder / "stage"
        f = qa["worst_face"]
        w = np.array(qa["worst_bary"])
        n = qa["plan"]["size"]
        candidate = Raw(next(stage.glob("*.glb")))
        source_uv = effective(obj)[1][f]
        target_uv = effective(candidate)[1][f]
        grid = np.memmap(stage / "p0.map", DT, mode="r", shape=(n, n))
        floor_xy = np.floor(w @ target_uv * n - 0.5).astype(int)
        frac = w @ target_uv * n - 0.5 - floor_xy
        image = candidate.image(effective(candidate)[2])[0]
        taps = []
        for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            x, y = floor_xy + [dx, dy]
            g = grid[y, x]
            sf = int(g["source"])
            sb = [1.0 - float(g["sb"]) - float(g["sc"]), float(g["sb"]), float(g["sc"])]
            taps.append(
                dict(
                    x=int(x),
                    y=int(y),
                    weight=float((frac[0] if dx else 1 - frac[0]) * (frac[1] if dy else 1 - frac[1])),
                    state=int(g["state"]),
                    chart=int(g["chart"]),
                    source=sf,
                    rgba8=image[y, x].tolist(),
                    source_uv=(np.array(sb) @ effective(obj)[1][sf]).tolist()
                    if sf >= 0 and g["state"] == 1
                    else None,
                )
            )
        rows[folder.name] = dict(
            face=f,
            weights=w.tolist(),
            reference=obj.color(0, 0, [f], w[None])[0].tolist(),
            observed=candidate.color(0, 0, [f], w[None])[0].tolist(),
            source_uv=(w @ source_uv).tolist(),
            chart=read(stage / "p0.charts.json")[f],
            taps=taps,
        )
    save(archive / "reports/resampling.json", rows)


def regressions(work, archive):
    def val(name):
        return read(work / (name + ".json"))

    reg = {}
    for name in ("independent", "staged", "webp/result"):
        m = val("regress/" + name + "/manifest")
        reg[name] = dict(status=m["status"], lods=[(v["triangles"], v["sha256"]) for v in m["lods"]])
    logs = archive / "logs"
    reg["sdk"] = {p.stem: ("100% tests passed out of 6" in p.read_text()) for p in logs.glob("sdk-*.log")}
    reg["blender"] = {
        p.stem: [x for x in p.read_text().splitlines() if x.startswith("ASSETOPT_BLENDER_")]
        for p in logs.glob("blender-*.log")
    }
    reg["strict"] = {p.parent.name: digest(p) for p in sorted((work / "strict").glob("*/candidate.glb"))}
    reg["analytic"] = val("analytic/results")
    reg["control_count"] = len(val("controls/validation/results"))
    reg["pbr"] = {}
    for split, names in (
        ("pbr-dev", ["constant", "packed", "split", "panel", "mask"]),
        ("pbr-validation", ["packed", "split", "mask"]),
    ):
        rows = val(split + "/summary")
        reg["pbr"][split] = {
            k: {
                field: v
                for field, v in rows[k].items()
                if field in ("linear", "lighting", "published", "sha", "violations")
            }
            for k in names
        }
    for key, name in (
        ("cleanup", "cleanup/result"),
        ("pbr-cleanup", "pbr-cleanup/result"),
        ("sheets", "sheets/results"),
        ("override", "override-veto/result"),
        ("cube", "cube/result"),
    ):
        row = val(name)
        reg[key] = (
            {
                k: v
                for k, v in row.items()
                if k
                in (
                    "cost",
                    "unknown_veto",
                    "swapped",
                    "before",
                    "after",
                    "published",
                    "violations",
                    "verified_sha",
                    "validator",
                    "secondary_binding",
                )
            }
            if key != "sheets"
            else {
                k: {
                    a: b
                    for a, b in v.items()
                    if a in ("status", "reason", "states", "admitted", "published")
                }
                if isinstance(v, dict)
                else v
                for k, v in row.items()
            }
        )
    save(archive / "reports/regressions.json", reg)


if __name__ == "__main__":
    work, archive, source, lod = map(Path, sys.argv[1:])
    landmarks(work, archive, source, lod)
    worst_identity(work, archive, source)
    regressions(work, archive)
