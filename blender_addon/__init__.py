from pathlib import Path
import os
import time

import bpy

from .import_result import ASSETOPT_OT_import_result, read_levels
from .process import WorkerJob
from .snapshot import export_selection

PACKAGE = __package__
STAGES = {"P00": "Reading snapshot", "P02": "Analyzing mesh", "P03": "Repairing mesh", "P06": "Simplifying and checking", "P11": "Checking rendered appearance", "P14": "Validating exported GLB"}
ACTIVE = None


def preferences(context):
    registration = context.preferences.addons.get(PACKAGE)
    return registration.preferences if registration else None


def worker_path(context):
    prefs = preferences(context)
    if prefs and prefs.worker:
        return Path(bpy.path.abspath(prefs.worker))
    return bundled_worker_path()


def bundled_worker_path():
    executable = "assetopt_worker.exe" if os.name == "nt" else "assetopt_worker"
    return Path(__file__).resolve().parent / "binaries" / executable


def output_root(context):
    prefs = preferences(context)
    if prefs and prefs.output:
        return Path(bpy.path.abspath(prefs.output)).expanduser()
    if bpy.data.filepath:
        return Path(bpy.data.filepath).parent / "Asset Optimizer"
    return Path.home() / "Asset Optimizer"


class ASSETOPT_Preferences(bpy.types.AddonPreferences):
    bl_idname = PACKAGE

    worker: bpy.props.StringProperty(name="Worker executable", subtype="FILE_PATH")
    output: bpy.props.StringProperty(name="Output folder", subtype="DIR_PATH")

    def draw(self, _context):
        self.layout.prop(self, "worker")
        self.layout.prop(self, "output")


class ActiveOptimization:
    def __init__(self, context, job):
        self.job = job
        self.window_manager = context.window_manager
        self.window = context.window
        self.scene = context.scene
        self.timer = None
        self.next_poll = 0.0

    def close(self):
        global ACTIVE
        if ACTIVE is self:
            ACTIVE = None
        try:
            if self.timer is not None:
                self.window_manager.event_timer_remove(self.timer)
                self.timer = None
        finally:
            self.job.close()

    def request_cancel(self):
        if self.job.process.poll() is None:
            self.job.cancel()
            self.window_manager.assetopt_stage = "Cancelling"


class ASSETOPT_OT_optimize(bpy.types.Operator):
    bl_idname = "assetopt.optimize"
    bl_label = "Optimize Asset"

    @classmethod
    def poll(cls, context):
        return ACTIVE is None and context.mode == "OBJECT" and bool(context.selected_objects)

    def execute(self, context):
        global ACTIVE
        run = None
        worker = worker_path(context)
        try:
            if not worker.is_file():
                raise FileNotFoundError("Worker missing. Install a packaged extension or set Worker executable in Preferences")
            if context.window is None:
                raise RuntimeError("Optimize Asset requires a Blender window")
            destination = output_root(context)
            destination.mkdir(parents=True, exist_ok=True)
            run = ActiveOptimization(context, WorkerJob(destination))
            export_selection(context, run.job.input)
            run.job.start(worker, packaged=worker == bundled_worker_path())
            wm = run.window_manager
            run.timer = wm.event_timer_add(0.15, window=run.window)
            wm.modal_handler_add(self)
            ACTIVE = run
            self.run = run
            wm.assetopt_stage = "Starting worker"
            wm.assetopt_progress = 0
            return {"RUNNING_MODAL"}
        except (OSError, ValueError, RuntimeError) as error:
            if run is not None:
                run.close()
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}

    def modal(self, context, event):
        run = self.run
        if ACTIVE is not run:
            return {"CANCELLED"}
        if event.type == "ESC":
            run.request_cancel()
            return {"RUNNING_MODAL"}
        if event.type != "TIMER" or time.monotonic() < run.next_poll:
            return {"PASS_THROUGH"}
        run.next_poll = time.monotonic() + 0.1
        wm, job = run.window_manager, run.job
        try:
            code, updates = job.poll()
            if job.cancel_started is None:
                for update in updates:
                    if "stage" in update:
                        wm.assetopt_stage = STAGES.get(update["stage"], update["stage"])
                    if "job_fraction" in update:
                        wm.assetopt_progress = update["job_fraction"]
            for area in run.window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
            if code is None:
                return {"PASS_THROUGH"}
            if job.cancel_started is not None or code == 130:
                wm.assetopt_stage = "Cancelled"
                run.close()
                return {"CANCELLED"}
            final = job.finished or {}
            destination = job.output
            if (destination / "report.json").is_file():
                wm.assetopt_report = str(destination / "report.json")
            if code not in {0, 2} or final.get("status") != ("success" if code == 0 else "partial"):
                raise RuntimeError(final.get("message") or job.error() or f"Worker stopped with exit code {code}")
            if not (destination / "report.json").is_file():
                raise RuntimeError("Worker report is missing")
            wm.assetopt_report = str(destination / "report.json")
            levels = read_levels(destination)
            if context.scene == run.scene and levels:
                if bpy.ops.assetopt.import_result(directory=str(destination)) != {"FINISHED"}:
                    raise RuntimeError("Result is saved on disk. Blender could not import it")
            if context.scene != run.scene:
                message = "Result saved. Switch back to the original scene to import"
            elif levels[0].get("fallback"):
                source = "repaired reference" if levels[0]["kind"] == "repaired_reference" else "original-compatible mesh"
                message = f"Imported verified fallback LOD0 ({source}). See report for reason"
            elif code == 2:
                message = f"Imported {len(levels)} validated LODs. See report for limits"
            else:
                message = f"Imported {len(levels)} validated LODs"
            wm.assetopt_stage = message
            self.report({"WARNING"} if code == 2 else {"INFO"}, message)
            run.close()
            return {"FINISHED"}
        except (OSError, KeyError, TypeError, ValueError, RuntimeError, ReferenceError) as error:
            wm.assetopt_stage = "Failed"
            run.close()
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}

    def cancel(self, _context):
        if ACTIVE is getattr(self, "run", None) and ACTIVE is not None:
            ACTIVE.close()


class ASSETOPT_OT_cancel(bpy.types.Operator):
    bl_idname = "assetopt.cancel"
    bl_label = "Cancel Optimization"

    @classmethod
    def poll(cls, _context):
        return ACTIVE is not None and ACTIVE.job.cancel_started is None

    def execute(self, _context):
        ACTIVE.request_cancel()
        return {"FINISHED"}


class ASSETOPT_PT_panel(bpy.types.Panel):
    bl_label = "Asset Optimizer"
    bl_idname = "ASSETOPT_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Asset Optimizer"

    def draw(self, context):
        layout = self.layout
        wm = context.window_manager
        if ACTIVE is None:
            layout.operator("assetopt.optimize")
        else:
            layout.progress(factor=wm.assetopt_progress, text=wm.assetopt_stage, type="BAR")
            layout.operator("assetopt.cancel")
        if ACTIVE is None and wm.assetopt_stage:
            layout.label(text=wm.assetopt_stage)
        if wm.assetopt_report:
            layout.operator("wm.path_open", text="Open Report", icon="TEXT").filepath = wm.assetopt_report


CLASSES = (ASSETOPT_Preferences, ASSETOPT_OT_import_result, ASSETOPT_OT_optimize, ASSETOPT_OT_cancel, ASSETOPT_PT_panel)


@bpy.app.handlers.persistent
def abort_active_job(_):
    if ACTIVE is not None:
        ACTIVE.close()


def register():
    bpy.app.handlers.load_pre.append(abort_active_job)
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.assetopt_stage = bpy.props.StringProperty(options={"SKIP_SAVE"})
    bpy.types.WindowManager.assetopt_progress = bpy.props.FloatProperty(min=0, max=1, options={"SKIP_SAVE"})
    bpy.types.WindowManager.assetopt_report = bpy.props.StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})


def unregister():
    abort_active_job(None)
    bpy.app.handlers.load_pre.remove(abort_active_job)
    del bpy.types.WindowManager.assetopt_report
    del bpy.types.WindowManager.assetopt_progress
    del bpy.types.WindowManager.assetopt_stage
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
