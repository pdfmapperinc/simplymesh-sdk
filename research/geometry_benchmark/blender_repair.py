"""Replay the owner's Blender workflow and capture actual evaluated corner data at each stage."""

import bpy
import json
import numpy as np
from pathlib import Path
import sys

src, dest = map(Path, sys.argv[-2:])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(src))
objects = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not objects or len({o.data.as_pointer() for o in objects}) != len(objects):
    raise ValueError("requires unshared mesh objects")
info = {
    "blender": bpy.app.version_string,
    "scene_units": bpy.context.scene.unit_settings.system,
    "scale_length": bpy.context.scene.unit_settings.scale_length,
    "objects": [{"name": o.name, "matrix_world": [list(r) for r in o.matrix_world]} for o in objects],
    "stages": {},
}


def snapshot(tag):
    stats = []
    for i, o in enumerate(objects):
        m = o.data
        m.calc_loop_triangles()
        tris = list(m.loop_triangles)
        loops = np.array([t.loops[:] for t in tris], dtype=int)
        xyz = np.array([v.co[:] for v in m.vertices])
        matrix = np.array(o.matrix_world)
        world = xyz @ matrix[:3, :3].T + matrix[:3, 3]
        faces = np.array([t.vertices[:] for t in tris], dtype=int)
        ns = np.array([list(n.vector) for n in m.corner_normals])[loops]
        uv = (
            np.stack([np.array([u.uv[:] for u in layer.data])[loops] for layer in m.uv_layers])
            if m.uv_layers
            else np.empty((0, *faces.shape, 2))
        )
        mats = [slot.name if slot else "" for slot in m.materials]
        slots = np.array([t.material_index for t in tris])
        np.savez_compressed(
            dest / f"{tag}-{i}.npz",
            local=xyz,
            world=world,
            triangles=faces,
            uv=uv,
            normal=ns,
            material=slots,
        )
        stats.append(
            dict(
                vertices=len(xyz),
                edges=len(m.edges),
                faces=len(m.polygons),
                triangles=len(tris),
                uv_layers=[u.name for u in m.uv_layers],
                custom_normals=m.has_custom_normals,
                material_slots=mats,
            )
        )
    info["stages"][tag] = stats
    bpy.ops.export_scene.gltf(
        filepath=str(dest / (tag + ".glb")),
        export_format="GLB",
        export_animations=False,
        export_skins=False,
        export_morph=False,
    )


def edit(operation):
    for o in objects:
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        if operation == "weld":
            bpy.ops.mesh.remove_doubles(threshold=0.0001)
        else:
            bpy.ops.mesh.normals_make_consistent(inside=False)
        bpy.ops.object.mode_set(mode="OBJECT")


snapshot("B")
edit("weld")
snapshot("C")
edit("normals")
snapshot("D")
(dest / "blender.json").write_text(json.dumps(info, indent=1))
