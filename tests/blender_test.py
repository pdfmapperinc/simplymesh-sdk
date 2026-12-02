"""Run with Blender's Python. Exercise the real snapshot, binary, and import."""
import json
import hashlib
import os
import sys
import time
from pathlib import Path

import bpy

project = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project / "tests"))
from fixture import grid


def signature(obj):
    obj.data.calc_loop_triangles()
    return (
        obj.matrix_world.copy(),
        tuple(tuple(vertex.co) for vertex in obj.data.vertices),
        tuple(tuple(polygon.vertices) for polygon in obj.data.polygons),
        tuple(tuple(uv.uv) for uv in obj.data.uv_layers.active.data),
        tuple(material.name for material in obj.data.materials),
        len(obj.data.loop_triangles),
    )


output_directory = Path(sys.argv[-1])
output_directory.mkdir(parents=True, exist_ok=True)
fixture = output_directory / "input.glb"
grid(fixture, curvature=0.025)
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
bpy.ops.import_scene.gltf(filepath=str(fixture))
original, = (obj for obj in bpy.context.selected_objects if obj.type == "MESH")
bpy.ops.object.select_all(action="DESELECT")
original.select_set(True)
bpy.context.view_layer.objects.active = original
bpy.context.view_layer.update()
before = signature(original)

module = next(name for name in bpy.context.preferences.addons.keys() if name.endswith(".assetopt"))
extension = sys.modules[module]
assert extension.worker_path(bpy.context).is_file()
assert not bpy.context.preferences.addons[module].preferences.worker
bpy.context.preferences.addons[module].preferences.output = str(output_directory)
assert extension.output_root(bpy.context) == output_directory


def wait(job):
    deadline = time.monotonic() + 240
    updates = []
    while time.monotonic() < deadline:
        code, events = job.poll()
        updates.extend(events)
        if code is not None:
            return code, updates
        time.sleep(0.01)
    raise RuntimeError("worker timed out")


def verify_extension():
    job = extension.WorkerJob(output_directory)
    try:
        extension.export_selection(bpy.context, job.input)
        snapshot_hash = hashlib.sha256(job.input.read_bytes()).hexdigest()
        job.start(extension.worker_path(bpy.context), levels=4, packaged=True)
        code, events = wait(job)
        assert code in {0, 2}, (code, job.error(), events)
        assert events[0]["event"] == "started" and events[-1]["event"] == "finished"
        assert hashlib.sha256(job.input.read_bytes()).hexdigest() == snapshot_hash
        manifest = json.loads((job.output/"manifest.json").read_text())
        assert all(lod["verification"] == "sampled_visual" for lod in manifest["lods"])
        assert any(e.get("stage") == "P11" for e in events)
        result = bpy.ops.assetopt.import_result(directory=str(job.output))
        assert result == {"FINISHED"}
        root, = [collection for collection in bpy.context.scene.collection.children if "assetopt_report" in collection]
        first = root.children[0]
        mesh, = [obj for obj in first.objects if obj.type == "MESH"]
        mesh.data.calc_loop_triangles()
        assert len(root.children) >= 1 and len(mesh.data.loop_triangles) < before[-1]
        assert mesh.data.uv_layers.active and mesh.data.materials
        assert (mesh.matrix_world.translation - before[0].translation).length < 1e-5
        assert all(abs(mesh.matrix_world[row][column] - before[0][row][column]) < 1e-5
                   for row in range(4) for column in range(4))
        assert [child.hide_render for child in root.children] == [False] + [True] * (len(root.children) - 1)
        assert bpy.context.selected_objects == [original]
        assert signature(original) == before
        print("ASSETOPT_BLENDER_PASS", bpy.app.version_string, len(root.children), len(mesh.data.loop_triangles))
    finally:
        job.close()

    cancelled = extension.WorkerJob(output_directory)
    try:
        extension.export_selection(bpy.context, cancelled.input)
        cancelled.cancel()
        cancelled.start(extension.worker_path(bpy.context), packaged=True)
        code, events = wait(cancelled)
        assert code == 130 and events[-1]["status"] == "cancelled"
        assert not cancelled.output.exists()
        assert signature(original) == before
        print("ASSETOPT_BLENDER_CANCEL_PASS", bpy.app.version_string)
    finally:
        cancelled.close()


if not os.environ.get("ASSETOPT_TEST_GUI"):
    verify_extension()
else:
    # Exercise the same modal operator registered on the sidebar button in a real Blender window.
    def start():
        try:
            result = bpy.ops.assetopt.optimize()
            assert result == {"RUNNING_MODAL"}, result
        except Exception as error:
            (output_directory / "gui-result.txt").write_text(repr(error))
            bpy.ops.wm.quit_blender()
        return None

    deadline = time.monotonic() + 240
    phase = "import"

    def finish():
        global phase
        if extension.ACTIVE is not None and time.monotonic() < deadline:
            if phase == "await-renderer" and extension.ACTIVE.job.visual.process is not None:
                assert bpy.ops.assetopt.cancel() == {"FINISHED"}
                phase = "cancel"
            return 0.1
        try:
            assert extension.ACTIVE is None
            wm = bpy.context.window_manager
            assert signature(original) == before
            if phase == "import":
                assert "Imported" in wm.assetopt_stage, wm.assetopt_stage
                assert Path(wm.assetopt_report).is_file()
                assert bpy.ops.assetopt.optimize() == {"RUNNING_MODAL"}
                phase = "await-renderer"
                return 0.15
            if phase == "cancel":
                assert wm.assetopt_stage == "Cancelled", wm.assetopt_stage
                tiny = output_directory/"fallback-input.glb"
                grid(tiny, size=1)
                bpy.ops.object.select_all(action="DESELECT")
                bpy.ops.import_scene.gltf(filepath=str(tiny))
                meshes = [obj for obj in bpy.context.selected_objects if obj.type == "MESH"]
                assert len(meshes) == 1
                bpy.ops.object.select_all(action="DESELECT")
                meshes[0].select_set(True)
                bpy.context.view_layer.objects.active = meshes[0]
                assert bpy.ops.assetopt.optimize() == {"RUNNING_MODAL"}
                phase = "fallback"
                return 0.1
            assert "Imported verified fallback LOD0" in wm.assetopt_stage, wm.assetopt_stage
            directory = Path(wm.assetopt_report).parent
            level, = extension.read_levels(directory)
            assert level["kind"] == "original_compatible" and level["fallback"]
            assert any(child.get("fallback_kind") == "original_compatible"
                       for root in bpy.context.scene.collection.children for child in root.children)
            glb = directory/"LOD0.glb"
            data = bytearray(glb.read_bytes())
            data[-1] ^= 1
            glb.write_bytes(data)
            try:
                extension.read_levels(directory)
            except ValueError:
                pass
            else:
                raise AssertionError("Blender accepted a different GLB of the same length")
            collection_count = sum("assetopt_report" in col for col in bpy.context.scene.collection.children)
            assert collection_count == 2
            data = f"ASSETOPT_BLENDER_MODAL_PASS {bpy.app.version_string} import, cancellation, fallback warning and content verification"
        except Exception as error:
            data = f"FAIL {error!r}"
        (output_directory / "gui-result.txt").write_text(data)
        bpy.ops.wm.quit_blender()
        return None

    bpy.app.timers.register(start, first_interval=0.3)
    bpy.app.timers.register(finish, first_interval=1.5)
