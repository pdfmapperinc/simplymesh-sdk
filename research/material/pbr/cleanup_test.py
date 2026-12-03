"""Verify an ORM repack after index remap and show a decoded channel-swapping counterexample."""

from pathlib import Path
import copy
import json
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reliability"))
from cleanup import compact, validator, cost
from ab import Raw, save, decode_glb, view, png_bytes, write_glb, digest
from study import CLI, BLENDER, cycles, geometry
from check import evaluate as base_qa
from pbr.qa import evaluate as scalar_qa
from pbr.lighting import compare


def run(work):
    if not __debug__:
        raise RuntimeError("Independent QA requires assertions enabled")
    source = work / "pbr-validation/packed.glb"
    job = work / "pbr-validation/packed"
    parent = job / "verified.glb"
    assert digest(parent) == json.loads((job / "result.json").read_text())["verified_sha"]
    folder = work / "pbr-cleanup"
    folder.mkdir()
    stage = folder / "stage"
    stage.mkdir()
    cleaned = stage / "candidate.glb"
    graph = compact(parent, cleaned)
    for f in (job / "stage").iterdir():
        if f.name in ("p0.png", "p0.map", "keys.json"):
            shutil.copyfile(f, stage / f.name)
    native = json.loads((job / "stage/cast.json").read_text())
    native["candidate_sha"] = digest(cleaned)
    save(stage / "cast.json", native)
    color = base_qa(source, source, stage, linear_pbr=True)
    linear = scalar_qa(source, source, stage)
    quality = geometry([CLI, "quality", parent, cleaned])
    scan = geometry([CLI, "intersections", parent, cleaned])
    assert quality["same_pivots"] and quality["world_bounds_delta_over_diagonal"] == 0
    assert (
        all(not p["quality"]["violations"] for p in quality["primitives"])
        and scan["candidate"]["status"] == "passed"
    )
    v = validator(cleaned)
    assert color["passed"] and linear["passed"]
    visual, ms = cycles(source, source, cleaned, folder)
    alt = compare(BLENDER, source, cleaned, folder / "rotated")
    assert alt["passed"] and all(v["passed"] for suite in visual.values() for v in suite.values())
    from study import publish

    publish(
        source,
        source,
        cleaned,
        dict(passed=True, hashes=[native["source_sha"], native["target_sha"], linear["candidate_sha"]]),
        folder / "verified.glb",
        folder / "cancel",
    )
    # Secondary material still uses the old scalar image, through two slots and distinct transforms.
    d, b = decode_glb(parent)
    extra = copy.deepcopy(d)
    settings = Raw(source).d["materials"][0]
    extra["materials"].append(
        {
            "normalTexture": dict(
                index=settings["pbrMetallicRoughness"]["metallicRoughnessTexture"]["index"]
            ),
            "emissiveTexture": dict(
                index=settings["occlusionTexture"]["index"],
                extensions={"KHR_texture_transform": {"offset": [0.25, -0.125]}},
            ),
        }
    )
    extra["extensionsUsed"] = list(dict.fromkeys(extra.get("extensionsUsed", []) + ["KHR_texture_transform"]))
    shared = folder / "shared.glb"
    write_glb(shared, extra, bytearray(b))
    proof = compact(shared, folder / "shared-clean.glb")
    active_prior = extra["textures"][extra["materials"][-1]["normalTexture"]["index"]]["source"]
    assert active_prior in proof["images"]
    new = Raw(folder / "shared-clean.glb")
    assert (
        new.d["materials"][-1]["emissiveTexture"]["extensions"]
        == extra["materials"][-1]["emissiveTexture"]["extensions"]
    )
    # Preserve all bindings, but secretly exchange G and B in the actual retained image.
    raw = Raw(cleaned)
    mat = raw.d["materials"][0]
    image = raw.d["textures"][mat["pbrMetallicRoughness"]["metallicRoughnessTexture"]["index"]]["source"]
    rgb = raw.image(image)[0].copy()
    rgb[:, :, [1, 2]] = rgb[:, :, [2, 1]]
    doc, buf = decode_glb(cleaned)
    buf = bytearray(buf)
    doc["images"][image]["bufferView"] = view(doc, buf, png_bytes(rgb))
    wrong = folder / "swapped.glb"
    write_glb(wrong, doc, buf)
    negative = scalar_qa(source, source, stage, wrong)
    assert set(negative["violations"]) == {"linear_roughness", "linear_metallic"}
    save(
        folder / "result.json",
        dict(
            parent_sha=digest(parent),
            clean_sha=digest(cleaned),
            graph=graph,
            secondary=proof,
            validator=v,
            before=cost(parent),
            after=cost(cleaned),
            base=color,
            linear=linear,
            standard=visual,
            second=alt,
            geometry=quality,
            intersection=scan["candidate"]["status"],
            swapped=negative["violations"],
            source_sha=digest(source),
        ),
    )
    print(
        "Khronos, exact bindings, geometry/intersection, independent RGB/ORM and two lighting rigs passed; swapped G/B vetoed"
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
