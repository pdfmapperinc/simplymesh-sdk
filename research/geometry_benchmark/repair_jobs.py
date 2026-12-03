"""Generate two counterexamples, then run the actual Blender operations without touching inputs."""

import sys
from common import BASE, LAB, ROOT, BLENDER, ai_sources, save, digest, run

sys.path.insert(0, str(ROOT / "research/material"))
from fixtures import fixture, decode_glb, accessor, quad, UV, save as write


def negative(path, kind):
    fixture(path, "panel", False)
    d, b = decode_glb(path)
    b = bytearray(b)
    for material in d["materials"]:
        material["pbrMetallicRoughness"]["baseColorTexture"].pop("extensions", None)
    d.pop("extensionsUsed", None)
    p = d["meshes"][0]["primitives"]
    p = p[:2]
    d["meshes"][0]["primitives"] = p
    assert len(p) == 2 and p[0]["material"] != p[1]["material"]
    for i, m in enumerate(p):
        points = (
            quad(-0.5, 0.5, i * 0.00005)
            if kind == "layers"
            else quad(-0.5, -0.000025)
            if i == 0
            else quad(0.000025, 0.5)
        )
        idx = [0, 1, 2, 0, 2, 3]
        if i and kind == "layers":
            idx = [0, 2, 1, 0, 3, 2]
        m["attributes"] = {
            "POSITION": accessor(d, b, points, position=True),
            "TEXCOORD_0": accessor(d, b, UV),
            "NORMAL": accessor(d, b, [[0, 0, -1 if i and kind == "layers" else 1]] * 4),
        }
        m["indices"] = accessor(d, b, idx, indices=True)
    write(path, d, b)


if __name__ == "__main__":
    sources = ai_sources()
    inputs = BASE / "negative"
    inputs.mkdir(exist_ok=True)
    for name in ("gap", "layers"):
        path = inputs / (name + ".glb")
        negative(path, name)
        sources[name] = path
    for name, src in sources.items():
        d = BASE / "repair" / name
        d.mkdir(parents=True, exist_ok=True)
        before = digest(src)
        t = run(
            [
                BLENDER,
                "-b",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                LAB / "blender_repair.py",
                "--",
                src.resolve(),
                d,
            ],
            d / "blender.log",
        )
        assert before == digest(src)
        save(d / "timing.json", dict(blender=t, source=before))
        print(name, flush=True)
