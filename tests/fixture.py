"""Generate openly reproducible static GLB fixtures with no external assets."""
import base64
import json
import math
import struct
import zlib
from pathlib import Path


def encode_glb(document, binary):
    metadata = json.dumps(document, separators=(",", ":")).encode()
    metadata += b" " * (-len(metadata) % 4)
    binary = bytes(binary) + b"\0" * (-len(binary) % 4)
    return (
        struct.pack("<III", 0x46546C67, 2, 28 + len(metadata) + len(binary))
        + struct.pack("<II", len(metadata), 0x4E4F534A) + metadata
        + struct.pack("<II", len(binary), 0x004E4942) + binary
    )


def decode_glb(path):
    encoded = Path(path).read_bytes()
    json_size = struct.unpack_from("<I", encoded, 12)[0]
    return json.loads(encoded[20:20 + json_size]), encoded[28 + json_size:]


def checker_png():
    def chunk(kind, data):
        return (
            struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data))
        )

    pixels = bytearray()
    for y in range(64):
        pixels.append(0)
        for x in range(64):
            pixels.extend((217, 78, 55) if (x // 8 + y // 8) % 2 else (43, 140, 191))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )


def grid(path, size=64, curvature=0.0, seam=False, two_materials=False,
         node_scale=(1.25, 0.75, 1.5), quantized=False, defective=False, flipped=False, hole=False):
    """A UV grid, optionally curved and split by a seam or material boundary."""
    binary = bytearray()
    document = {
        "asset": {"version": "2.0", "generator": "Asset Optimizer synthetic fixture"},
        "bufferViews": [], "accessors": [], "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [
            {"name": "Fixture frame", "translation": [2, -3, 5], "children": [1]},
            {"name": "Relief", "mesh": 0, "translation": [0.25, 0.5, -0.125], "scale": node_scale},
        ],
        "meshes": [{"name": "Panel", "primitives": []}],
        "materials": [{"name": "Checker PBR", "pbrMetallicRoughness": {
            "baseColorTexture": {"index": 0}, "metallicFactor": 0.0, "roughnessFactor": 0.75,
        }}],
        "textures": [{"source": 0, "sampler": 0}], "samplers": [{"wrapS": 33071, "wrapT": 33071}],
        "images": [],
    }

    def view(data, target=None):
        binary.extend(b"\0" * (-len(binary) % 4))
        metadata = {"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)}
        if target:
            metadata["target"] = target
        document["bufferViews"].append(metadata)
        binary.extend(data)
        return len(document["bufferViews"]) - 1

    def accessor(data, value_format, kind, component, target, **metadata):
        packed = b"".join(struct.pack("<" + value_format, *item) for item in data)
        document["accessors"].append({
            "bufferView": view(packed, target), "type": kind, "componentType": component,
            "count": len(data), **metadata,
        })
        return len(document["accessors"]) - 1

    def add_panel(quarter):
        positions, normals, uvs, indices = [], [], [], []
        split = seam or two_materials
        start, end = (0, size) if not split else ((0, size // 2), (size // 2, size))[quarter]
        width = end - start + 1
        for y in range(size + 1):
            v = y / size
            for x in range(start, end + 1):
                u = x / size
                wave = math.sin(math.tau * u) * math.sin(math.pi * v)
                positions.append((u - 0.5, v - 0.5, curvature * wave))
                nx = -curvature * math.tau * math.cos(math.tau * u) * math.sin(math.pi * v)
                ny = -curvature * math.pi * math.sin(math.tau * u) * math.cos(math.pi * v)
                length = math.sqrt(nx * nx + ny * ny + 1.0)
                normals.append((nx / length, ny / length, 1.0 / length))
                uvs.append((u * 0.5 + (0.48 if split and quarter else 0), v))
        return positions, normals, uvs, [
            index
            for y in range(size)
            for x in range(width - 1)
            for index in ((y * width + x, y * width + x + 1, (y + 1) * width + x),
                          (y * width + x + 1, (y + 1) * width + x + 1, (y + 1) * width + x))
        ]

    panels = [add_panel(0)]
    if seam or two_materials:
        panels.append(add_panel(1))
    if seam and not two_materials:
        a, b = panels
        offset = len(a[0])
        panels = [(a[0] + b[0], a[1] + b[1], a[2] + b[2],
                   a[3] + [tuple(index + offset for index in tri) for tri in b[3]])]
    if two_materials:
        document["materials"].append({
            "name": "Second PBR", "pbrMetallicRoughness": {
                "baseColorTexture": {"index": 0}, "roughnessFactor": 0.22,
            },
        })
    for material, (positions, normals, uvs, triangles) in enumerate(panels):
        positions = [struct.unpack("<3f", struct.pack("<3f", *p)) for p in positions]
        if quantized:
            positions = [tuple(round((x + 0.5) * 32768) for x in p) for p in positions]
            value_format, component = "3Hxx", 5123
        else:
            value_format, component = "3f", 5126
        position = accessor(positions, value_format, "VEC3", component, 34962,
                            min=[min(p[i] for p in positions) for i in range(3)],
                            max=[max(p[i] for p in positions) for i in range(3)])
        if quantized:
            document["bufferViews"][document["accessors"][position]["bufferView"]]["byteStride"] = 8
            document["extensionsUsed"] = document["extensionsRequired"] = ["KHR_mesh_quantization"]
            document["nodes"][1]["scale"] = [x / 32768 for x in node_scale]
        attributes = {
            "POSITION": position,
            "NORMAL": accessor(normals, "3f", "VEC3", 5126, 34962),
            "TEXCOORD_0": accessor(uvs, "2f", "VEC2", 5126, 34962),
        }
        if flipped:
            a, b, c = triangles[len(triangles) // 2]
            triangles[len(triangles) // 2] = (a, c, b)
        if hole:
            del triangles[(size // 2 * size + size // 2) * 2]
        if defective:
            triangles = [*triangles, (0, 1, 2)]
        indices = [(i,) for tri in triangles for i in tri]
        document["meshes"][0]["primitives"].append({
            "attributes": attributes, "indices": accessor(indices, "I", "SCALAR", 5125, 34963),
            "material": material,
        })
    document["images"].append({"name": "Checker", "bufferView": view(checker_png()), "mimeType": "image/png"})
    document["buffers"] = [{"byteLength": len(binary)}]
    Path(path).write_bytes(encode_glb(document, binary))


def add_webp_transform(path, destination):
    """Replace the final PNG with a lossless WebP of the generated checker."""
    data = base64.b64decode("UklGRjgAAABXRUJQVlA4TCwAAAAvP8APAA9wH6dLZf8Gcf5jCYratoHKn3QA9NieEf0nG6Ao7N5A7hXuff9vAA==")
    document, binary = decode_glb(path)
    image = document["images"][0]
    image["mimeType"] = "image/webp"
    view = document["bufferViews"][image["bufferView"]]
    binary = binary[:view["byteOffset"]] + data
    view["byteLength"] = len(data)
    document["buffers"][0]["byteLength"] = len(binary)
    document["textures"][0].pop("source")
    document["textures"][0]["extensions"] = {"EXT_texture_webp": {"source": 0}}
    document["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["extensions"] = {
        "KHR_texture_transform": {"offset": [0.13, 0.17], "rotation": 0.35, "scale": [1.3, 0.8], "texCoord": 0}
    }
    for field in ("extensionsUsed", "extensionsRequired"):
        document[field] = [*document.get(field, []), "EXT_texture_webp", "KHR_texture_transform"]
    Path(destination).write_bytes(encode_glb(document, binary))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--size", type=int, default=64)
    parser.add_argument("--curvature", type=float, default=0.0)
    parser.add_argument("--seam", action="store_true")
    arguments = parser.parse_args()
    grid(arguments.output, arguments.size, arguments.curvature, arguments.seam)


def position_mesh(path, positions, faces):
    """Small, source-independent indexed triangle fixture."""
    vertex_bytes = b"".join(struct.pack("<3f", *p) for p in positions)
    index_bytes = b"".join(struct.pack("<3H", *f) for f in faces)
    doc = {"asset":{"version":"2.0"}, "scene":0, "scenes":[{"nodes":[0]}], "nodes":[{"mesh":0}],
           "meshes":[{"primitives":[{"attributes":{"POSITION":0},"indices":1}]}],
           "buffers":[{"byteLength":len(vertex_bytes)+len(index_bytes)}],
           "bufferViews":[{"buffer":0,"byteOffset":0,"byteLength":len(vertex_bytes),"target":34962},
                          {"buffer":0,"byteOffset":len(vertex_bytes),"byteLength":len(index_bytes),"target":34963}],
           "accessors":[{"bufferView":0,"componentType":5126,"type":"VEC3","count":len(positions),
                         "min":list(map(min,zip(*positions))),"max":list(map(max,zip(*positions)))},
                        {"bufferView":1,"componentType":5123,"type":"SCALAR","count":3*len(faces)}]}
    path.write_bytes(encode_glb(doc,vertex_bytes+index_bytes))
