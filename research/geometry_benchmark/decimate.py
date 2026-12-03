"""Evaluate Blender's native Decimate modifier on decoded geometry, retaining its loop attributes."""

import bpy
import json
from pathlib import Path
import sys
import time

source, destination, ratio = sys.argv[-3:]
result = []
start = time.monotonic()
for row in json.loads(Path(source).read_text()):
    mesh = bpy.data.meshes.new("Input primitive")
    v = row["vertices"]
    mesh.from_pydata(row["positions"], [], [v[i : i + 3] for i in range(0, len(v), 3)])
    attrs = row["attributes"]
    if set(attrs) - {"NORMAL", "TEXCOORD_0"}:
        raise ValueError("Benchmark adapter supports only measured normal/UV0 fixtures")
    if "TEXCOORD_0" in attrs:
        uv = mesh.uv_layers.new(name="UV0")
        for loop, w in zip(uv.data, row["wedge"]):
            loop.uv = attrs["TEXCOORD_0"][w][:2]
    if "NORMAL" in attrs:
        for poly in mesh.polygons:
            poly.use_smooth = True
        mesh.normals_split_custom_set([attrs["NORMAL"][w][:3] for w in row["wedge"]])
    mesh.update()
    obj = bpy.data.objects.new("Benchmark", mesh)
    bpy.context.collection.objects.link(obj)
    modifier = obj.modifiers.new("Decimate", "DECIMATE")
    modifier.ratio = float(ratio)
    modifier.use_collapse_triangulate = True
    bpy.context.view_layer.update()
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    dst = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=bpy.context.evaluated_depsgraph_get())
    dst.calc_loop_triangles()
    loops = [i for t in dst.loop_triangles for i in t.loops]
    out = {
        "positions": [list(v.co) for v in dst.vertices],
        "vertices": [dst.loops[i].vertex_index for i in loops],
        "attributes": {},
    }
    if "NORMAL" in attrs:
        out["attributes"]["NORMAL"] = [[*dst.corner_normals[i].vector, 0.0] for i in loops]
    if "TEXCOORD_0" in attrs:
        out["attributes"]["TEXCOORD_0"] = [[*dst.uv_layers["UV0"].data[i].uv, 0.0, 0.0] for i in loops]
    result.append(out)
    evaluated.to_mesh_clear()
    bpy.data.objects.remove(obj, do_unlink=True)
Path(destination).write_text(json.dumps(result, separators=(",", ":")))
print("Blender Decimate wall seconds", time.monotonic() - start)
