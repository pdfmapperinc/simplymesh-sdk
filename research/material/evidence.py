"""Export small review artifacts only. Source GLBs and binaries stay in the work directory."""

import argparse
from pathlib import Path
import shutil
import numpy as np
from PIL import Image, ImageDraw
from check import DT, MASK
from oracle import Raw, read, save, cross, encode, digest


def labeled(im, label):
    im = im.convert("RGB")
    out = Image.new("RGB", (im.width, im.height + 24), "white")
    out.paste(im, (0, 24))
    ImageDraw.Draw(out).text((5, 4), label, fill="black")
    return out


def strip(ims):
    out = Image.new("RGB", (sum(i.width for i in ims), max(i.height for i in ims)), "white")
    x = 0
    for i in ims:
        out.paste(i, (x, 0))
        x += i.width
    return out


def layout(raw, m, p, img, chart=None):
    _, attrs, _ = raw.primitive(m, p)
    uv = attrs["TEXCOORD_0"]
    dst = img.convert("RGB").resize((200, 200), Image.Resampling.NEAREST)
    draw = ImageDraw.Draw(dst)
    for i, tri in enumerate(uv):
        points = [(float(a * 199), float(b * 199)) for a, b in tri]
        draw.line([*points, points[0]], fill="white", width=1)
    return dst


def unlit(raw, span):
    # Front-on orthographic close-up in panel local coordinates, linear shader sans lights.
    x0, x1, y0, y1 = span
    nx, ny = 192, 144
    x, y = np.meshgrid(
        x0 + (np.arange(nx) + 0.5) * (x1 - x0) / nx, y1 - (np.arange(ny) + 0.5) * (y1 - y0) / ny
    )
    xy = np.stack((x, y), axis=-1)
    out = np.full((ny, nx, 3), 0.015)
    for p, pr in enumerate(raw.d["meshes"][0]["primitives"]):
        _, attrs, _ = raw.primitive(0, p)
        for i, tri in enumerate(attrs["POSITION"][:, :, :2]):
            a, b, c = tri
            den = cross(b - a, c - a)
            v = cross(xy - a, c - a) / den
            w = cross(b - a, xy - a) / den
            inside = (v >= 0) & (w >= 0) & (v + w <= 1)
            if np.any(inside):
                weights = np.column_stack(((1 - v - w)[inside], v[inside], w[inside]))
                out[inside] = raw.color(0, p, np.full(len(weights), i), weights)[:, :3]
    return out


def collect(work, ev):
    imgs = ev / "comparisons"
    bench = ev / "benchmarks"
    reports = ev / "reports"
    for path in (imgs, bench, reports):
        path.mkdir(parents=True, exist_ok=True)
    for split in ("development", "validation"):
        d = work / "corpus" / split
        c = work / "controls" / split
        rows = {p.name: read(p / "result.json") for p in sorted((work / "runs" / split).iterdir())}
        save(bench / (split + ".json"), rows)
        shutil.copyfile(c / "results.json", reports / (split + "-controls.json"))
        (imgs / (split + "-triangle-source.png")).write_bytes(Raw(d / "triangle.glb").image(0)[1])
        if split != "validation":
            continue
        samples = {}
        for name, r in rows.items():
            run = work / "runs" / split / name
            stage = run / "stage"
            keys = read(stage / "keys.json")
            n = r["plan"]["size"]
            for pr in r["cast"]["primitives"]:
                stem = pr["stem"]
                prefix = name + "-" + stem
                g = np.fromfile(stage / (stem + ".map"), DT).reshape(n, n)
                for phase in ["before", "after"]:
                    state = g["state"].copy()
                    if phase == "before":
                        state[state == 5] = 0
                    Image.fromarray(state.astype("uint8")).save(imgs / (prefix + "-" + phase + ".png"))
                atlas = Image.open(stage / (stem + ".png")).convert("RGBA")
                atlas.save(imgs / (prefix + "-atlas.png"))
                front = (g["state"] == 1) | (g["state"] == 2)
                select = np.argwhere(front)
                rr = []
                for y, x in select[:: max(1, len(select) // 6)][:6]:
                    pixel = g[y, x]
                    tid = int(pixel["target"])
                    sid = int(pixel["source"])
                    rr.append(
                        dict(
                            x=int(x),
                            y=int(y),
                            pixel={k: pixel[k].item() for k in DT.names},
                            source_key=keys["source"][sid],
                            target_key=keys["target"][tid],
                            rgba=list(atlas.getpixel((int(x), int(y)))),
                        )
                    )
                samples[prefix] = rr
            comparison = run / "cycles/comparison-candidate-0-candidate.png"
            if name in ("A", "B", "C", "webp", "mask"):
                pic = Image.open(comparison)
                pic.thumbnail((576, 1536))
                pic.save(imgs / (name + "-cycles.png"))
        save(reports / "map-samples.json", samples)
        raw = Raw(d / "panel.glb")
        cand = Raw(work / "runs" / split / "B/stage/candidate.glb")
        for p in (0, 1):
            stem = "p" + str(p)
            orig = Image.fromarray(raw.image(p)[0])
            orig.save(imgs / ("source-" + stem + ".png"))
            atlas = Image.open(imgs / ("B-" + stem + "-atlas.png"))
            stage = work / "runs" / split / "B/stage"
            g = np.fromfile(stage / (stem + ".map"), DT).reshape(64, 64)
            colors = np.array([[48, 126, 204], [232, 146, 52], [118, 190, 112]], dtype=np.uint8)
            chart = np.where((g["chart"] >= 0)[:, :, None], colors[g["chart"] % len(colors)], 16).astype(
                "uint8"
            )
            strip(
                [
                    labeled(layout(raw, 0, p, orig), "Original UV0 + source grid"),
                    labeled(layout(cand, 0, p, Image.fromarray(chart)), "Atlas chart + face edges"),
                    labeled(atlas.resize((200, 200), Image.Resampling.NEAREST), "Decoded Base Color"),
                ]
            ).save(imgs / (stem + "-uv.png"))
        closeups = {}
        for name, span in [("seam", [-0.51, -0.29, -0.12, 0.12]), ("material", [0.09, 0.31, -0.12, 0.12])]:
            a, b = unlit(raw, span), unlit(cand, span)
            closeups[name] = dict(
                samples=a.shape[0] * a.shape[1],
                max_linear=float(np.max(abs(a - b))),
                p95_linear=float(np.quantile(abs(a - b), 0.95)),
            )
            strip(
                [
                    labeled(Image.fromarray(encode(a)), "Original unlit"),
                    labeled(Image.fromarray(encode(b)), "New UV unlit"),
                    labeled(
                        Image.fromarray(np.uint8(np.clip(255 * 16 * abs(a - b), 0, 255))),
                        "Linear difference x16",
                    ),
                ]
            ).save(imgs / (name + "-closeup.png"))
        save(reports / "unlit-closeups.json", closeups)
        walls = []
        for name in ("near", "between", "far"):
            g = np.fromfile(c / name / "p0.map", DT).reshape(64, 64)
            state = g["state"]
            Image.fromarray(state.astype("uint8")).save(imgs / (name + "-states.png"))
            im = Image.open(c / name / "p0.png").convert("RGBA")
            im.save(imgs / (name + "-rgba.png"))
            walls.append(
                labeled(
                    Image.fromarray(MASK[state]).resize((144, 144), Image.Resampling.NEAREST),
                    name + " / status",
                )
            )
        strip(walls).save(imgs / "thin-wall.png")
        # Section through the two parallel sheets. Heights are decoded from the validation mesh.
        _, attrs, _ = Raw(d / "wall.glb").primitive(0, 0)
        zs = attrs["POSITION"][:, :, 2].ravel()
        top = float(zs.max())
        section = Image.new("RGB", (480, 172), "white")
        draw = ImageDraw.Draw(section)
        for z, label, col in [(top, "red source", (230, 48, 52)), (0, "blue source", (25, 90, 235))]:
            y = 145 - int(104 * z / top)
            draw.line((28, y, 460, y), fill=col, width=4)
            draw.text((30, y - 17), label, fill=col)
        for x, name in [(200, "near"), (362, "between")]:
            z = float(Raw(d / (name + ".glb")).primitive(0, 0)[1]["POSITION"][0, 0, 2])
            y = 145 - int(104 * z / top)
            draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill="black")
            draw.text((x - 35, y - 16), name, fill="black")
            y2 = 145 if z < top / 2 else 41
            draw.line((x + 9, y, x + 9, y2), fill="gray", width=2)
        section.save(imgs / "wall-section.png")
    files = {
        str(f.relative_to(ev)): digest(f)
        for sub in (imgs, bench, reports)
        for f in sorted(sub.iterdir())
        if f.is_file() and f.name != "digests.json"
    }
    save(reports / "digests.json", files)
    print("review images, benchmark rows and compact correspondence samples written")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("work", type=Path)
    p.add_argument("archive", type=Path)
    args = p.parse_args()
    collect(args.work, args.archive)
