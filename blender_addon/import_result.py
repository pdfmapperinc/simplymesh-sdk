import hashlib
import json
import shutil
import tempfile
from pathlib import Path

import bpy


def verify_content(path, level):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        size = 0
        for block in iter(lambda: stream.read(65536), b""):
            digest.update(block)
            size += len(block)
    if size != level["bytes"] or digest.hexdigest() != level["sha256"]:
        raise ValueError("Published GLB content does not match verification")


def read_levels(directory):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
    levels = manifest["lods"]
    if (not isinstance(levels, list) or not 1 <= len(levels) <= 4 or levels[0].get("lod") != 0
            or manifest.get("schema_version") != "4.0" or report.get("schema_version") != "4.0"
            or manifest.get("report") != "report.json" or manifest.get("status") not in {"success", "partial"}
            or report.get("status") != manifest["status"] or report.get("accepted_lods") != levels
            or report["quality"]["visual"] != "provider_required"):
        raise ValueError("Worker manifest and report do not match")
    previous_id = -1
    previous_count = None
    for level in levels:
        identifier = level["lod"]
        count = level["triangles"]
        expected = f"LOD{identifier}.glb"
        fallback = level["fallback"]
        kind = level["kind"]
        if (type(identifier) is not int or not previous_id < identifier <= 3
                or type(count) is not int or count <= 0 or level["file"] != expected
                or level.get("verification") != "sampled_visual" or type(fallback) is not bool
                or previous_count is not None and (previous_count - count) / previous_count < 0.05
                or not fallback and kind != "optimized"
                or fallback and (kind not in {"repaired_reference", "original_compatible"}
                                 or identifier != 0 or len(levels) != 1 or level["target_met"] is not False
                                 or not level.get("fallback_reason") or manifest["status"] != "partial")
                or manifest["status"] == "success" and level["target_met"] is not True):
            raise ValueError("Worker output contains an invalid LOD")
        candidate = next((c for c in report["lod_candidates"] if c["lod"] == identifier), None)
        if (candidate is None or candidate["status"] != ("fallback" if fallback else "accepted")
                or candidate["selected_candidate_id"] != level["candidate_id"]):
            raise ValueError("Worker report refers to a different candidate")
        gate = candidate["intersections"][level["candidate_id"]]
        if (report["intersections"]["original"]["complete"] is not True
                or report["intersections"]["repaired"]["complete"] is not True or gate["sha256"] != level["sha256"]
                or kind != "original_compatible" and report["intersections"]["repaired"]["status"] != "passed"
                or any(gate[phase]["status"] != "passed" or gate[phase]["complete"] is not True
                       for phase in ("native", "decoded"))):
            raise ValueError("Missing intersection verification for this GLB")
        checks = candidate["visual_attempts"][-2:]
        if (len(checks) != 2 or [v["check"]["phase"] for v in checks] != ["selection", "final"]
                or any(v["triangles"] != count or v["bytes"] != level["bytes"] or v["check"]["status"] != "passed"
                       or any(v[key] != level[key] or v["check"][key] != level[key]
                              for key in ("candidate_id", "sha256")) for v in checks)):
            raise ValueError("Missing visual verification for this GLB")
        verify_content(directory / expected, level)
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
            collection["reference_fallback"] = level["fallback"]
            if level["fallback"]:
                collection["fallback_kind"] = level["kind"]
                collection["fallback_reason"] = level["fallback_reason"]
            existing = set(bpy.data.objects)
            with tempfile.TemporaryDirectory(prefix="assetopt-import-") as temporary:
                snapshot = Path(temporary) / level["file"]
                shutil.copyfile(directory / level["file"], snapshot)
                verify_content(snapshot, level)
                result = bpy.ops.import_scene.gltf(filepath=str(snapshot))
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
