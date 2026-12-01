"""Build separable Blender generator specs from validated semantic vision output."""
from __future__ import annotations

import re
import json
import subprocess
from typing import Any
from pathlib import Path

try:
    from .vision_contract import validate_analysis
except ImportError:  # direct import when run from Blender's --python script path
    from vision_contract import validate_analysis


class BuildError(ValueError):
    pass


def _slug(value: str, fallback: str) -> str:
    s = re.sub(r"[^a-z0-9_]+", "_", str(value).lower()).strip("_")[:58]
    if not s or not s[0].isalpha():
        s = fallback + "_" + s
    return s[:64]


def _geometry(g: dict[str, Any], cid: str) -> tuple[dict[str, Any], list[float]]:
    kind = g.get("type")
    size = g.get("size", [1.0, 1.0, 1.0])
    if not isinstance(size, list) or len(size) != 3 or any(not isinstance(v, (int, float)) or isinstance(v, bool) or not 0.0002 <= v <= 100 for v in size):
        raise BuildError(f"{cid}.geometry.size must be three values in [0.0002, 100]")
    size = [float(v) for v in size]
    if kind == "ellipsoid":
        radius = max(size) / 2
        return {"type": "sphere", "params": {"radius": radius}}, [v / max(size) for v in size]
    if kind == "sphere":
        radius = max(size) / 2
        return {"type": "sphere", "params": {"radius": radius}}, [v / max(size) for v in size]
    if kind == "box":
        return {"type": "box", "params": {"size": size}}, [1.0, 1.0, 1.0]
    if kind == "cylinder":
        axis_i = max(range(3), key=lambda i: size[i])
        cross = [i for i in range(3) if i != axis_i]
        radius = max(size[i] for i in cross) / 2
        scale = [1.0, 1.0, 1.0]
        for i in cross:
            scale[i] = size[i] / (2 * radius)
        return {"type": "cylinder", "params": {"radius": radius, "length": size[axis_i], "axis": "XYZ"[axis_i]}}, scale
    if kind == "cone":
        axis_i = max(range(3), key=lambda i: size[i])
        cross = [i for i in range(3) if i != axis_i]
        radius = max(size[i] for i in cross) / 2
        scale = [1.0, 1.0, 1.0]
        for i in cross:
            scale[i] = size[i] / (2 * radius)
        return {"type": "cone", "params": {"radius_bottom": radius, "radius_top": 0.0,
                                                 "length": size[axis_i], "axis": "XYZ"[axis_i]}}, scale
    if kind == "tube":
        path = g.get("path")
        radius = g.get("radius")
        if not isinstance(path, list) or not 2 <= len(path) <= 128:
            raise BuildError(f"{cid}.geometry.path must contain 2..128 centerline points")
        if isinstance(radius, bool) or not isinstance(radius, (int, float)) or not 0.0001 <= radius <= 10:
            raise BuildError(f"{cid}.geometry.radius must be in [0.0001, 10]")
        return {"type": "swept_tube", "params": {"path": path, "radius": float(radius), "sides": 16, "cap": True}}, [1.0, 1.0, 1.0]
    raise BuildError(f"{cid}: unsupported geometry type '{kind}'")


def to_blender_spec(analysis: dict[str, Any]) -> dict[str, Any]:
    """Convert semantic image analysis to a Blender spec with separate selectable parts."""
    a = validate_analysis(analysis)
    colors: dict[str, dict[str, Any]] = {}
    components = []
    names: set[str] = set()
    for c in a["components"]:
        cid = c["id"]
        geometry, scale = _geometry(c["geometry"], cid)
        color = c["color"].upper()
        material_id = "mat_" + color[1:].lower()
        colors.setdefault(material_id, {"id": material_id, "name": "MAT_" + color[1:],
                                         "base_color": color, "metallic": 0.0, "roughness": 0.38})
        name = "Obj_" + _slug(cid, "part")[:59]
        base, suffix = name, 2
        while name in names:
            name = f"{base[:58]}_{suffix}"
            suffix += 1
        names.add(name)
        components.append({
            "id": cid,
            "name": name,
            "type": _slug(c["kind"], "component"),
            "role": "dynamic" if any(cid in b.get("targets", []) for b in a.get("behaviors", [])) else "stationary",
            "description": str(c.get("description", c["name"]))[:400],
            "geometry": geometry,
            "material": material_id,
            "collection": "anatomy",
            "position": c["position"],
            "rotation_deg": c.get("rotation_deg", [0, 0, 0]),
            "scale": scale,
            "tags": [],
            "metadata": {"semantic_kind": c["kind"], "display_name": c["name"],
                         "confidence": c["confidence"], "inferred": c.get("inferred", False),
                         "evidence": c.get("evidence", ""), "parent_id": c.get("parent_id")},
        })

    label_items = []
    for c in a["components"][:60]:
        p = c["position"]
        label_items.append({"id": "label_" + c["id"][:58], "text": c["name"], "target": c["id"],
                            "position": [p[0], p[1] + 0.25, p[2]], "target_point": p, "align": "CENTER"})

    domain = a["subject"] if a["subject"] in {"physics", "biology", "chemistry", "math"} else "other"
    return {
        "schema_version": "1.0",
        "concept": {"id": _slug(a["title"], "lesson"), "title": a["title"][:120], "domain": domain,
                    "summary": str(a.get("summary", ""))[:1000], "learning_objectives": [],
                    "source": {"kind": "diagram_analysis"},
                    "metadata": {"overall_confidence": a["overall_confidence"], "uncertainties": a.get("uncertainties", [])}},
        "settings": {"animation": {"fps": 30}},
        "collections": [{"id": "anatomy", "name": "SemanticModel"}, {"id": "labels", "name": "Labels", "parent": "anatomy"}],
        "materials": list(colors.values()),
        "components": components,
        "labels": {"enabled": True, "mesh": True, "text_size": 0.08, "line_radius": 0.002,
                   "items": label_items},
        "animations": [],
        "metadata": {"analysis_schema": a["schema_version"], "relations": a.get("relations", []),
                     "parameters": a.get("parameters", []), "behaviors": a.get("behaviors", []),
                     "coordinate_system": a.get("coordinate_system")},
    }


def generate_demo_asset(analysis: dict[str, Any], *, blender_exe: str | Path,
                        generator_script: str | Path, outdir: str | Path,
                        job_id: str, timeout: int = 240) -> dict[str, Any]:
    """Generate a local demo .blend/.glb/manifest from semantic diagram analysis.

    Suitable for a local app backend. It does not require hosting or Blender MCP;
    Blender runs in background mode and the caller can serve the resulting GLB URL.
    """
    safe_id = _slug(job_id, "demo_job")
    output = Path(outdir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    stem = ("demo_" + safe_id)[:63]
    spec_path = output / (stem + "_spec.json")
    spec = to_blender_spec(analysis)
    temp_path = spec_path.with_suffix(".json.tmp")
    temp_path.write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
    temp_path.replace(spec_path)
    cmd = [str(blender_exe), "-b", "--factory-startup", "--python-exit-code", "1",
           "--python", str(Path(generator_script).resolve()), "--", "--spec", str(spec_path),
           "--outdir", str(output), "--name", stem]
    completed = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=timeout)
    return {
        "job_id": safe_id,
        "spec_path": str(spec_path),
        "blend_path": str(output / (stem + ".blend")),
        "glb_path": str(output / (stem + ".glb")),
        "manifest_path": str(output / (stem + "_manifest.json")),
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }
