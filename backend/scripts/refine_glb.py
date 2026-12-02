"""Trusted headless Blender asset pass. Receives GLB and validated JSON only."""
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector


def blender_vector(xyz):
    x, y, z = xyz
    return Vector((x, -z, y))


def author_motion(obj, frames):
    original = obj.matrix_world.copy()
    obj.rotation_mode = "XYZ"
    obj.matrix_world = original
    for index, pose in enumerate(frames):
        frame = 1 + index * 2
        pivot = Matrix.Translation(blender_vector(pose["pivot"]))
        move = Matrix.Translation(blender_vector(pose["translation"]))
        axis = blender_vector(pose["axis"])
        rotate = Matrix.Rotation(pose["rotation"], 4, axis)
        scale = Matrix.Scale(pose["scale"], 4)
        obj.matrix_world = move @ pivot @ rotate @ scale @ pivot.inverted() @ original
        for channel in ("location", "rotation_euler", "scale"):
            obj.keyframe_insert(data_path=channel, frame=frame)
    obj.animation_data.action.name = f"{obj['partId']}_default_settings"
    obj.matrix_world = original


def main():
    source, output, recipe = sys.argv[sys.argv.index("--") + 1:]
    instructions = json.loads(Path(recipe).read_text(encoding="utf-8"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=source, merge_vertices=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    by_part = {obj.get("partId"): obj for obj in scene.objects if obj.type == "MESH"}
    for id, part in instructions["parts"].items():
        obj = by_part[id]
        obj.data.validate(clean_customdata=False)
        mesh = bmesh.new()
        try:
            mesh.from_mesh(obj.data)
            for face in mesh.faces:
                face.smooth = True
            for edge in mesh.edges:
                edge.smooth = edge.is_manifold and edge.calc_face_angle() < math.radians(35)
            mesh.to_mesh(obj.data)
        finally:
            mesh.free()
        world = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
        center = (sum(p.x for p in world) / 8, sum(p.y for p in world) / 8)
        obj["labelPosition"] = [center[0], max(p.z for p in world) + .18, -center[1]]
        for slot in obj.material_slots:
            material = slot.material
            if material and material.node_tree:
                shader = next((node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
                if shader:
                    shader.inputs["Roughness"].default_value = part["roughness"]
                    shader.inputs["Metallic"].default_value = part["metallic"]
        if id in instructions["motions"]:
            author_motion(obj, instructions["motions"][id])
    scene.frame_set(1)
    bpy.ops.export_scene.gltf(filepath=output, export_format="GLB", export_extras=True, export_animations=True,
                             export_frame_range=False)


if __name__ == "__main__":
    main()
