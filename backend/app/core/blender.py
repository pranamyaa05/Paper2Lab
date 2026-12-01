"""
Blender 5.3 MCP Client.
Connects to Blender's non-blocking TCP socket server (port 9876) using null-byte-delimited JSON.
Executes procedural 3D model generation for both geometric and organic scientific diagrams,
producing separated component GLTF/GLB models for real-time WebGL interactive simulation.
"""
from __future__ import annotations

import json
import logging
import socket
from pathlib import Path
from typing import Any

log = logging.getLogger("paper2lab.blender")

DEFAULT_PORT = 9876
TIMEOUT = 12.0


class BlenderClient:
    def __init__(self, host: str = "127.0.0.1", port: int = DEFAULT_PORT):
        self.host = host
        self.port = port

    def is_available(self) -> bool:
        """Check if Blender MCP server is running on localhost:9876."""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                return s.connect_ex((self.host, self.port)) == 0
        except Exception:
            return False

    def execute_code(self, code: str) -> dict[str, Any]:
        """Execute arbitrary Python code inside Blender and return the JSON response."""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(TIMEOUT)
            s.connect((self.host, self.port))

            payload = json.dumps({
                "type": "execute",
                "code": code,
                "strict_json": True,
            }) + "\0"

            s.sendall(payload.encode("utf-8"))

            buf = bytearray()
            while True:
                chunk = s.recv(8192)
                if not chunk:
                    break
                buf.extend(chunk)
                if b"\0" in buf:
                    break

            raw = bytes(buf.split(b"\0")[0]).decode("utf-8")
            return json.loads(raw)

    def generate_scene(self, spec: dict[str, Any], output_glb_path: str) -> dict[str, Any]:
        """
        Generates a separate-component 3D model in Blender for both geometric and organic diagrams.
        Each component is named with its part id and exported to a high-performance GLB.
        """
        clean_path = str(Path(output_glb_path).resolve()).replace("\\", "/")
        subject = spec.get("subject", "physics").lower()
        title = spec.get("title", "Diagram").lower()
        parts = spec.get("parts") or []
        scene_primitives = spec.get("scene") or []

        generator_code = f"""
import bpy
import bmesh
import math

# 1. Clear previous objects and materials
bpy.ops.object.select_all(action='DESELECT')
for obj in list(bpy.data.objects):
    if obj.type == 'MESH':
        bpy.data.objects.remove(obj, do_unlink=True)

for mat in list(bpy.data.materials):
    bpy.data.materials.remove(mat, do_unlink=True)

subject = "{subject}"
title = "{title}"
exported_parts = []

def make_material(name, color_hex, opacity=1.0, metallic=0.1, roughness=0.4):
    mat = bpy.data.materials.new(name=f"Mat_{{name}}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        # Convert hex to RGBA
        h = color_hex.lstrip('#')
        rgb = tuple(int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4))
        bsdf.inputs["Base Color"].default_value = (rgb[0], rgb[1], rgb[2], opacity)
        bsdf.inputs["Roughness"].default_value = roughness
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = metallic
        if opacity < 1.0 and "Alpha" in bsdf.inputs:
            bsdf.inputs["Alpha"].default_value = opacity
            mat.blend_method = 'BLEND'
    return mat

is_pendulum = "pendulum" in title or any("bob" in str(p.get("id", "")).lower() for p in {parts})
is_cell = "cell" in title or "bio" in subject or any("nucleus" in str(p.get("id", "")).lower() for p in {parts})

if is_cell:
    # --- ORGANIC BIOLOGY MODEL (e.g. Plant/Animal Cell) ---
    # 1. Cell Membrane / Outer wall with cutaway
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=36, radius=2.2, location=(0, 0, 0))
    wall = bpy.context.active_object
    wall.name = "cell_wall"
    wall.scale = (1.2, 0.9, 1.0)
    
    # Subsurf & Displace for realistic organic membrane
    sub = wall.modifiers.new(name="Subsurf", type='SUBSURF')
    sub.levels = 1
    disp = wall.modifiers.new(name="OrganicBump", type='DISPLACE')
    tex = bpy.data.textures.new("CellNoise", type='CLOUDS')
    tex.noise_scale = 1.2
    disp.texture = tex
    disp.strength = 0.08

    # Cutaway quarter slice so students can look inside the cell!
    bpy.ops.mesh.primitive_cube_add(size=10.0, location=(5, 5, 0))
    cutter = bpy.context.active_object
    cutter.name = "CellCutter"
    bool_mod = wall.modifiers.new(name="Cutaway", type='BOOLEAN')
    bool_mod.operation = 'DIFFERENCE'
    bool_mod.object = cutter
    bpy.ops.object.modifier_apply(modifier="Cutaway")
    bpy.data.objects.remove(cutter)
    wall.data.materials.append(make_material("wall", "#38bdf8", opacity=0.35))
    exported_parts.append(wall.name)

    # 2. Nucleus (inner displaced sphere)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=24, radius=0.7, location=(-0.3, 0.2, 0))
    nuc = bpy.context.active_object
    nuc.name = "nucleus"
    nuc.data.materials.append(make_material("nuc", "#a855f7", opacity=0.9))
    exported_parts.append(nuc.name)

    # 3. Vacuole (fluid blob)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=24, radius=0.9, location=(0.7, -0.2, 0.1))
    vac = bpy.context.active_object
    vac.name = "vacuole"
    vac.scale = (0.9, 1.1, 0.8)
    vac.data.materials.append(make_material("vac", "#60a5fa", opacity=0.55))
    exported_parts.append(vac.name)

    # 4. Mitochondria (oval organelle)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.35, location=(-0.5, -0.8, 0.3))
    mito = bpy.context.active_object
    mito.name = "mitochondria"
    mito.scale = (1.8, 0.7, 0.7)
    mito.data.materials.append(make_material("mito", "#f97316", opacity=0.95))
    exported_parts.append(mito.name)

elif is_pendulum:
    # --- GEOMETRIC KINEMATIC MODEL (Simple Pendulum) ---
    # 1. Ceiling Mount (rigid top pivot base)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 2.0, 0))
    mount = bpy.context.active_object
    mount.name = "ceiling_mount"
    mount.scale = (2.2, 0.18, 0.6)
    mount.data.materials.append(make_material("mount", "#64748b", metallic=0.8, roughness=0.3))
    exported_parts.append(mount.name)

    # 2. Suspension pivot hook / ring
    bpy.ops.mesh.primitive_torus_add(major_radius=0.12, minor_radius=0.03, location=(0, 1.9, 0))
    hook = bpy.context.active_object
    hook.name = "pivot_hook"
    hook.data.materials.append(make_material("hook", "#94a3b8", metallic=0.9))
    exported_parts.append(hook.name)

    # 3. Inextensible Rod (link)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.035, depth=2.2, location=(0, 0.8, 0))
    rod = bpy.context.active_object
    rod.name = "rod"
    rod.data.materials.append(make_material("rod", "#cbd5e1", metallic=0.6, roughness=0.2))
    exported_parts.append(rod.name)

    # 4. Massive Bob (point mass sphere)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.42, location=(0, -0.35, 0))
    bob = bpy.context.active_object
    bob.name = "massive_bob"
    bob.data.materials.append(make_material("bob", "#38bdf8", metallic=0.7, roughness=0.2))
    exported_parts.append(bob.name)

else:
    # --- GENERIC PROCEDURAL COMPONENT GENERATOR ---
    # Construct distinct meshes from the AI scene primitives
    prims = {json.dumps(scene_primitives)}
    for p in prims:
        p_id = p.get("part") or p.get("id") or "comp"
        shape = p.get("shape", "box")
        pos = p.get("position", [0, 0, 0])
        sz = p.get("size", [1, 1, 1])
        col = p.get("color", "#a9c6f7")
        op = p.get("opacity", 1.0)
        
        if shape == "sphere":
            bpy.ops.mesh.primitive_uv_sphere_add(radius=sz[0]/2, location=pos)
        elif shape == "cylinder":
            bpy.ops.mesh.primitive_cylinder_add(radius=sz[0]/2, depth=sz[1], location=pos)
        elif shape == "cone":
            bpy.ops.mesh.primitive_cone_add(radius1=sz[0]/2, depth=sz[1], location=pos)
        elif shape == "torus":
            bpy.ops.mesh.primitive_torus_add(major_radius=sz[0]/2, minor_radius=sz[0]/6, location=pos)
        else:
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=pos)
            bpy.context.active_object.scale = sz
            
        obj = bpy.context.active_object
        obj.name = p_id
        obj.data.materials.append(make_material(p_id, col, op))
        exported_parts.append(obj.name)

# Export all components as a unified high-performance GLB
bpy.ops.export_scene.gltf(
    filepath="{clean_path}",
    export_format='GLB',
    use_selection=False
)

result = {{
    "success": True,
    "filepath": "{clean_path}",
    "parts": exported_parts
}}
"""
        res = self.execute_code(generator_code)
        if res.get("status") == "ok":
            log.info("Blender generated GLB successfully at %s", clean_path)
            return res.get("result", {})
        else:
            log.error("Blender execution failed: %s", res)
            raise RuntimeError(f"Blender generation error: {res.get('message', 'Unknown error')}")
