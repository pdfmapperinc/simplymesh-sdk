import hashlib
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from fixture import add_webp_transform, decode_glb, encode_glb, grid

CLI, WORKER = map(Path, sys.argv[1:])


def run(*args, codes=(0,), exe=CLI):
    process = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", timeout=90)
    assert process.returncode in codes, (process.returncode, process.stdout, process.stderr, args)
    return [json.loads(line) for line in process.stdout.splitlines()]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(directory):
    source = directory / "текстурированная сетка.glb"
    grid(source, curvature=0.025)
    original = digest(source)
    capabilities, = run("capabilities", "--json")
    assert capabilities["backend"] == "cpu/meshoptimizer"
    version, = run("version", "--json")
    assert version["dependencies"]["meshoptimizer"] == "1.3"

    inspected, = run("inspect", source)
    assert inspected["metrics"]["triangles"] == 8192
    assert inspected["metrics"]["materials"] == 1 and inspected["metrics"]["textures"] == 1
    assert inspected["pivots"][0]["world_pivot_m"] == [2.25, -2.5, 4.875]

    seam_fixture = directory / "seams.glb"
    grid(seam_fixture, size=28, seam=True, node_scale=(-1.25, 0.75, 1.5))
    seam_doc, seam_bin = decode_glb(seam_fixture)
    rt = directory / "roundtrip.glb"
    run("roundtrip", seam_fixture, "--out", rt)
    check, = run("validate", rt)
    assert check["metrics"]["render_vertices"] > check["metrics"]["topology_vertices"]
    assert check["metrics"]["boundary_edges"] == 112
    assert check["pivots"][0]["world_pivot_m"] == [2.25, -2.5, 4.875]
    assert check["pivots"][0]["local_matrix_column_major"][0] == -1.25
    rt_doc, rt_bin = decode_glb(rt)
    for key in ("nodes", "materials", "textures", "samplers", "scenes"):
        assert rt_doc[key] == seam_doc[key], key

    def image(doc, data):
        view = doc["bufferViews"][doc["images"][0]["bufferView"]]
        offset = view.get("byteOffset", 0)
        return data[offset:offset + view["byteLength"]]

    assert image(seam_doc, seam_bin) == image(rt_doc, rt_bin)
    run("roundtrip", source, "--out", source, codes=(3,))
    run("inspect", source, "--report", source, codes=(3,))

    one = directory / "один вариант"
    events = run("optimize", source, "--out", one, "--levels", "1", codes=(0, 2), exe=WORKER)
    assert events[0]["event"] == "started" and events[-1]["event"] == "finished"
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert [event["job_fraction"] for event in events if "job_fraction" in event] == sorted(
        event["job_fraction"] for event in events if "job_fraction" in event
    )
    report = json.loads((one / "report.json").read_text(encoding="utf-8"))
    assert len(report["accepted_lods"]) == 1, report["lod_candidates"]
    assert report["accepted_lods"][0]["triangles"] < 8192

    output = directory / "all levels"
    run("optimize", source, "--out", output, codes=(0, 2))
    validated, = run("validate", output / "manifest.json")
    assert validated["lod_count"] == 4, (output / "report.json").read_text(encoding="utf-8")
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    counts = [lod["triangles"] for lod in manifest["lods"]]
    assert len(set(counts)) == 4 and counts == sorted(counts, reverse=True), counts
    for lod in manifest["lods"]:
        comparison, = run("quality", source, output / lod["file"])
        assert comparison["same_pivots"] and comparison["same_payload"]
        assert comparison["world_bounds_delta_over_diagonal"] == 0

    material_source = directory / "materials.glb"
    grid(material_source, size=48, curvature=0.025, two_materials=True)
    material_output = directory / "materials result"
    run("optimize", material_source, "--out", material_output, "--levels", "1", codes=(0, 2))
    material_comparison, = run("quality", material_source, material_output / "LOD0.glb")
    assert material_comparison["same_payload"] and material_comparison["output"]["materials"] == 2

    quantized = directory / "quantized.glb"
    dequantized = directory / "dequantized.glb"
    grid(quantized, size=40, curvature=0.025, quantized=True)
    run("roundtrip", quantized, "--out", dequantized)
    float_doc, _ = decode_glb(dequantized)
    assert "extensionsRequired" not in float_doc and "extensionsUsed" not in float_doc
    comparison, = run("quality", quantized, dequantized)
    assert comparison["same_pivots"] and comparison["same_payload"]
    assert comparison["world_bounds_delta_over_diagonal"] == 0.0
    assert comparison["primitives"][0]["quality"]["surface_p95_over_diagonal"] < 1e-10

    defective = directory / "defective.glb"
    frozen_output = directory / "frozen result"
    grid(defective, curvature=0.025, defective=True)
    run("optimize", defective, "--out", frozen_output, "--levels", "1", codes=(2,))
    dirty_report = json.loads((frozen_output / "report.json").read_text())
    assert len(dirty_report["accepted_lods"]) == 1 and not dirty_report["accepted_lods"][0]["fallback"]
    assert dirty_report["input"]["metrics"]["degenerate_triangles"] == 1
    assert dirty_report["repair"]["metrics"]["degenerate_triangles"] == 0
    mapping = json.loads((frozen_output / "mapping.json").read_text())["primitives"][0]
    assert mapping["repaired_face_to_source_face"] == list(range(8192))
    assert mapping["repaired_corner_to_source_corner"] == list(range(8192 * 3))
    mask = json.loads((frozen_output / "repair_mask.json").read_text())["primitives"][0]
    assert mask["changed_faces"][0]["affected_source_faces"] == [8192]
    assert digest(defective) == digest(frozen_output / "source_original.glb")

    wound = directory / "flipped.glb"
    wound_package = directory / "flipped output"
    grid(wound, size=24, curvature=0.025, flipped=True)
    run("optimize", wound, "--out", wound_package, "--levels", "1", codes=(0, 2))
    wound_report = json.loads((wound_package / "report.json").read_text())
    assert wound_report["analysis"]["original"][0]["winding_conflicts"] > 0
    assert wound_report["analysis"]["repaired"][0]["winding_conflicts"] == 0

    door = directory / "intentional opening.glb"
    door_package = directory / "protected opening"
    grid(door, size=24, curvature=0.025, hole=True)
    run("optimize", door, "--out", door_package, "--levels", "1", codes=(0, 2))
    door_report = json.loads((door_package / "report.json").read_text())
    for state in ("original", "repaired"):
        assert door_report["analysis"][state][0]["boundary_loops"] == 2
    assert door_report["repair"]["metrics"]["triangles"] == 1151

    tiny = directory / "tiny.glb"
    grid(tiny, size=1)
    fallback = directory / "fallback"
    run("optimize", tiny, "--out", fallback, "--levels", "1", codes=(2,))
    fallback_report = json.loads((fallback / "manifest.json").read_text())
    assert len(fallback_report["lods"]) == 1 and fallback_report["lods"][0]["fallback"]
    assert fallback_report["lods"][0]["triangles"] == 2

    invalid = directory / "flat zero area.glb"
    invalid_doc, invalid_bin = decode_glb(tiny)
    invalid_bin = bytearray(invalid_bin)
    positions = invalid_doc["accessors"][invalid_doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    positions["min"][1] = positions["max"][1] = 0.0
    view = invalid_doc["bufferViews"][positions["bufferView"]]
    for i in range(positions["count"]):
        struct.pack_into("<f", invalid_bin, view["byteOffset"] + i * 12 + 4, 0.0)
    invalid.write_bytes(encode_glb(invalid_doc, invalid_bin))
    unsuccessful = directory / "no valid LOD"
    events = run("optimize", invalid, "--out", unsuccessful, "--levels", "1", exe=WORKER, codes=(4,))
    assert events[-1]["status"] == "failed" and events[-1]["code"] == "NO_VALID_LOD0"
    failed_manifest = json.loads((unsuccessful / "manifest.json").read_text())
    assert not failed_manifest["lods"]
    assert not (unsuccessful / "LOD0.glb").exists()
    diagnosed, = run("validate", unsuccessful / "manifest.json", codes=(4,))
    assert diagnosed["status"] == "diagnostic_valid" and diagnosed["package_status"] == "failed"

    webp = directory / "texture extensions.glb"
    webp_roundtrip = directory / "texture roundtrip.glb"
    add_webp_transform(source, webp)
    run("roundtrip", webp, "--out", webp_roundtrip)
    webp_doc, webp_bin = decode_glb(webp)
    copied_doc, copied_bin = decode_glb(webp_roundtrip)
    for key in ("extensionsRequired", "extensionsUsed", "materials", "textures"):
        assert webp_doc[key] == copied_doc[key]
    assert image(webp_doc, webp_bin) == image(copied_doc, copied_bin)
    webp_result = directory / "texture optimization"
    run("optimize", webp, "--out", webp_result, "--levels", "1", codes=(0, 2))
    assert (webp_result / "LOD0.glb").is_file()

    cancellation = directory / "cancel"
    cancellation.touch()
    absent = directory / "cancelled"
    events = run("optimize", source, "--out", absent, "--cancel-file", cancellation, codes=(130,), exe=WORKER)
    assert events[-1]["status"] == "cancelled" and not absent.exists()
    cancellation.unlink()

    document, binary = decode_glb(source)
    bad_data = bytearray(binary)
    indices = document["accessors"][document["meshes"][0]["primitives"][0]["indices"]]
    index_offset = document["bufferViews"][indices["bufferView"]]["byteOffset"]
    struct.pack_into("<I", bad_data, index_offset, 0xFFFFFFFF)
    malformed = directory / "bad.glb"
    malformed.write_bytes(encode_glb(document, bad_data))
    assert not run("validate", malformed, codes=(3,))
    events = run("optimize", malformed, "--out", absent, codes=(3,), exe=WORKER)
    assert events[-1]["status"] == "failed" and not absent.exists()
    assert not Path(str(absent) + ".assetopt-staging").exists()

    unsafe_doc, unsafe_bin = decode_glb(source)
    unsafe_doc["accessors"][0]["byteOffset"] = 2**64 - 4
    malformed.write_bytes(encode_glb(unsafe_doc, unsafe_bin))
    assert not run("validate", malformed, codes=(3,))
    unsafe_doc, unsafe_bin = decode_glb(source)
    unsafe_doc["bufferViews"][0]["byteStride"] = 2**64 - 4
    malformed.write_bytes(encode_glb(unsafe_doc, unsafe_bin))
    assert not run("validate", malformed, codes=(3,))

    planar = directory / "planar.glb"
    grid(planar)
    planar_package = directory / "planar result"
    run("optimize", planar, "--out", planar_package, codes=(0, 2))
    planar_report = json.loads((planar_package / "report.json").read_text())
    for lod in planar_report["accepted_lods"]:
        result, = run("validate", planar_package / lod["file"])
        assert result["metrics"]["degenerate_triangles"] == 0
        assert result["metrics"]["degenerate_uv_triangles"] == 0
    for candidate in planar_report["lod_candidates"]:
        for primitive in candidate["primitives"]:
            for attempt in primitive["attempts"]:
                if attempt["status"] == "accepted":
                    assert not attempt["quality"]["violations"]

    document["extensionsRequired"] = ["KHR_draco_mesh_compression"]
    malformed.write_bytes(encode_glb(document, binary))
    assert not run("validate", malformed, codes=(3,))
    assert digest(source) == original
    print("roundtrip, four independent LODs, materials, Unicode paths, cancellation, malformed GLB passed")


with tempfile.TemporaryDirectory(prefix="assetopt-cli-") as temporary:
    main(Path(temporary))
