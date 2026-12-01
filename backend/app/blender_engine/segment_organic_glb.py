# -*- coding: utf-8 -*-
"""Segment a monolithic HuggingFace TRELLIS GLB into clickable anatomical parts in Blender 5.3.

Takes a raw textured TRELLIS GLB and a meta JSON containing normalized 2D bounding boxes
for each biological part identified on the source diagram, normalizes scale and origin,
partitions mesh faces across parts via projected centroid matching, preserves textures/PBR,
and exports a multi-part interactive GLB (+ optional .blend).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector


def _assign_part_index(u: float, v: float, depth_norm: float, parts: list[dict]) -> int:
    """Pick best matching part index for a polygon projected onto normalized (u, v) diagram space."""
    best_i = 0
    best_score = 1e9
    for i, part in enumerate(parts):
        bbox = part.get("bbox") or [0.25, 0.25, 0.5, 0.5]
        bx, by, bw, bh = float(bbox[0]), float(bbox[1]), max(0.04, float(bbox[2])), max(0.04, float(bbox[3]))
        cx = bx + bw * 0.5
        cy = by + bh * 0.5
        dx = (u - cx) / max(0.15, bw * 0.5)
        dy = (v - cy) / max(0.15, bh * 0.5)
        dist = dx * dx + dy * dy
        inside = bx <= u <= (bx + bw) and by <= v <= (by + bh)
        if inside:
            dist *= 0.35
        text = f"{part.get('id', '')} {part.get('name', '')}".lower()
        # Slightly bias smaller internal/central labels when faces lie near center vs outer shell
        if any(w in text for w in ("cornea", "iris", "pupil", "lens", "retina", "nucleus", "valve", "chamber", "pelvis", "bronch")):
            if bw * bh < 0.16 and inside:
                dist *= 0.6
        elif depth_norm > 0.72 and any(w in text for w in ("optic", "nerve", "stem", "spinal", "aorta", "vena")):
            dist *= 0.75
        if dist < best_score:
            best_score = dist
            best_i = i
    return best_i


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--meta", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--blend", default="")
    args = ap.parse_args(argv)

    meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))
    parts: list[dict] = meta.get("parts") or [{"id": "anatomy_model", "name": "Anatomy Model", "bbox": [0.1, 0.1, 0.8, 0.8]}]

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    bpy.ops.import_scene.gltf(filepath=str(Path(args.input).resolve()))

    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH"]
    if not mesh_objs:
        raise RuntimeError("No mesh objects found in TRELLIS GLB")

    # Apply object transforms and join into one clean mesh in world coordinates
    bpy.ops.object.select_all(action="DESELECT")
    for obj in mesh_objs:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = mesh_objs[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(mesh_objs) > 1:
        bpy.ops.object.join()

    merged = bpy.context.view_layer.objects.active
    assert merged is not None

    # Normalize center & scale to ~3.4 Blender units
    verts = [v.co for v in merged.data.vertices]
    if not verts:
        raise RuntimeError("TRELLIS mesh has zero vertices")
    xs = [v.x for v in verts]
    ys = [v.y for v in verts]
    zs = [v.z for v in verts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    span_x = max(1e-4, max_x - min_x)
    span_y = max(1e-4, max_y - min_y)
    span_z = max(1e-4, max_z - min_z)
    scale = 3.4 / max(span_x, span_y, span_z)
    cx = (min_x + max_x) * 0.5
    cy = (min_y + max_y) * 0.5
    cz = (min_z + max_z) * 0.5

    for v in merged.data.vertices:
        v.co = Vector(((v.co.x - cx) * scale, (v.co.y - cy) * scale, (v.co.z - cz) * scale))
    merged.data.update()

    # Recompute normalized bounds after centering
    verts = [v.co for v in merged.data.vertices]
    min_x = min(v.x for v in verts)
    max_x = max(v.x for v in verts)
    min_y = min(v.y for v in verts)
    max_y = max(v.y for v in verts)
    min_z = min(v.z for v in verts)
    max_z = max(v.z for v in verts)
    span_x = max(1e-4, max_x - min_x)
    span_y = max(1e-4, max_y - min_y)
    span_z = max(1e-4, max_z - min_z)

    # Ensure merged mesh has a material fallback if TRELLIS mesh was untextured
    if not merged.data.materials:
        mat = bpy.data.materials.new(name="TrellisOrganicDefault")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Roughness"].default_value = 0.42
        merged.data.materials.append(mat)

    if len(parts) == 1:
        pid = str(parts[0]["id"])
        merged.name = pid
        merged["partId"] = pid
        merged["partKind"] = "solid"
        for poly in merged.data.polygons:
            poly.use_smooth = True
    else:
        bm = bmesh.new()
        bm.from_mesh(merged.data)
        bm.faces.ensure_lookup_table()
        part_buckets: dict[int, list[int]] = {i: [] for i in range(len(parts))}
        for face in bm.faces:
            fc = face.calc_center_median()
            # Map Blender space -> diagram image UV: x left->right, z top->bottom
            u = max(0.0, min(1.0, (fc.x - min_x) / span_x))
            v = max(0.0, min(1.0, (max_z - fc.z) / span_z))
            depth_norm = max(0.0, min(1.0, (fc.y - min_y) / span_y))
            idx = _assign_part_index(u, v, depth_norm, parts)
            part_buckets[idx].append(face.index)
        bm.free()

        src_mesh = merged.data
        src_mats = list(src_mesh.materials)
        uv_layer = src_mesh.uv_layers.active.name if src_mesh.uv_layers.active else None

        created = 0
        for i, part in enumerate(parts):
            f_indices = part_buckets.get(i, [])
            if not f_indices:
                continue
            pid = str(part["id"])
            bm_sub = bmesh.new()
            bm_sub.from_mesh(src_mesh)
            bm_sub.faces.ensure_lookup_table()
            keep = set(f_indices)
            to_del = [f for f in bm_sub.faces if f.index not in keep]
            bmesh.ops.delete(bm_sub, geom=to_del, context="FACES")

            sub_mesh = bpy.data.meshes.new(name=f"{pid}_mesh")
            bm_sub.to_mesh(sub_mesh)
            bm_sub.free()
            for mat in src_mats:
                sub_mesh.materials.append(mat)
            if uv_layer and sub_mesh.uv_layers:
                sub_mesh.uv_layers[0].name = uv_layer
            for poly in sub_mesh.polygons:
                poly.use_smooth = True

            sub_obj = bpy.data.objects.new(pid, sub_mesh)
            sub_obj["partId"] = pid
            sub_obj["partKind"] = str(part.get("kind", "solid"))
            bpy.context.collection.objects.link(sub_obj)
            created += 1

        if created > 0:
            bpy.data.objects.remove(merged, do_unlink=True)
        else:
            pid = str(parts[0]["id"])
            merged.name = pid
            merged["partId"] = pid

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
