"""Prompt and contract for richer, subject-aware diagram understanding.

Gemini should describe what is visible and how parts relate; it must return data,
never Blender Python. The app's existing Gemini client can use ``build_prompt()``
and validate the returned object with ``validate_analysis()`` before building.
"""
from __future__ import annotations

import math
import re
from typing import Any

SCHEMA_VERSION = "p2l-semantic-1"
MAX_COMPONENTS = 80
MAX_RELATIONS = 200
_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def build_prompt() -> str:
    return f"""Analyze this educational diagram and return one JSON object only. Do not return code.
Produce a structured, evidence-grounded 3D build plan for a rotatable interactive lesson.
Schema:
{{"schema_version":"{SCHEMA_VERSION}","subject":"biology|physics|chemistry|math|other",
"title":"...","summary":"...","coordinate_system":"right-handed Z-up, centered, units are lesson units",
"components":[{{"id":"snake_case_id","name":"visible scientific name","kind":"organ|cell_part|vessel|molecule|atom|bond|mechanism|body|label_target|other",
"geometry":{{"type":"ellipsoid|box|sphere|cylinder|cone|tube","size":[x,y,z],"radius":0.1,"path":[[x,y,z],...] }},
"position":[x,y,z],"rotation_deg":[x,y,z],"color":"#RRGGBB","parent_id":null,
"confidence":0.0,"evidence":"label, shape, arrow, or diagram convention","inferred":false,
"description":"..."}}],
"relations":[{{"source":"component_id","target":"component_id","type":"contains|connected_to|attached_to|flows_to|bonded_to|acts_on|moves_with|adjacent_to",
"direction":"forward|reverse|none","confidence":0.0,"evidence":"..."}}],
"parameters":[{{"id":"snake_case","label":"...","unit":"...","min":0,"max":1,"step":0.1,"value":0.5}}],
"behaviors":[{{"id":"snake_case","type":"rotation|oscillation|flow|pulse|reaction|translation","targets":["component_id"],
"driver":"safe formula over declared parameter ids and t, or empty","description":"..."}}],
"uncertainties":["..."],"overall_confidence":0.0}}

Rules:
- Include only parts that are visible or strongly implied by the diagram; mark inferred=true when inferred.
- Keep distinct selectable anatomy/parts/molecules as distinct components, with stable unique ids.
- Use simple geometry only when appropriate. Use ellipsoids for rounded organs/cells and tube paths for vessels, axons, fibers, pipes, or bonds that visibly curve. A tube path is 2..128 centerline points in 3D; radius is its radius. Coordinates fit a 6 x 4 x 3 region around the origin.
- For chemistry, represent each atom and each bond separately; identify element/bond order in description. Do not invent bonds that violate the depicted molecular structure.
- For physics, represent rigid parts separately and encode force/motion relations; do not infer numerical physical properties unless shown or a well-known constant.
- For biology, preserve visible anatomical connectivity and direction. Do not claim hidden internal structure is known from a 2D view.
- Use labels and arrows as evidence for relations and direction. Do not infer animation formulas from artwork alone.
- Return at most {MAX_COMPONENTS} components and {MAX_RELATIONS} relations. Use finite numeric coordinates, positive sizes/radii, valid #RRGGBB colors, and confidence in [0,1]. Put missing/ambiguous information in uncertainties.
- Return valid JSON only. No markdown, Python, scripts, or executable expressions outside the behavior.driver string."""


def validate_analysis(data: Any) -> dict[str, Any]:
    """Validate structural safety before handing an analysis to a geometry builder."""
    errors: list[str] = []
    if not isinstance(data, dict):
        raise ValueError("analysis must be a JSON object")
    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append("unsupported or missing schema_version")
    if data.get("subject") not in {"biology", "physics", "chemistry", "math", "other"}:
        errors.append("subject must be biology, physics, chemistry, math, or other")
    if not isinstance(data.get("title"), str) or not data["title"].strip() or len(data["title"]) > 120:
        errors.append("title must be a non-empty string of at most 120 characters")
    components = data.get("components")
    if not isinstance(components, list) or not 1 <= len(components) <= MAX_COMPONENTS:
        errors.append(f"components must contain 1..{MAX_COMPONENTS} items")
        components = []
    ids: set[str] = set()
    for i, c in enumerate(components):
        p = f"components[{i}]"
        if not isinstance(c, dict):
            errors.append(p + " must be an object"); continue
        cid = c.get("id")
        if not isinstance(cid, str) or not _ID.fullmatch(cid):
            errors.append(p + ".id must be snake_case")
        elif cid in ids:
            errors.append(p + ".id must be unique")
        else:
            ids.add(cid)
        if not isinstance(c.get("name"), str) or not c["name"].strip():
            errors.append(p + ".name is required")
        if c.get("kind") not in {"organ", "cell_part", "vessel", "molecule", "atom", "bond", "mechanism", "body", "label_target", "other"}:
            errors.append(p + ".kind is unsupported")
        if not isinstance(c.get("geometry"), dict):
            errors.append(p + ".geometry must be an object")
        if not _vec(c.get("position"), 3) or not _vec(c.get("rotation_deg", [0, 0, 0]), 3):
            errors.append(p + " requires finite position and rotation_deg vec3 values")
        color = c.get("color")
        if not isinstance(color, str) or not _HEX.fullmatch(color):
            errors.append(p + ".color must be #RRGGBB")
        conf = c.get("confidence")
        if not _unit(conf):
            errors.append(p + ".confidence must be between 0 and 1")

    relations = data.get("relations", [])
    if not isinstance(relations, list) or len(relations) > MAX_RELATIONS:
        errors.append(f"relations must be a list of at most {MAX_RELATIONS}")
        relations = []
    for i, rel in enumerate(relations):
        if not isinstance(rel, dict):
            errors.append(f"relations[{i}] must be an object"); continue
        if rel.get("source") not in ids or rel.get("target") not in ids:
            errors.append(f"relations[{i}] references an unknown component")
        if rel.get("type") not in {"contains", "connected_to", "attached_to", "flows_to", "bonded_to", "acts_on", "moves_with", "adjacent_to"}:
            errors.append(f"relations[{i}].type is unsupported")
        if rel.get("direction", "none") not in {"forward", "reverse", "none"}:
            errors.append(f"relations[{i}].direction is unsupported")
        if not _unit(rel.get("confidence")):
            errors.append(f"relations[{i}].confidence must be between 0 and 1")

    for list_key in ("parameters", "behaviors", "uncertainties"):
        if not isinstance(data.get(list_key, []), list):
            errors.append(list_key + " must be a list")
        elif len(data.get(list_key, [])) > 80:
            errors.append(list_key + " must contain at most 80 entries")
    if not _unit(data.get("overall_confidence")):
        errors.append("overall_confidence must be between 0 and 1")
    if errors:
        raise ValueError("Invalid diagram analysis: " + "; ".join(errors))
    return data


def _unit(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value <= 1


def _vec(value: Any, length: int) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == length and all(
        isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n) and -100 <= n <= 100
        for n in value
    )
