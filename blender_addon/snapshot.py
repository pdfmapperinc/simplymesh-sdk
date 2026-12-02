from pathlib import Path

import bpy


def export_selection(context, destination: Path):
    selection = context.selected_objects
    if context.mode != "OBJECT" or not selection or any(obj.type != "MESH" for obj in selection):
        raise ValueError("Select static mesh objects in Object Mode")
    for obj in selection:
        if obj.data.shape_keys or any(mod.type == "ARMATURE" for mod in obj.modifiers):
            raise ValueError("Shape keys and armature modifiers are outside the current static profile")
    result = bpy.ops.export_scene.gltf(
        filepath=str(destination),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_animations=False,
        export_morph=False,
        export_skins=False,
        export_cameras=False,
        export_lights=False,
    )
    if result != {"FINISHED"} or not destination.is_file():
        raise RuntimeError("Blender could not export the selected mesh")
