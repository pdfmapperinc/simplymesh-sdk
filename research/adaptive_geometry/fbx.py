"""Blender-only external FBX audit. Write derived GLB exclusively in the working directory."""

import bpy
import hashlib
import json
from pathlib import Path
import sys
import time
import numpy as np


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def fingerprint(points):
    a = np.rint(np.asarray(points) * 1e5).astype(np.int64).reshape(-1, 3)
    return hashlib.sha256(a[np.lexsort(a.T)].tobytes()).hexdigest() if len(a) else None


def snapshot():
    objects = {}
    bindings = {}
    coords = []
    uv = []
    normals = []
    oriented = []
    for o in bpy.context.scene.objects:
        row = dict(
            type=o.type,
            parent=o.parent.name if o.parent else None,
            world=np.array(o.matrix_world).round(7).tolist(),
        )
        if o.type == "MESH":
            m = o.data
            m.calc_loop_triangles()
            points = [list(o.matrix_world @ v.co) for v in m.vertices]
            coords.extend(points)
            row.update(
                data=m.name,
                vertices=len(m.vertices),
                faces=len(m.polygons),
                triangles=len(m.loop_triangles),
                uv=[x.name for x in m.uv_layers],
                materials=[s.name for s in o.material_slots],
                custom_normals=m.has_custom_normals,
                sharp=sum(e.use_edge_sharp for e in m.edges),
                modifiers=[s.type for s in o.modifiers],
            )
            for tri in m.loop_triangles:
                face = []
                for loop in tri.loops:
                    v = m.loops[loop].vertex_index
                    record = [
                        *points[v],
                        *list(
                            o.matrix_world.to_3x3().inverted().transposed() @ m.corner_normals[loop].vector
                        ),
                    ]
                    for layer in m.uv_layers:
                        record.extend(layer.data[loop].uv)
                    face.append(tuple(np.rint(np.asarray(record) * 1e5).astype(int).tolist()))
                oriented.append(
                    (o.name, tri.material_index, min(tuple(face[i:] + face[:i]) for i in range(3)))
                )
                for loop in tri.loops:
                    uv.append([list(layer.data[loop].uv) for layer in m.uv_layers])
                    normals.append(
                        list(
                            o.matrix_world.to_3x3().inverted().transposed() @ m.corner_normals[loop].vector
                        )
                    )
        objects[o.name] = row
    for m in bpy.data.materials:
        if not m.use_nodes:
            continue
        bindings[m.name] = dict(
            blend=m.surface_render_method,
            images=[
                dict(
                    name=n.image.name,
                    packed=bool(n.image.packed_file),
                    size=list(n.image.size),
                    outputs=[
                        [s.name, l.to_node.type, l.to_socket.name] for s in n.outputs for l in s.links
                    ],
                )
                for n in m.node_tree.nodes
                if n.type == "TEX_IMAGE" and n.image
            ],
        )
    return dict(
        oriented_corner_sha=hashlib.sha256(repr(sorted(oriented)).encode()).hexdigest(),
        objects=objects,
        bindings=bindings,
        world_bounds=[np.min(coords, 0).tolist(), np.max(coords, 0).tolist()] if coords else None,
        world_hash=fingerprint(coords),
        normals_hash=fingerprint(normals),
        uv_hash=hashlib.sha256(json.dumps(sorted(uv)).encode()).hexdigest(),
        scene_scale=bpy.context.scene.unit_settings.scale_length,
        actions=len(bpy.data.actions),
        armatures=len(bpy.data.armatures),
    )


dest = Path(sys.argv[-1])
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from asset_corpus import ROOT as owner_root

if dest.resolve().is_relative_to(owner_root):
    raise ValueError("Derived FBX files belong in the job workspace")
dest.mkdir(parents=True, exist_ok=True)
source = Path(sys.argv[-2])
reset()
if str(source) == "fixture":
    bpy.ops.mesh.primitive_cube_add()
    o = bpy.context.object
    o.name = "Cube"
    o.location = (1, 2, 3)
    o.scale = (0.5, 1, 1.5)
    mat = bpy.data.materials.new("Sample")
    mat.diffuse_color = (0.3, 0.5, 0.8, 1)
    o.data.materials.append(mat)
    source = dest / "synthetic.fbx"
    bpy.ops.export_scene.fbx(
        filepath=str(source), bake_anim=False, use_triangles=True, add_leaf_bones=False
    )
    reset()
before = hashlib.sha256(source.read_bytes()).hexdigest()
report = dict(before=before)
try:
    t = time.monotonic()
    result = bpy.ops.wm.fbx_import(filepath=str(source))
    if "FINISHED" not in result:
        raise ValueError(str(result))
    report["import_seconds"] = time.monotonic() - t
    original = snapshot()
    report["imported"] = original
    if original["armatures"] or original["actions"]:
        raise ValueError("animated_or_skinned_FBX_outside_static_profile")
    if any(min(im["size"]) <= 0 for mat in original["bindings"].values() for im in mat["images"]):
        raise ValueError("missing_active_image")
    glb = dest / "derived.glb"
    t = time.monotonic()
    bpy.ops.export_scene.gltf(filepath=str(glb), export_format="GLB", export_tangents=True)
    report["export_seconds"] = time.monotonic() - t
    reset()
    bpy.ops.import_scene.gltf(filepath=str(glb))
    after = snapshot()
    report["decoded"] = after

    def sig(s):
        return sorted(
            (v["type"], v["parent"], v.get("triangles", 0), len(v.get("uv", [])), v.get("materials", []))
            for v in s["objects"].values()
        )

    # Splitting vertices on hard seams changes cardinality. Compare bounds, oriented corner normals and UV.
    good = (
        original["oriented_corner_sha"] == after["oriented_corner_sha"]
        and original["objects"].keys() == after["objects"].keys()
        and all(
            np.allclose(v["world"], after["objects"][n]["world"], rtol=0, atol=1e-5)
            for n, v in original["objects"].items()
        )
        and sig(original) == sig(after)
        and np.allclose(original["world_bounds"], after["world_bounds"], atol=1e-5)
        and original["uv_hash"] == after["uv_hash"]
        and original["normals_hash"] == after["normals_hash"]
        and original["bindings"] == after["bindings"]
    )
    report.update(
        status="verified_control" if good else "roundtrip_difference",
        sha=hashlib.sha256(glb.read_bytes()).hexdigest(),
    )
except (RuntimeError, ValueError) as e:
    report.update(status="unsupported", reason=str(e))
report["after"] = hashlib.sha256(source.read_bytes()).hexdigest()
assert before == report["after"]
(dest / "audit.json").write_text(json.dumps(report, indent=1))
