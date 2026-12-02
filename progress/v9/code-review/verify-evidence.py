"""Reassemble the archived synthetic GLBs in memory, without SDK, numpy or inputs."""
import hashlib
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    return json.loads((ROOT / name).read_text())


def encoded_digest(vertices, triangles):
    points = b"".join(struct.pack("<3f", *v) for v in vertices)
    indices = b"".join(struct.pack("<3I", *tri) for tri in triangles)
    binary = points + indices
    doc = dict(asset={"version": "2.0"}, scene=0, scenes=[{"nodes": [0]}],
               nodes=[{"mesh": 0}], meshes=[{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
               buffers=[{"byteLength": len(binary)}],
               bufferViews=[{"buffer": 0, "byteLength": len(points), "target": 34962},
                            {"buffer": 0, "byteOffset": len(points), "byteLength": len(indices), "target": 34963}],
               accessors=[{"bufferView": 0, "type": "VEC3", "componentType": 5126, "count": len(vertices),
                           "min": list(map(min, zip(*vertices))), "max": list(map(max, zip(*vertices)))},
                          {"bufferView": 1, "type": "SCALAR", "componentType": 5125, "count": 3 * len(triangles)}])
    meta = json.dumps(doc, separators=(",", ":")).encode()
    meta += b" " * (-len(meta) % 4)
    blob = (struct.pack("<4sII", b"glTF", 2, 28 + len(meta) + len(binary))
            + struct.pack("<I4s", len(meta), b"JSON") + meta
            + struct.pack("<I4s", len(binary), b"BIN\0") + binary)
    return hashlib.sha256(blob).hexdigest()


def main():
    fixtures = load("reports/fixtures.json")
    patches = load("reports/decoded-patches.json")
    origins = load("reports/provenance.json")
    bench = {row["split"] + "/" + row["case"]: row for row in load("benchmarks/synthetic.json")}
    assert len(bench) == len(fixtures) == 24 and len(patches) == 10
    for case, fixture in fixtures.items():
        vertices = fixture["truth_vertices"][:]
        faces = fixture["faces"]
        assert encoded_digest(vertices, faces) == fixture["truth_sha"], case
        for i, xyz in fixture["input_vertex_changes"]:
            vertices[i] = xyz
        initial = encoded_digest(vertices, faces)
        assert initial == fixture["input_sha"] == bench[case]["input_sha"], case
        if case not in patches:
            assert initial == bench[case]["output_sha"], case
            continue
        patch = patches[case]
        orig = origins[case]
        assert len(vertices) == patch["source_vertices"]
        vertices.extend(patch["appended_vertices"])
        new_faces = dict(zip(orig["new_region_faces"], patch["patch_faces"]))
        assert set(new_faces) == {i for i, f in enumerate(orig["faces"]) if f is None}
        preserved = [f for f in orig["faces"] if f is not None]
        assert sorted(preserved + orig["removed"]) == list(range(len(faces))), case
        decoded = [new_faces[i] if source is None else faces[source] for i, source in enumerate(orig["faces"])]
        assert encoded_digest(vertices, decoded) == patch["sha256"] == bench[case]["output_sha"], case

    graph = load("reports/region-conflicts.json")
    assert len(set(graph["nodes"])) == 124 and len(graph["edges"]) == 54
    print("Verified 24 truth and 24 damaged GLB hashes, 10 reconstructed GLB hashes, "
          "14 unchanged outputs, the outside-face partition and archived graph counts.")


if __name__ == "__main__":
    main()
