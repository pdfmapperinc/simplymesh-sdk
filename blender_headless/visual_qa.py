"""Blender-side reference renderer. Invoked by tools/visual_qa.py."""
import hashlib
import json
import math
import sys
import time
from collections import deque
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector


VIEWS = [
    ("front", (0, -1, 0), False), ("rear", (0, 1, 0), False),
    ("left", (-1, 0, 0), False), ("right", (1, 0, 0), False),
    ("above", (0, -0.1, 1), False), ("below", (0, 0.1, -1), False),
    ("diagonal", (1, -2, 1), True), ("lower-diagonal", (-2, 1, -1), True),
]
# These cameras are reserved for offline regression and never served over IPC.
REGRESSION_VIEWS = [
    ("regression-upper-oblique", (-3, -1, 2), True),
    ("regression-low-oblique", (2, 3, -0.6), True),
]
IOU_LIMITS = (0.995, 0.985, 0.97, 0.94)


def image_array(path):
    image = bpy.data.images.load(str(path), check_existing=False)
    shape = (*reversed(image.size), 4)
    pixels = np.empty(math.prod(shape), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    rgba = pixels.reshape(shape)
    rgb = rgba[..., :3]
    # Blender exposes byte PNG pixels as encoded sRGB values.
    rgba[..., :3] = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return rgba


def write_image(path, pixels):
    height, width, _ = pixels.shape
    image = bpy.data.images.new(path.stem, width=width, height=height, alpha=True)
    encoded = pixels.copy()
    rgb = np.clip(encoded[..., :3], 0.0, 1.0)
    encoded[..., :3] = np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * rgb ** (1 / 2.4) - 0.055)
    image.pixels.foreach_set(np.ascontiguousarray(encoded, dtype=np.float32).ravel())
    image.file_format = "PNG"
    image.filepath_raw = str(path)
    image.save()
    bpy.data.images.remove(image)


def holes(mask):
    """Foreground-exterior connectivity with a four-neighbor background."""
    height, width = mask.shape
    exterior = np.zeros_like(mask)
    seeds = [(y, x) for y in range(height) for x in (0, width - 1)]
    seeds += [(y, x) for x in range(width) for y in (0, height - 1)]
    queue = deque()
    for y, x in seeds:
        if not mask[y, x] and not exterior[y, x]:
            exterior[y, x] = True
            queue.append((y, x))
    while queue:
        y, x = queue.popleft()
        for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= yy < height and 0 <= xx < width and not mask[yy, xx] and not exterior[yy, xx]:
                exterior[yy, xx] = True
                queue.append((yy, xx))
    return ~mask & ~exterior


def compare(before, after):
    a, b = before[..., 3] >= 0.5, after[..., 3] >= 0.5
    common = a & b
    union = np.count_nonzero(a | b)
    lost, gained = a & ~b, b & ~a
    new_hole_pixels = np.count_nonzero(a & holes(b))
    delta = np.abs(before[..., :3] - after[..., :3])
    difference = np.ones_like(before)
    difference[..., :3] = 0.02
    difference[common, :3] = np.clip(delta[common] * 4, 0.02, 1.0)
    difference[lost, :3] = (1.0, 0.04, 0.45)
    difference[gained, :3] = (0.05, 0.85, 1.0)
    return {
        "iou": float(np.count_nonzero(common) / union) if union else None,
        "reference_pixels": int(np.count_nonzero(a)),
        "lost_pixels": int(np.count_nonzero(lost)), "gained_pixels": int(np.count_nonzero(gained)),
        "new_enclosed_background_pixels": int(new_hole_pixels),
        "masked_rgb_mae_linear": float(np.mean(delta[common])) if np.any(common) else None,
    }, difference


def backdrop(image):
    background = np.full_like(image, 0.045)
    alpha = image[..., 3:]
    background[..., :3] = image[..., :3] * alpha + background[..., :3] * (1 - alpha)
    background[..., 3] = 1.0
    return background


def setup(size):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 12
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.seed = 17
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 6
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    if not scene.world:
        scene.world = bpy.data.worlds.new("Visual QA world")
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes.get("Background")
    background.inputs["Color"].default_value = (0.6, 0.65, 0.8, 1.0)
    background.inputs["Strength"].default_value = 0.30
    camera_data = bpy.data.cameras.new("QA camera")
    camera = bpy.data.objects.new("QA camera", camera_data)
    camera_data.type = "ORTHO"
    scene.collection.objects.link(camera)
    scene.camera = camera
    return scene, camera


def import_asset(path):
    existing = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    imported = set(bpy.data.objects) - existing
    meshes = [obj for obj in imported if obj.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"No mesh imported from {path}")
    bpy.context.view_layer.update()
    return imported, meshes


def reference_frame(meshes):
    points = [obj.matrix_world @ Vector(p) for obj in meshes for p in obj.bound_box]
    lower = Vector([min(p[i] for p in points) for i in range(3)])
    upper = Vector([max(p[i] for p in points) for i in range(3)])
    width = (upper - lower).length
    if width <= 0:
        raise RuntimeError("Cannot frame an empty surface")
    return (lower + upper) * 0.5, width


def add_lights(scene, center, width):
    for name, direction, energy in [
        ("Key", (2, -3, 4), 135), ("Fill", (-2, -1, 1), 55), ("Rim", (1, 3, 2), 90),
    ]:
        data = bpy.data.lights.new(name, "AREA")
        light = bpy.data.objects.new(name, data)
        scene.collection.objects.link(light)
        light.location = center + Vector(direction).normalized() * 2.2 * width
        light.rotation_euler = (center - light.location).to_track_quat("-Z", "Y").to_euler()
        data.size = 1.6 * width
        data.energy = energy * width * width


def render(scene, camera, center, width, destination, views=VIEWS):
    destination.mkdir()
    images = {}
    camera.data.ortho_scale = width * 1.13
    camera.data.clip_start = width * 0.001
    camera.data.clip_end = width * 20
    for name, direction, _ in views:
        # Small subpixel camera shifts can change binary contours, so the source
        # frame and camera transform are reused unchanged for every render.
        camera.location = center + Vector(direction).normalized() * (3 * width)
        camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
        file = destination / f"{name}.png"
        scene.render.filepath = str(file)
        bpy.ops.render.render(write_still=True)
        images[name] = image_array(file)
    return images


def clear_asset(objects):
    for obj in objects:
        bpy.data.objects.remove(obj, do_unlink=True)


def compare_variant(out, label, originals, variant, iou_limit, views=VIEWS):
    rows = []
    strip = []
    folder = out / f"difference-{label}"
    folder.mkdir()
    for name, _, holdout in views:
        before, after = originals[name], variant[name]
        metrics, difference = compare(before, after)
        metrics.update(view=name, holdout=holdout)
        rows.append(metrics)
        write_image(folder / f"{name}.png", difference)
        strip.append(np.concatenate((backdrop(before), backdrop(after), difference), axis=1))
    write_image(out / f"comparison-{label}.png", np.concatenate(strip[::-1], axis=0))
    measurable = [row for row in rows if row["iou"] is not None]
    result = {
        "iou_limit": iou_limit,
        "worst_iou": min((row["iou"] for row in measurable), default=None),
        "worst_holdout_iou": min((row["iou"] for row in measurable if row["holdout"]), default=None),
        "worst_masked_rgb_mae_linear": max((row["masked_rgb_mae_linear"] for row in rows
                                           if row["masked_rgb_mae_linear"] is not None), default=None),
        "new_enclosed_background_pixels": max(row["new_enclosed_background_pixels"] for row in rows),
        "views": rows,
    }
    result["passed_sampled_views"] = bool(measurable and all(
        row["iou"] >= iou_limit and row["new_enclosed_background_pixels"] <= max(4, row["reference_pixels"] * 0.0005)
        and row["masked_rgb_mae_linear"] is not None and row["masked_rgb_mae_linear"] <= 0.04
        for row in measurable
    ))
    return result


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    regression = args[0] == "--regression"
    if regression:
        args = args[1:]
    views = REGRESSION_VIEWS if regression else VIEWS
    out, size, original, reference, *candidate = args
    out, size = Path(out), int(size)
    scene, camera = setup(size)
    objects, meshes = import_asset(original)
    center, width = reference_frame(meshes)
    add_lights(scene, center, width)
    source_images = render(scene, camera, center, width, out / "before", views)
    clear_asset(objects)
    report = {"source": str(original), "blender": bpy.app.version_string, "renderer": "Cycles CPU",
              "suite": "independent_regression" if regression else "standard", "size": size, "samples": scene.cycles.samples, "seed": scene.cycles.seed,
              "camera_world_center": list(center), "camera_ortho_scale": width * 1.13,
              "color_metric": "linear RGB converted from Standard sRGB PNG, on the common foreground mask",
              "comparisons": {}}
    reference_images = source_images
    if reference != "-":
        objects, _ = import_asset(reference)
        reference_images = render(scene, camera, center, width, out / "repaired", views)
        clear_asset(objects)
        report["comparisons"]["source_vs_repaired"] = compare_variant(
            out, "repair", source_images, reference_images, IOU_LIMITS[0], views)
    for index, path in enumerate(candidate):
        filename = Path(path).stem
        lod = int(filename[-1]) if filename in {"LOD0", "LOD1", "LOD2", "LOD3"} else 0
        label = f"candidate-{index}-{filename}"
        objects, _ = import_asset(path)
        images = render(scene, camera, center, width, out / label, views)
        clear_asset(objects)
        report["comparisons"][label] = compare_variant(out, label, reference_images, images, IOU_LIMITS[lod], views)
    (out / "visual_report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print("ASSETOPT_VISUAL_QA", out / "visual_report.json")


class Session:
    def __init__(self):
        self.scene, self.camera = setup(256)
        self.frame = None
        self.cache = {}

    def images(self, path, destination, views):
        objects, meshes = import_asset(path)
        try:
            if self.frame is None:
                self.frame = reference_frame(meshes)
                add_lights(self.scene, *self.frame)
            return render(self.scene, self.camera, *self.frame, destination, views)
        finally:
            clear_asset(objects)
            bpy.data.orphans_purge(do_recursive=True)

    def check(self, request):
        phase, lod = request["phase"], request["lod"]
        if request["protocol"] != 2 or request["size"] != 256 or phase not in {"selection","final"} or not 0 <= lod < 4:
            raise ValueError("Unsupported visual request")
        views = [v for v in VIEWS if v[2] == (phase == "final")]
        out = Path(request["evidence"])
        if phase not in self.cache:
            original = self.images(request["original"],out/"original",views)
            repaired = self.images(request["repaired"],out/"repaired",views)
            repair = compare_variant(out,"original_repaired",original,repaired,IOU_LIMITS[0],views)
            self.cache[phase] = original,repaired,repair
        original,repaired,repair = self.cache[phase]
        candidate = Path(request["candidate"])
        def content_digest():
            digest = hashlib.sha256()
            with candidate.open("rb") as stream:
                for block in iter(lambda: stream.read(65536), b""):
                    digest.update(block)
            return digest.hexdigest()

        digest = content_digest()
        if digest != request["sha256"]:
            raise ValueError("Visual input SHA-256 mismatch")
        after = self.images(candidate,out/"candidate",views)
        if content_digest() != digest:
            raise ValueError("Visual input changed during rendering")
        comparisons = {"original_repaired":repair,
                       "repaired_candidate":compare_variant(out,"repaired_candidate",repaired,after,IOU_LIMITS[lod],views),
                       "original_candidate":compare_variant(out,"original_candidate",original,after,IOU_LIMITS[lod],views)}
        result = {key:request[key] for key in ("protocol","id","phase","size","lod","candidate_id")}
        result.update(sha256=digest, renderer="Cycles CPU / Blender "+bpy.app.version_string, comparisons=comparisons)
        if sys.platform == "darwin":
            import resource
            result["renderer_peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return result


def serve(channel):
    session = Session()
    # A normal supervisor stops us at worker exit. Bound idle lifetime if it disappears.
    for seq in range(1, 31):
        request = channel / f"request-{seq}.json"
        deadline = time.monotonic()+300
        while not request.is_file():
            if (channel/"stop").exists() or not channel.is_dir() or time.monotonic() >= deadline:
                return
            time.sleep(0.04)
        payload = json.loads(request.read_text(encoding="utf-8"))
        if payload["id"] != seq:
            raise ValueError("Visual sequence mismatch")
        result = session.check(payload)
        temporary = channel / f"response-{seq}.tmp"
        temporary.write_text(json.dumps(result,allow_nan=False),encoding="utf-8")
        temporary.replace(channel / f"response-{seq}.json")


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--")+1:]
    if args[0] == "--serve":
        serve(Path(args[1]))
    else:
        main()
