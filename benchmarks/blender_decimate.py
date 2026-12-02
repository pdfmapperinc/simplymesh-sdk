"""Blender CLI baseline. Operates on a separate in-memory import."""
import json
import sys
import time

import bpy


source, output, ratio, timing = sys.argv[-4:]
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
bpy.ops.import_scene.gltf(filepath=source)
selected = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
if len(selected) != 1:
    raise RuntimeError("The first benchmark requires a single static mesh")
obj = selected[0]
start = time.perf_counter()
modifier = obj.modifiers.new("Decimate baseline", "DECIMATE")
modifier.ratio = float(ratio)
modifier.use_collapse_triangulate = True
bpy.context.view_layer.update()
evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
mesh = evaluated.to_mesh()
mesh.calc_loop_triangles()
triangles = len(mesh.loop_triangles)
evaluated.to_mesh_clear()
simplify = time.perf_counter() - start
bpy.ops.object.select_all(action="SELECT")
bpy.ops.export_scene.gltf(filepath=output, export_format="GLB", use_selection=True,
                          export_apply=True, export_animations=False, export_morph=False, export_skins=False)
with open(timing, "w", encoding="utf-8") as f:
    json.dump({"evaluation_ms": simplify * 1000, "evaluated_triangles": triangles,
               "blender": bpy.app.version_string}, f)
