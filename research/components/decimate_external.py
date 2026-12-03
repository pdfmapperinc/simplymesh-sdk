"""Measure Blender's native import/modifier/export path when the common adapter refuses attributes."""

import json
from pathlib import Path
import sys
import bpy

source, folder = map(Path, sys.argv[-2:])
folder.mkdir(parents=True, exist_ok=False)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(source.resolve()))
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]


def inventory():
    rows = []
    for obj in meshes:
        m = obj.data
        m.calc_loop_triangles()
        rows.append(
            dict(
                name=obj.name,
                triangles=len(m.loop_triangles),
                vertices=len(m.vertices),
                uv=[l.name for l in m.uv_layers],
                slots=[s.name for s in obj.material_slots],
            )
        )
    return rows


before = inventory()
for obj in meshes:
    bpy.context.view_layer.objects.active = obj
    mod = obj.modifiers.new("Benchmark", "DECIMATE")
    mod.ratio = 0.5
    bpy.ops.object.modifier_apply(modifier=mod.name)
after = inventory()
bpy.ops.export_scene.gltf(
    filepath=str((folder / "candidate.glb").resolve()),
    export_format="GLB",
    export_texcoords=True,
    export_normals=True,
    export_tangents=True,
    export_animations=False,
)
(folder / "blender.json").write_text(
    json.dumps(
        dict(before=before, after=after, version=bpy.app.version_string), indent=1
    )
)
