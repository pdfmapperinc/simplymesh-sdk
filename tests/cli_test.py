import hashlib
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from fixture import decode_glb, encode_glb, grid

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
    assert len(dirty_report["accepted_lods"]) == 1
    dirty_lod, = dirty_report["lod_candidates"]
    dirty_primitive, = dirty_lod["primitives"]
    assert dirty_primitive["input_faces_frozen_for_topology"] > 0
    assert dirty_lod["metrics"]["degenerate_triangles"] == dirty_report["input"]["metrics"]["degenerate_triangles"] == 1
    assert {"code": "INPUT_TOPOLOGY_UNREPAIRED"} in dirty_report["warnings"]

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
