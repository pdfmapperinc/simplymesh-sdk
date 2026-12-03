"""Review plates made from decoded geometry and stored Cycles renders."""

from pathlib import Path
import shutil, sys, subprocess, json
import numpy as np
from PIL import Image, ImageDraw
import trimesh
from corners import faces, Raw
from run import ROOT, save
from collect import read

sys.path.insert(0, str(ROOT / "tools"))
from asset_corpus import MODELS
from reliability.evidence import plate


def draw_mesh(xyz, colors, axes, frame):
    v = xyz @ axes
    x, y, scale = frame
    pts = (v[:, :, :2] - [x, y]) * scale + 128
    pts[:, :, 1] = 256 - pts[:, :, 1]
    image = Image.new("RGB", (256, 256), (246, 245, 240))
    pen = ImageDraw.Draw(image)
    for i in np.argsort(v[:, :, 2].mean(axis=1)):
        pen.polygon([tuple(p) for p in pts[i]], fill=colors[i], outline=(74, 78, 85))
    return image


def wire_pair(src, path, native):
    raw = Raw(src)
    after = Raw(path)
    pall = []
    qall = []
    colors = []
    qcolors = []
    for pi in range(len(raw.d["meshes"][0]["primitives"])):
        _, _, p = faces(raw, pi)
        _, _, q = faces(after, pi)
        parts = [r for r in native["parts"] if r["primitive"] == pi]
        owner = np.full(len(p), -1)
        for i, r in enumerate(parts):
            for start, count in r["source_face_runs"]:
                owner[start : start + count] = i
        for i, o in enumerate(owner):
            part = parts[o]
            changed = part["action"] != "preserve"
            color = (233, 156, 61) if changed else (167, 185, 195)
            colors.append(color)
            if changed and i == part["first_face"]:
                qcolors.extend([color] * part["after_triangles"])
            if not changed:
                qcolors.append(color)
        pall.extend(p)
        qall.extend(q)
    p = np.asarray(pall)
    q = np.asarray(qall)
    points = p.reshape(-1, 3)
    _, _, vt = np.linalg.svd(points - points.mean(0), full_matrices=False)
    v = points @ vt.T
    frame = (*((v.min(0) + v.max(0)) / 2)[:2], 242 / max(np.ptp(v, axis=0)[:2]))
    return draw_mesh(p, colors, vt.T, frame), draw_mesh(q, qcolors, vt.T, frame)


def generate(work, archive, binary):
    full = work / "full"
    destination = archive / "comparisons"
    panels = []
    wires = []
    for name in ("buterfly", "closed", "materials", "wall", "open"):
        mode = read(full / name / "decision.json")["selected"]
        case = full / name / mode
        vis = full / name / ("review-" + mode)
        src = (
            MODELS / "buterfly.glb"
            if name == "buterfly"
            else full / "fixtures" / (name + ".glb")
        )
        r = read(case / "result.json")
        for label, frame in (
            ("Original", vis / "before/diagonal.png"),
            (
                str(r["triangles"]) + " triangles",
                next(vis.glob("candidate-*/diagonal.png")),
            ),
        ):
            panels.append((f"{name} | {label}", Image.open(frame)))
            if name == "buterfly":
                shutil.copyfile(
                    frame,
                    destination
                    / (
                        "buterfly-"
                        + ("original" if label == "Original" else "candidate")
                        + ".png"
                    ),
                )
        a, b = wire_pair(src, case / "candidate.glb", read(case / "native.json"))
        wires.extend([(name + " | source", a), (name + " | " + mode, b)])
    plate(destination / "original-selective.png", panels, 2)
    plate(destination / "component-wireframes.png", wires, 2)
    unsafe = full / "fixtures/unsafe-probe.glb"
    r = json.loads(subprocess.check_output([binary, "inspect", unsafe]))
    (edge,) = [
        e for e in r["graph"]["edges"] if e.get("witness_faces") and e["a"] != e["b"]
    ]
    pair = edge["witness_faces"]
    a, b = Raw(full / "fixtures/probe.glb"), Raw(unsafe)
    _, _, src = faces(a, 0)
    _, _, moved = faces(b, pair[0][2])
    _, _, probe = faces(b, pair[1][2])
    f = moved[pair[0][3]].astype(float)
    t = probe[pair[1][3]].astype(float)
    center = t.mean(0)
    allclose = trimesh.triangles.closest_point(
        src.astype(float), np.broadcast_to(center, (len(src), 3))
    )
    distances = np.linalg.norm(allclose - center, axis=1)
    i = int(distances.argmin())
    radius = float(np.linalg.norm(t - center, axis=1).max())
    assert distances[i] > radius
    save(
        archive / "reports/probe-witness.json",
        dict(
            candidate_face=f.tolist(),
            probe=t.tolist(),
            source_face=src[i].tolist(),
            closest=allclose[i].tolist(),
            source_faces_tested=len(src),
            center_distance=float(distances[i]),
            probe_radius=radius,
        ),
    )
    panels = []
    for name in ("buterfly", "mauser"):
        d = work / (name + "-external") / "visual"
        for title, image in (
            ("original", d / "before/diagonal.png"),
            ("Decimate 50% | veto", next(d.glob("candidate-*/diagonal.png"))),
        ):
            panels.append((name + " | " + title, Image.open(image)))
    plate(destination / "external-decimate.png", panels, 2)


if __name__ == "__main__":
    generate(*(Path(arg) for arg in sys.argv[1:]))
