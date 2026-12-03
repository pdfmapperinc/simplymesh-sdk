"""Inspect imported nodes, then render the actual Base Color link through an emission surface."""

import sys, json
from pathlib import Path
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "blender_headless"))
from visual_qa import setup, import_asset, reference_frame, clear_asset


def describe(mesh):
    layers = [l.name for l in mesh.data.uv_layers]
    out = []
    for mat in mesh.data.materials:
        tree = mat.node_tree
        nodes = []
        for node in tree.nodes:
            row = {"type": node.bl_idname, "name": node.name}
            if node.type == "TEX_IMAGE":
                im = node.image
                row.update(
                    image=im.name,
                    dimensions=list(im.size),
                    colorspace=im.colorspace_settings.name,
                    extension=node.extension,
                    filter=node.interpolation,
                )
            if node.type == "MAPPING":
                row.update(
                    {k: list(node.inputs[k].default_value) for k in ("Location", "Rotation", "Scale")}
                )
            if node.type == "UVMAP":
                row["uv"] = node.uv_map
            nodes.append(row)
        links = [
            [l.from_node.name, l.from_socket.name, l.to_node.name, l.to_socket.name] for l in tree.links
        ]
        out.append(dict(nodes=nodes, links=links))
        principled = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        base = principled.inputs["Base Color"]
        em = tree.nodes.new("ShaderNodeEmission")
        if base.is_linked:
            tree.links.new(base.links[0].from_socket, em.inputs["Color"])
        else:
            em.inputs["Color"].default_value = base.default_value
        output = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
        tree.links.new(em.outputs[0], output.inputs["Surface"])
    return dict(active=mesh.data.uv_layers.active.name, layers=layers, materials=out)


def main():
    args = sys.argv[sys.argv.index("--") + 1 :]
    folder = Path(args[0])
    folder.mkdir(parents=True, exist_ok=False)
    scene, cam = setup(256)
    scene.cycles.samples = 8
    scene.render.dither_intensity = 0
    graph = {}
    center = None
    for arg in args[1:]:
        name, path = arg.split("=", 1)
        objects, meshes = import_asset(path)
        graph[name] = [describe(m) for m in meshes]
        if center is None:
            center, width = reference_frame(meshes)
            cam.data.ortho_scale = width * 1.08
            cam.location = center + Vector((0, -1, 0)) * 3 * width
            cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
        bpy.context.view_layer.update()

        def pixel(p):
            a = world_to_camera_view(scene, cam, Vector((p[0], -p[2], p[1])))
            return [256 * a.x - 0.5, 256 * (1 - a.y) - 0.5]

        if "projection" not in graph:
            graph["projection"] = [pixel(p) for p in ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1))]
        scene.render.filepath = str((folder / (name + ".png")).resolve())
        bpy.ops.render.render(write_still=True)
        clear_asset(objects)
    graph["blender"] = bpy.app.version_string
    (folder / "graphs.json").write_text(json.dumps(graph, indent=1))


if __name__ == "__main__":
    main()
