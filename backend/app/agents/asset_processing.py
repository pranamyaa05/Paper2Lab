"""Optional trusted Blender pass over an already validated scientific GLB."""
import json
import os
import struct
import subprocess
import tempfile
from pathlib import Path

from ..core.config import settings
from ..core.generation_trace import record

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "refine_glb.py"


def read_glb(data):
    if struct.unpack_from("<4sII", data) != (b"glTF", 2, len(data)):
        raise ValueError("Invalid GLB header")
    length, kind = struct.unpack_from("<II", data, 12)
    if kind != 0x4E4F534A or 20 + length > len(data):
        raise ValueError("Invalid GLB JSON chunk")
    return json.loads(data[20:20 + length]), data[20 + length:]


def write_glb(document, binary):
    chunk = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode()
    chunk += b" " * (-len(chunk) % 4)
    return struct.pack("<4sIIII", b"glTF", 2, 20 + len(chunk) + len(binary), len(chunk), 0x4E4F534A) + chunk + binary


def component_nodes(document):
    result = {}
    for node in document["nodes"]:
        if "mesh" in node:
            id = node.get("extras", {}).get("partId")
            if not isinstance(id, str) or id in result:
                raise ValueError("Refinement removed or duplicated a component ID")
            result[id] = node
    return result


def scene_bounds(data):
    import io

    import numpy as np
    import trimesh

    scene = trimesh.load_scene(io.BytesIO(data), file_type="glb")
    result = {}
    for node in scene.graph.nodes_geometry:
        transform, geometry = scene.graph[node]
        vertices = trimesh.transform_points(scene.geometry[geometry].vertices, transform)
        result[node] = np.array([vertices.min(axis=0), vertices.max(axis=0)])
    return result


def refine_glb(data, recipe, blender_path):
    """Retain the validated source if the optional refinement changes its scientific geometry."""
    import numpy as np

    if not blender_path:
        return data, {}
    try:
        with tempfile.TemporaryDirectory(prefix="p2l-blender-") as directory:
            work = Path(directory)
            original, result, instructions = (work / name for name in ("source.glb", "refined.glb", "recipe.json"))
            original.write_bytes(data)
            instructions.write_text(json.dumps(recipe, allow_nan=False), encoding="utf-8")
            record("blender_started", engine="blender")
            process = subprocess.run(
                [blender_path, "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "7",
                 "--python", str(SCRIPT), "--", str(original), str(result), str(instructions)],
                timeout=18, capture_output=True, encoding="utf-8", errors="replace", cwd=work,
                env={key: os.environ[key] for key in ("SystemRoot", "PATH", "TEMP", "TMP", "HOME", "USERPROFILE") if key in os.environ},
            )
            if process.returncode or not result.is_file() or result.stat().st_size > settings.scene_glb_byte_budget:
                raise ValueError(f"Blender export failed its exit or size check (exit {process.returncode})")
            refined = result.read_bytes()
        source, _ = read_glb(data)
        output, binary = read_glb(refined)
        if any("uri" in item for item in [*output.get("buffers", []), *output.get("images", [])]):
            raise ValueError("Blender export contains external resources")
        before, after = component_nodes(source), component_nodes(output)
        if before.keys() != after.keys():
            raise ValueError("Blender export changed the component inventory")
        expected, actual = scene_bounds(data), scene_bounds(refined)
        for id, node in after.items():
            if not np.allclose(expected[before[id]["name"]], actual[node["name"]], rtol=0, atol=.002):
                raise ValueError(f"Blender export changed the resting bounds of {id}")
            label = node["extras"].get("labelPosition")
            if not isinstance(label, list) or len(label) != 3 or not all(isinstance(x, (int, float)) and np.isfinite(x) for x in label):
                raise ValueError("Blender export lost a component label anchor")
            node["extras"] = {**before[id]["extras"], "labelPosition": label}
        if recipe["motions"] and not output.get("animations"):
            raise ValueError("Blender export lost authored motion clips")
        refined = write_glb(output, binary)
        if len(refined) > settings.scene_glb_byte_budget:
            raise ValueError("Preserved component metadata exceeded the GLB budget")
        version = next((line.strip() for line in process.stdout.splitlines() if line.startswith("Blender ")), None)
        record("blender_exported", engine="blender", version=version, bytes=len(refined), parts=len(after),
               animations=len(output.get("animations", [])))
        return refined, {"assetRefinement": "blender", "assetAnimations": len(output.get("animations", []))}
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, KeyError, IndexError, struct.error) as exc:
        record("blender_refinement_failed", category=type(exc).__name__, message=str(exc) if isinstance(exc, ValueError) else None)
        return data, {"assetRefinement": "base_glb"}
