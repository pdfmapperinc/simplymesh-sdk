import json
from pathlib import Path

import bpy


def read_levels(directory):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
    levels = manifest["lods"]
    if (not isinstance(levels, list) or len(levels) > 4
            or not levels or levels[0].get("lod") != 0
            or manifest.get("schema_version") != "2.0" or report.get("schema_version") != "2.0" or manifest.get("report") != "report.json"
            or manifest.get("status") not in {"success", "partial"}
            or report.get("status") != manifest["status"] or report.get("accepted_lods") != levels):
        raise ValueError("Worker manifest and report do not match")
    previous_id = -1
    previous_count = float("inf")
    for level in levels:
        identifier = level["lod"]
        count = level["triangles"]
        expected = f"LOD{identifier}.glb"
        if (type(identifier) is not int or not previous_id < identifier <= 3
                or type(count) is not int or not 0 < count < previous_count or level["file"] != expected
                or level.get("verification") != "sampled_visual" or level.get("fallback") is not False
                or (directory / expected).stat().st_size != level["bytes"]):
            raise ValueError("Worker output contains an invalid LOD")
        candidate = next((c for c in report["lod_candidates"] if c["lod"] == identifier), None)
        checks = candidate["visual_attempts"][-2:] if candidate and candidate["status"] == "accepted" else []
        if (len(checks) != 2 or [v["check"]["phase"] for v in checks] != ["selection","holdout"]
                or any(v["triangles"] != count or v["check"]["status"] != "passed" for v in checks)):
            raise ValueError("Missing final visual verification")
        previous_id, previous_count = identifier, count
    return levels


def import_levels(context, directory):
    levels = read_levels(directory)
    if not levels:
        return 0
    previously_selected = list(context.selected_objects)
    previously_active = context.view_layer.objects.active
    prior_objects = set(bpy.data.objects)
    root = bpy.data.collections.new("Asset Optimizer Result")
    root["assetopt_report"] = str(directory / "report.json")
    context.scene.collection.children.link(root)
    children = []
    try:
        for i, level in enumerate(levels):
            collection = bpy.data.collections.new(f"LOD{level['lod']}")
            children.append(collection)
            root.children.link(collection)
            collection["triangles"] = level["triangles"]
            collection["reference_fallback"] = level.get("fallback", False)
            existing = set(bpy.data.objects)
            result = bpy.ops.import_scene.gltf(filepath=str(directory / level["file"]))
            created = set(bpy.data.objects) - existing
            if result != {"FINISHED"} or not any(obj.type == "MESH" for obj in created):
                raise RuntimeError(f"Blender could not import {level['file']}")
            for obj in created:
                collection.objects.link(obj)
                for old in tuple(obj.users_collection):
                    if old != collection:
                        old.objects.unlink(obj)
            collection.hide_viewport = i != 0
            collection.hide_render = i != 0
    except Exception:
        for obj in set(bpy.data.objects) - prior_objects:
            bpy.data.objects.remove(obj, do_unlink=True)
        for child in children:
            bpy.data.collections.remove(child)
        bpy.data.collections.remove(root)
        raise
    finally:
        for obj in context.selected_objects:
            obj.select_set(False)
        for obj in previously_selected:
            if obj.name in context.view_layer.objects:
                obj.select_set(True)
        if previously_active is None or previously_active.name in context.view_layer.objects:
            context.view_layer.objects.active = previously_active
    return len(levels)


class ASSETOPT_OT_import_result(bpy.types.Operator):
    bl_idname = "assetopt.import_result"
    bl_label = "Import Asset Optimizer Result"
    bl_options = {"INTERNAL", "UNDO"}

    directory: bpy.props.StringProperty(subtype="DIR_PATH", options={"SKIP_SAVE"})

    def execute(self, context):
        try:
            imported = import_levels(context, Path(self.directory))
        except (OSError, KeyError, TypeError, ValueError, RuntimeError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"} if imported else {"CANCELLED"}
