"""Calibrate local vs world distance in Blender Edit Mode on a non-uniformly scaled gap."""

import struct
from repair_jobs import negative, decode_glb, write
from common import BASE, BLENDER, LAB, run

if __name__ == "__main__":
    for label, scale, multiplier in (("large", 4, 1), ("small", 0.25, 4)):
        dest = BASE / "repair/scale-check" / label
        dest.mkdir(parents=True)
        path = dest / "input.glb"
        negative(path, "gap")
        doc, b = decode_glb(path)
        b = bytearray(b)
        doc["nodes"][0]["scale"] = [scale, 1, 1]
        for p in doc["meshes"][0]["primitives"]:
            a = doc["accessors"][p["attributes"]["POSITION"]]
            offset = doc["bufferViews"][a["bufferView"]].get("byteOffset", 0)
            for i in range(a["count"]):
                at = offset + 12 * i
                x = struct.unpack_from("<f", b, at)[0]
                struct.pack_into("<f", b, at, x * multiplier)
            a["min"][0] *= multiplier
            a["max"][0] *= multiplier
        write(path, doc, b)
        run(
            [
                BLENDER,
                "-b",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                LAB / "blender_repair.py",
                "--",
                path,
                dest,
            ],
            dest / "log.txt",
        )
