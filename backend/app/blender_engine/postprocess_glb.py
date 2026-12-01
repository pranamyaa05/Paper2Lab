# -*- coding: utf-8 -*-
"""Paper2Lab Blender Post-Processor for Manifold3D GLBs.

Imports a validated, multi-part Manifold3D GLB + part metadata JSON into Blender 5.3,
applies subject-aware PBR materials (glass, liquid, ray, field, solid), separates and
animates light rays / field lines / mechanical pivots with Blender Actions, preserves
glTF partId & semantic extras, and exports an enhanced GLB (plus optional .blend).

SECURITY: Accepts only data JSON (never AI-generated Python).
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


def to_yup(v: Vector) -> list[float]:
    """Convert Blender Z-up Vector to glTF Y-up [x, y, z]."""
    return [float(v.x), float(v.z), float(-v.y)]


def hex_to_rgb(color_hex: str) -> tuple[float, float, float]:
    h = (color_hex or "#a9c6f7").lstrip("#")
    if len(h) != 6:
        return (0.66, 0.78, 0.97)
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


def make_material(name: str, kind: str, color_hex: str, opacity: float):
    rgb = hex_to_rgb(color_hex)
    mat = bpy.data.materials.new(name=f"P2L_{kind}_{name}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if not bsdf:
        return mat

    alpha = max(0.1, min(1.0, float(opacity)))
    if kind == "glass":
        alpha = min(alpha, 0.32)
        bsdf.inputs["Base Color"].default_value = (*rgb, alpha)
        bsdf.inputs["Roughness"].default_value = 0.08
        bsdf.inputs["IOR"].default_value = 1.48
        bsdf.inputs["Transmission Weight"].default_value = 0.0
        bsdf.inputs["Alpha"].default_value = alpha
        mat.surface_render_method = "BLENDED"
    elif kind == "liquid":
        alpha = min(alpha, 0.72)
        bsdf.inputs["Base Color"].default_value = (*rgb, alpha)
        bsdf.inputs["Roughness"].default_value = 0.12
        bsdf.inputs["IOR"].default_value = 1.33
        bsdf.inputs["Transmission Weight"].default_value = 0.45
        bsdf.inputs["Alpha"].default_value = alpha
        mat.surface_render_method = "BLENDED"
    elif kind == "ray":
        alpha = min(alpha, 0.35)
        bsdf.inputs["Base Color"].default_value = (*rgb, alpha)
        bsdf.inputs["Roughness"].default_value = 0.2
        bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Emission Strength"].default_value = 2.6
        bsdf.inputs["Alpha"].default_value = alpha
        mat.surface_render_method = "BLENDED"
    elif kind == "field":
        alpha = min(alpha, 0.6)
        bsdf.inputs["Base Color"].default_value = (*rgb, alpha)
        bsdf.inputs["Roughness"].default_value = 0.25
        bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Emission Strength"].default_value = 1.2
        bsdf.inputs["Alpha"].default_value = alpha
        mat.surface_render_method = "BLENDED"
    elif kind == "photon":
        bsdf.inputs["Base Color"].default_value = (1.0, 0.98, 0.85, 1.0)
        bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Emission Strength"].default_value = 5.0
        bsdf.inputs["Roughness"].default_value = 0.1
        bsdf.inputs["Alpha"].default_value = 1.0
    else:
        bsdf.inputs["Base Color"].default_value = (*rgb, alpha)
        bsdf.inputs["Roughness"].default_value = 0.38
        bsdf.inputs["Metallic"].default_value = 0.12
        bsdf.inputs["Alpha"].default_value = alpha
        if alpha < 0.98:
            mat.surface_render_method = "BLENDED"

    return mat


def infer_path_from_mesh(obj) -> list[Vector]:
    """Fallback centerline endpoints in Blender space when waypoints are not supplied."""
    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs = [c.x for c in corners]
    ys = [c.y for c in corners]
    zs = [c.z for c in corners]
    spans = [max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)]
    axis = max(range(3), key=lambda i: spans[i])
    center = sum(corners, Vector((0, 0, 0))) / 8.0
    start = center.copy()
    end = center.copy()
    mins = [min(xs), min(ys), min(zs)]
    maxs = [max(xs), max(ys), max(zs)]
    start[axis] = mins[axis]
    end[axis] = maxs[axis]
    if (end - start).length < 0.05:
        return []
    return [start, end]


def sample_polyline(pts: list[Vector], t: float) -> Vector:
    if len(pts) == 1:
        return pts[0].copy()
    segs = [(pts[i + 1] - pts[i]).length for i in range(len(pts) - 1)]
    total = sum(segs)
    if total < 1e-6:
        return pts[0].copy()
    target = max(0.0, min(1.0, t)) * total
    acc = 0.0
    for i, length in enumerate(segs):
        if acc + length >= target or i == len(segs) - 1:
            local = (target - acc) / max(length, 1e-6)
            return pts[i].lerp(pts[i + 1], max(0.0, min(1.0, local)))
        acc += length
    return pts[-1].copy()


def create_photon_stream(part_id: str, kind: str, color_hex: str, path_pts: list[Vector], frames: int = 120):
    """Spawn glowing animated photon / pulse spheres moving along the ray or field path."""
    if len(path_pts) < 2:
        return
    radius = 0.032 if kind == "ray" else 0.026
    count = 3 if kind == "ray" else 2
    mat = make_material(f"{part_id}_pulse", "photon", color_hex, 1.0)

    for idx in range(count):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=radius)
        sphere = bpy.context.active_object
        sphere.name = f"p2l_photon_{part_id}_{idx}"
        sphere["partId"] = part_id
        sphere["partKind"] = "photon"
        sphere.data.materials.append(mat)
        for poly in sphere.data.polygons:
            poly.use_smooth = True

        offset = idx / count
        steps = 24
        for s in range(steps + 1):
            frame = 1 + round(s * (frames - 1) / steps)
            u = (s / steps + offset) % 1.0
            sphere.location = sample_polyline(path_pts, u)
            sphere.keyframe_insert(data_path="location", frame=frame)


def apply_motion_keyframes(obj, part_id: str, motion: dict, frames: int = 120):
    """Bake a cyclic Blender Action for spin/oscillate/slide/pulse while keeping part metadata."""
    mtype = motion.get("type")
    if mtype not in {"spin", "oscillate", "slide", "pulse"}:
        return
    axis_map = {"x": 0, "y": 2, "z": 1}  # Y-up -> Blender Z-up (Y<->Z)
    axis = motion.get("axis", "z")
    b_idx = axis_map.get(axis, 1)
    pivot_yup = motion.get("pivot") or [0.0, 0.0, 0.0]
    pivot_bl = to_blender(pivot_yup)

    # Parent under a pivot empty so rotation/oscillation orbits around the exact axle/fulcrum
    pivot_empty = bpy.data.objects.new(f"p2l_pivot_{part_id}", None)
    bpy.context.collection.objects.link(pivot_empty)
    pivot_empty.location = pivot_bl
    obj.parent = pivot_empty
    obj.matrix_parent_inverse = pivot_empty.matrix_world.inverted()

    if mtype == "spin":
        pivot_empty.rotation_mode = "XYZ"
        for f, ang in [(1, 0.0), (frames, math.tau)]:
            rot = [0.0, 0.0, 0.0]
            rot[b_idx] = -ang if axis == "z" else ang
            pivot_empty.rotation_euler = rot
            pivot_empty.keyframe_insert(data_path="rotation_euler", frame=f)
    elif mtype == "oscillate":
        pivot_empty.rotation_mode = "XYZ"
        amp = 0.45
        for f, mult in [(1, 0.0), (frames // 4, 1.0), (frames // 2, 0.0), (3 * frames // 4, -1.0), (frames, 0.0)]:
            rot = [0.0, 0.0, 0.0]
            rot[b_idx] = amp * mult
            pivot_empty.rotation_euler = rot
            pivot_empty.keyframe_insert(data_path="rotation_euler", frame=f)
    elif mtype == "slide":
        base = pivot_bl.copy()
        amp = 0.18
        for f, mult in [(1, 0.0), (frames // 4, 1.0), (frames // 2, 0.0), (3 * frames // 4, -1.0), (frames, 0.0)]:
            loc = base.copy()
            loc[b_idx] += amp * mult
            pivot_empty.location = loc
            pivot_empty.keyframe_insert(data_path="location", frame=f)
    elif mtype == "pulse":
        for f, sc in [(1, 1.0), (frames // 2, 1.12), (frames, 1.0)]:
            pivot_empty.scale = (sc, sc, sc)
            pivot_empty.keyframe_insert(data_path="scale", frame=f)


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--meta", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--blend", default="")
    args = ap.parse_args(argv)

    meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))
    parts_by_id = {p["id"]: p for p in meta.get("parts", [])}

    # Start clean
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    bpy.ops.import_scene.gltf(filepath=str(Path(args.input).resolve()))

    bpy.context.scene.frame_start = 1
    bpy.context.scene.frame_end = 120

    # Collect imported mesh objects
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    for obj in meshes:
        pid = obj.get("partId")
        if not pid:
            # Strip trailing Blender duplicate suffixes like .001
            base = obj.name.split(".")[0]
            pid = base if base in parts_by_id else next((k for k in parts_by_id if k in base), obj.name)

        spec = parts_by_id.get(pid)
        if not spec:
            continue

        kind = spec.get("kind", "solid")
        color = spec.get("color", "#a9c6f7")
        opacity = spec.get("opacity", 1.0)

        # Preserve partId & partKind in glTF extras
        obj["partId"] = pid
        obj["partKind"] = kind
        if spec.get("waypoints"):
            obj["waypoints"] = spec["waypoints"]

        # Apply smooth shading on curved/optical/organic components
        for poly in obj.data.polygons:
            poly.use_smooth = True

        # Replace with subject-aware Blender PBR material
        obj.data.materials.clear()
        obj.data.materials.append(make_material(pid, kind, color, opacity))

        # Rays & fields: animate photons/pulses along waypoints (or fallback bounding axis)
        if kind in {"ray", "field"}:
            raw_wps = spec.get("waypoints") or []
            if len(raw_wps) >= 2:
                pts = [to_blender(w) for w in raw_wps]
            else:
                pts = infer_path_from_mesh(obj)
            create_photon_stream(pid, kind, color, pts, frames=120)
        elif spec.get("motion"):
            apply_motion_keyframes(obj, pid, spec["motion"], frames=120)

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
