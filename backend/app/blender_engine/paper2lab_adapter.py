"""Bridge Paper2Lab's validated diagram-analysis payload to Blender Generator specs.

This module is deliberately independent of FastAPI, Gemini, and bpy. It accepts the
JSON returned by ``POST /api/v1/diagram/analyze`` (or its inner ``spec``), translates
the generic ``scene`` primitives into the controlled geometry vocabulary used by
``blender_generator.py``, and can optionally invoke Blender as a separate process.

No model-produced text is executed. Unsupported scene shapes fail with a useful
error instead of silently producing misleading geometry.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any


class AdapterError(ValueError):
    """The analysis cannot safely or faithfully be converted to a Blender spec."""


DOMAIN_MAP = {
    "physics": "physics",
    "chemistry": "chemistry",
    "biology": "biology",
    "math": "math",
    "other": "other",
}
SHAPE_MAP = {"box": "box", "sphere": "sphere", "cylinder": "cylinder", "cone": "cone"}
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
ID_RE = re.compile(r"[^a-z0-9_]+")


def _slug(value: Any, fallback: str) -> str:
    value = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    value = ID_RE.sub("", value).strip("_")[:64]
    if not value or not value[0].isalpha():
        value = fallback + ("_" + value if value else "")
    return value[:64]


def _vec3(value: Any, path: str, *, positive: bool = False) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise AdapterError(f"{path} must contain exactly 3 numbers")
    out = []
    for i, item in enumerate(value):
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise AdapterError(f"{path}[{i}] must be a number")
        n = float(item)
        if not (-100 <= n <= 100):
            raise AdapterError(f"{path}[{i}] must be within [-100, 100]")
        if positive and n <= 0:
            raise AdapterError(f"{path}[{i}] must be greater than zero")
        if positive and n < 0.0002:
            raise AdapterError(f"{path}[{i}] must be at least 0.0002 for Blender geometry")
        out.append(n)
    return out


def _material(color: Any, index: int) -> tuple[dict[str, Any], str]:
    if not isinstance(color, str) or not COLOR_RE.fullmatch(color):
        raise AdapterError(f"scene[{index}].color must be a #RRGGBB color")
    mid = "mat_" + color[1:].lower()
    return ({"id": mid, "name": "MAT_" + color[1:].upper(), "base_color": color,
             "metallic": 0.0, "roughness": 0.42}, mid)


def _geometry(shape: str, size: list[float], index: int) -> tuple[dict[str, Any], list[float]]:
    """Return builder geometry plus scale where needed (e.g. ellipsoid capsule)."""
    if shape == "box":
        return {"type": "box", "params": {"size": size}}, [1.0, 1.0, 1.0]
    if shape == "sphere":
        radius = max(size) / 2.0
        return {"type": "sphere", "params": {"radius": radius}}, [size[0] / max(size), size[1] / max(size), size[2] / max(size)]
    if shape == "cylinder":
        axis_i = max(range(3), key=lambda i: size[i])
        transverse = [i for i in range(3) if i != axis_i]
        radius = max(size[i] for i in transverse) / 2.0
        scale = [1.0, 1.0, 1.0]
        scale[axis_i] = 1.0
        for i in transverse:
            scale[i] = size[i] / (2.0 * radius)
        axis = "XYZ"[axis_i]
        return {"type": "cylinder", "params": {"radius": radius,
                                                     "length": size[axis_i], "axis": axis}}, scale
    if shape == "cone":
        axis_i = max(range(3), key=lambda i: size[i])
        transverse = [i for i in range(3) if i != axis_i]
        radius = max(size[i] for i in transverse) / 2.0
        scale = [1.0, 1.0, 1.0]
        for i in transverse:
            scale[i] = size[i] / (2.0 * radius)
        axis = "XYZ"[axis_i]
        return {"type": "cone", "params": {"radius_bottom": radius,
                                               "radius_top": 0.0, "length": size[axis_i], "axis": axis}}, scale
    if shape == "capsule":
        # Approximate with a smoothly shaded ellipsoid using the generator's sphere builder.
        radius = max(size) / 2.0
        return {"type": "sphere", "params": {"radius": radius}}, [size[0] / max(size), size[1] / max(size), size[2] / max(size)]
    raise AdapterError(f"scene[{index}].shape '{shape}' is not supported by the Blender generator")


def to_blender_spec(analysis: dict[str, Any]) -> dict[str, Any]:
    """Convert a validated analyze response to generator schema 1.0.

    Generic Gemini scenes are supported. Template responses need a template-specific
    geometry authoring step and are rejected explicitly until such mappings exist.
    """
    if not isinstance(analysis, dict):
        raise AdapterError("analysis must be a JSON object")
    if "validation" in analysis and not (analysis.get("validation") or {}).get("ok", False):
        raise AdapterError("analysis did not pass Paper2Lab validation")
    source = analysis.get("spec", analysis)
    if not isinstance(source, dict):
        raise AdapterError("analysis.spec must be a JSON object")
    if source.get("template") != "generic":
        raise AdapterError("only generic scene specs can be converted; add a builder mapping for this template")
    scene = source.get("scene")
    if not isinstance(scene, list) or not scene:
        raise AdapterError("generic spec has no scene components")
    if len(scene) > 30:
        raise AdapterError("generic scene exceeds the 30 component limit")

    title = str(source.get("title") or source.get("concept") or "Diagram Simulation")[:120]
    concept_id = _slug(source.get("concept") or title, "simulation")
    mats: dict[str, dict[str, Any]] = {}
    components = []
    ids: set[str] = set()
    for i, part in enumerate(scene):
        if not isinstance(part, dict):
            raise AdapterError(f"scene[{i}] must be an object")
        shape = part.get("shape")
        if shape not in SHAPE_MAP and shape != "capsule":
            raise AdapterError(f"scene[{i}].shape '{shape}' is unsupported")
        pid = _slug(part.get("id"), f"part_{i + 1}")
        if pid in ids:
            pid = f"{pid}_{i + 1}"
        ids.add(pid)
        position = _vec3(part.get("position", [0, 0, 0]), f"scene[{i}].position")
        size = _vec3(part.get("size", [1, 1, 1]), f"scene[{i}].size", positive=True)
        rotation = _vec3(part.get("rotation", [0, 0, 0]), f"scene[{i}].rotation")
        geometry, scale = _geometry(shape, size, i)
        material, material_id = _material(part.get("color", "#8FB8DE"), i)
        mats.setdefault(material_id, material)
        part_name = str(part.get("part") or part.get("id") or f"Part {i + 1}")
        components.append({
            "id": pid,
            "name": "Obj_" + pid[:59],
            "type": _slug(part.get("part") or part_name, "component"),
            "role": "dynamic" if part.get("motion") else "stationary",
            "description": str(part.get("id") or part_name)[:400],
            "geometry": geometry,
            "material": material_id,
            "collection": "diagram",
            "position": position,
            "rotation_deg": rotation,
            "scale": scale,
            "tags": [],
            "metadata": {"source_shape": shape, "source_motion": part.get("motion")},
        })

    return {
        "schema_version": "1.0",
        "concept": {
            "id": concept_id,
            "title": title,
            "domain": DOMAIN_MAP.get(str(source.get("subject", "other")).lower(), "other"),
            "summary": str(source.get("summary") or source.get("concept") or "")[:1000],
            "learning_objectives": [],
            "source": {"kind": "diagram_analysis"},
            "metadata": {"paper2lab_template": "generic", "confidence": source.get("confidence")},
        },
        "settings": {"animation": {"fps": 30}},
        "collections": [{"id": "diagram", "name": "DiagramSimulation"}],
        "materials": list(mats.values()),
        "components": components,
        "labels": {"enabled": False, "items": []},
        "animations": [],
        "metadata": {"source": "Paper2Lab /diagram/analyze", "adapter_version": "0.1.0",
                     "params": source.get("params", []), "equations": source.get("equations", [])},
    }


def write_blender_spec(analysis: dict[str, Any], path: str | Path) -> Path:
    """Convert and persist a generator spec. Parent directory is created if needed."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = to_blender_spec(analysis)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return target


def generate_glb(analysis: dict[str, Any], *, blender_exe: str | Path,
                 generator_script: str | Path, outdir: str | Path,
                 name: str = "diagram_simulation", timeout: int = 180) -> subprocess.CompletedProcess[str]:
    """Run the existing Blender generator headlessly and return its process result."""
    safe_name = _slug(name, "diagram_simulation")
    output = Path(outdir)
    output.mkdir(parents=True, exist_ok=True)
    spec_path = output / (safe_name + "_spec.json")
    write_blender_spec(analysis, spec_path)
    return subprocess.run(
        [str(blender_exe), "-b", "--factory-startup", "--python-exit-code", "1",
         "--python", str(Path(generator_script)), "--", "--spec", str(spec_path),
         "--outdir", str(output), "--name", safe_name],
        check=True, capture_output=True, text=True, timeout=timeout,
    )
