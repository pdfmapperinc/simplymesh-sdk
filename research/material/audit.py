"""Observe attributes at each real production boundary on a generated textured mesh."""

import argparse
from pathlib import Path
import subprocess
import numpy as np
from fixtures import accessor, save as glb, decode_glb
from oracle import Raw, save, read, digest
from study import CLI, BLENDER


def audit(work):
    dest = work / "audit"
    dest.mkdir(exist_ok=False)
    doc, blob = decode_glb(work / "corpus/validation/optimized-source.glb")
    b = bytearray(blob)
    p = doc["meshes"][0]["primitives"][0]
    attrs = p["attributes"]
    n = doc["accessors"][attrs["POSITION"]]["count"]
    attrs["TANGENT"] = accessor(doc, b, [[1.0, 0.0, 0.0, 1.0]] * n)
    attrs["COLOR_0"] = accessor(doc, b, [[0.8, 1.0, 0.9, 1.0]] * n)
    attrs["TEXCOORD_1"] = attrs["TEXCOORD_0"]
    binding = doc["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]
    binding["extensions"] = {
        "KHR_texture_transform": dict(texCoord=1, offset=[0.02, 0.07], scale=[0.9, 0.85], rotation=0.05)
    }
    doc["extensionsUsed"] = ["KHR_texture_transform"]
    source = dest / "audit.glb"
    glb(source, doc, b)
    original_hash = digest(source)
    job = dest / "job"
    with (dest / "worker.log").open("w") as log:
        exitcode = subprocess.run(
            [
                "python3",
                "tools/run_visual_job.py",
                "--blender",
                BLENDER,
                "--worker",
                CLI.with_name("assetopt_worker"),
                source,
                "--out",
                job,
                "--levels",
                "1",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        ).returncode
    assert exitcode in (0, 2)
    before = Raw(source)
    out = {}

    def wedge_rows(obj):
        ix, a, _ = obj.primitive(0, 0)
        values = np.concatenate([a[k] for k in sorted(a)], axis=2).reshape(3 * len(ix), -1)
        return set(map(tuple, values))

    original_wedges = wedge_rows(before)
    for step, path in [
        ("decoded_original", job / "source_original.glb"),
        ("repaired", job / "source_repaired.glb"),
        ("simplified_decoded", job / "LOD0.glb"),
    ]:
        asset = Raw(path)
        ix, a, mat = asset.primitive(0, 0)
        equal = all(asset.d[k] == before.d[k] for k in ("nodes", "materials", "textures", "samplers"))
        assert equal and asset.image(0)[1] == before.image(0)[1]
        assert sorted(a) == sorted(attrs) and wedge_rows(asset) <= original_wedges
        out[step] = dict(
            triangles=len(ix),
            sha=asset.sha,
            streams=sorted(a),
            unchanged_surviving_wedge_rows=True,
            metadata_and_image_identical=equal,
            material_id=mat,
            nodes_with_mesh=list(i for i in asset.world if "mesh" in asset.d["nodes"][i]),
        )
    report = read(job / "report.json")
    assert (
        not report["accepted_lods"][0]["fallback"]
        and out["simplified_decoded"]["triangles"] < out["repaired"]["triangles"]
    )
    out["worker"] = report["accepted_lods"][0]
    out["original_unchanged"] = original_hash == digest(source)
    save(dest / "audit.json", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    audit(parser.parse_args().work)
