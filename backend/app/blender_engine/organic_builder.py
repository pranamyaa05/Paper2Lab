# -*- coding: utf-8 -*-
"""Build high-detail smooth biological cutaway 3D anatomy models directly in Blender 5.3.

Accepts purely declarative JSON geometry specs (SUBSURF spheres/shells, SOLIDIFY hollow layers,
BOOLEAN cutaway sections, and smooth BEZIER curve nerves/vessels) and exports multi-part GLB + .blend.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def to_blender(v) -> Vector:
    """Convert glTF Y-up [x, y, z] coordinates to Blender Z-up (x, -z, y)."""
    return Vector((float(v[0]), -float(v[2]), float(v[1])))


def hex_to_rgb(color_hex: str) -> tuple[float, float, float]:
    h = (color_hex or "#e58c8a").lstrip("#")
    if len(h) != 6:
        return (0.9, 0.55, 0.54)
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


def make_organic_material(name: str, color_hex: str, opacity: float, kind: str = "solid"):
    rgb = hex_to_rgb(color_hex)
    mat = bpy.data.materials.new(name=f"P2L_Org_{name}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if not bsdf:
        return mat

    alpha = max(0.12, min(1.0, float(opacity)))
    bsdf.inputs["Base Color"].default_value = (*rgb, alpha)
    if kind == "glass" or alpha < 0.72:
        bsdf.inputs["Roughness"].default_value = 0.1
        bsdf.inputs["IOR"].default_value = 1.38
        bsdf.inputs["Alpha"].default_value = min(alpha, 0.52)
        mat.surface_render_method = "BLENDED"
    else:
        bsdf.inputs["Roughness"].default_value = 0.34
        if "Subsurface Weight" in bsdf.inputs:
            bsdf.inputs["Subsurface Weight"].default_value = 0.18
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.25
        bsdf.inputs["Alpha"].default_value = 1.0
    return mat


def _apply_cutaway(obj, pos: Vector, size: Vector):
    """Carve an upper-front octant cutaway so internal anatomy (e.g. retina, chambers) stays clearly visible."""
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(pos.x + size.x * 0.45, pos.y - size.y * 0.48, pos.z + size.z * 0.45))
    cutter = bpy.context.active_object
    assert cutter is not None
    cutter.scale = (max(0.1, size.x * 1.15), max(0.1, size.y * 1.15), max(0.1, size.z * 1.15))
    bpy.context.view_layer.objects.active = obj
    bool_mod = obj.modifiers.new(name="Cutaway", type="BOOLEAN")
    bool_mod.operation = "DIFFERENCE"
    bool_mod.object = cutter
    bpy.ops.object.modifier_apply(modifier=bool_mod.name)
    bpy.data.objects.remove(cutter, do_unlink=True)


def create_organic_part(spec: dict):
    pid = str(spec["id"])
    shape = str(spec.get("shape", "ellipsoid")).lower()
    pos = to_blender(spec.get("position", [0, 0, 0]))
    raw_size = spec.get("size", [1.0, 1.0, 1.0])
    # Swap Y/Z size magnitudes to match Blender Z-up
    size = Vector((max(0.04, float(raw_size[0])), max(0.04, float(raw_size[2])), max(0.04, float(raw_size[1]))))
    rot = spec.get("rotation", [0, 0, 0])
    rot_rad = (math.radians(float(rot[0])), -math.radians(float(rot[2])), math.radians(float(rot[1])))

    pts = spec.get("curve_points") or spec.get("waypoints") or []
    if shape in {"tube", "nerve", "vessel"} and len(pts) >= 2:
        curve_data = bpy.data.curves.new(name=f"{pid}_curve", type="CURVE")
        curve_data.dimensions = "3D"
        curve_data.resolution_u = 16
        curve_data.bevel_depth = max(0.018, min(0.45, float(spec.get("radius", 0.06))))
        curve_data.bevel_resolution = 6
        curve_data.use_fill_caps = True
        spline = curve_data.splines.new("NURBS")
        spline.points.add(len(pts) - 1)
        for i, p in enumerate(pts):
            bp = to_blender(p)
            spline.points[i].co = (bp.x, bp.y, bp.z, 1.0)
        spline.use_endpoint_u = True
        obj = bpy.data.objects.new(pid, curve_data)
        bpy.context.collection.objects.link(obj)
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.convert(target="MESH")
        obj = bpy.context.active_object
    elif shape == "ring":
        bpy.ops.mesh.primitive_torus_add(
            major_radius=max(0.08, size.x * 0.42),
            minor_radius=max(0.02, min(size.x, size.z) * 0.14),
            major_segments=48,
            minor_segments=20,
            location=pos,
            rotation=rot_rad,
        )
        obj = bpy.context.active_object
    elif shape in {"disc", "lens"}:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=36, ring_count=20, radius=0.5, location=pos, rotation=rot_rad)
        obj = bpy.context.active_object
        assert obj is not None
        obj.scale = (size.x, size.y * 0.45, size.z)
        bpy.ops.object.transform_apply(scale=True)
    elif shape == "cone":
        bpy.ops.mesh.primitive_cone_add(vertices=36, radius1=0.5, depth=1.0, location=pos, rotation=rot_rad)
        obj = bpy.context.active_object
        assert obj is not None
        obj.scale = size
        bpy.ops.object.transform_apply(scale=True)
    else:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=40, ring_count=24, radius=0.5, location=pos, rotation=rot_rad)
        obj = bpy.context.active_object
        assert obj is not None
        obj.scale = size
        bpy.ops.object.transform_apply(scale=True)

    assert obj is not None
    obj.name = pid
    obj["partId"] = pid
    obj["partKind"] = str(spec.get("kind", "solid"))

    if spec.get("subsurf", True) and shape not in {"tube", "nerve", "vessel"}:
        sub = obj.modifiers.new(name="SmoothSubsurf", type="SUBSURF")
        sub.levels = 1
        sub.render_levels = 1
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=sub.name)

    if spec.get("hollow") or float(spec.get("wall_thickness", 0)) > 0:
        sol = obj.modifiers.new(name="ShellWall", type="SOLIDIFY")
        sol.thickness = float(spec.get("wall_thickness", 0.05) or 0.05)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=sol.name)

    if spec.get("cutaway"):
        _apply_cutaway(obj, pos, size)

    for poly in obj.data.polygons:
        poly.use_smooth = True

    mat = make_organic_material(pid, str(spec.get("color", "#e58c8a")), float(spec.get("opacity", 1.0)), str(spec.get("kind", "solid")))
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--blend", default="")
    args = ap.parse_args(argv)

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    for part in plan.get("parts", []):
        create_organic_part(part)

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        export_extras=True,
        export_animations=True,
        export_materials="EXPORT",
        export_yup=True,
        export_draco_mesh_compression_enable=False,
    )

    if args.blend:
        blend_path = Path(args.blend).resolve()
        blend_path.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path), compress=False, check_existing=False)

    return 0


if __name__ == "__main__":
    sys.exit(main())
