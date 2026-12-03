"""Probe bounded casting admission; the archived inputs remain read-only."""

from pathlib import Path
import sys, subprocess
from ab import save, digest, decode_glb, write_glb, accessor
from fixtures import fixture
from study import NATIVE


def run(root):
    root.mkdir()
    rows = {}
    for case in (
        "absent",
        "explicit",
        "wrap_only",
        "no_min",
        "no_mag",
        "single_nearest",
        "mixed",
        "mips",
        "webp_unknown",
        "unknown_bind",
        "shared",
        "normal",
        "blend",
        "mirror",
        "tangent",
        "tangent_reuse",
    ):
        p = root / (case + ".glb")
        if case == "webp_unknown":
            p.write_bytes((root.parent / "regress/webp/result/LOD0.glb").read_bytes())
        else:
            fixture(p, "instances" if case == "mirror" else "triangle", False)
        d, data = decode_glb(p)
        b = bytearray(data)
        s = d["samplers"][0]
        m = d["materials"][0]
        if case == "absent":
            d["textures"][0].pop("sampler")
            d.pop("samplers")
        if case in ("explicit", "no_min", "no_mag", "wrap_only"):
            s.update(minFilter=9729, magFilter=9729)
        if case in ("no_min", "wrap_only"):
            s.pop("minFilter")
        if case in ("no_mag", "wrap_only", "single_nearest"):
            s.pop("magFilter")
        if case == "mixed":
            s.update(minFilter=9729, magFilter=9728)
        if case == "mips":
            s.update(minFilter=9987)
        if case == "webp_unknown":
            d["textures"][0]["extensions"]["VENDOR_unknown"] = {"source": 0}
            d["extensionsUsed"].append("VENDOR_unknown")
        if case == "unknown_bind":
            m["pbrMetallicRoughness"]["baseColorTexture"]["extensions"] = {"EXT_extra": {}}
        if case == "shared":
            d["meshes"][0]["primitives"] *= 2
        if case == "normal":
            m["normalTexture"] = {"index": 0}
        if case == "blend":
            m["alphaMode"] = "BLEND"
        if case.startswith("tangent"):
            d["meshes"][0]["primitives"][0]["attributes"]["TANGENT"] = accessor(
                d, b, [[1.0, 0.0, 0.0, 1.0]] * 3
            )
        write_glb(p, d, b)
        h = digest(p)
        q = root / (case + ".json")
        dest = root / case
        save(
            q,
            dict(
                source_sha=h, target_sha=h, size=32, strategy="reuse" if case == "tangent_reuse" else "new"
            ),
        )
        proc = subprocess.run([NATIVE, "cast", p, p, q, dest], capture_output=True, text=True)
        expected = case in (
            "absent",
            "explicit",
            "wrap_only",
            "no_min",
            "no_mag",
            "mirror",
            "tangent_reuse",
        )
        assert expected == (proc.returncode == 0) == (dest / "candidate.glb").exists(), (
            case,
            proc.stderr,
            proc.returncode,
        )
        rows[case] = dict(accepted=expected, reason=proc.stderr.strip(), source_sha=h)
    save(root / "results.json", rows)
    print(len(rows), "admission controls passed")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
