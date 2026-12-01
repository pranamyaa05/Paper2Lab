"""Image understanding, typed construction plan, and CPU-built, named 3D meshes."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import importlib.util
import json
import logging
import math
import os
import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..blender_engine import postprocess_with_blender
from ..core import expr
from ..core.config import settings
from ..core.gemini import GeminiClient
from ..scientific_assets.resolver import resolve_upload_to_repository
from ..scientific_assets.store import get_asset_store
from .cadkit import DOC as TOOLKIT_DOC
from .render import render_png
from .reasoning import MAX_SPEED, Report, _check_formula
from .sandbox import CodeError, run_code

log = logging.getLogger("paper2lab.reconstruction")

Number = Annotated[float, Field(ge=-8, le=8, allow_inf_nan=False)]
Dimension = Annotated[float, Field(ge=0.01, le=8, allow_inf_nan=False)]
Vector = tuple[Number, Number, Number]
Angle = Annotated[float, Field(ge=-360, le=360, allow_inf_nan=False)]
Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,39}$")]


MAX_ATTEMPTS = 3
REVIEW_ROUNDS = 1
REVIEW_SCHEMA = {"type": "object", "properties": {"accept": {"type": "boolean"}, "problems": {"type": "array", "items": {"type": "string"}}},
                 "required": ["accept", "problems"]}
REVIEW_PROMPT = ("The FIRST image is the textbook diagram. The SECOND image is a render of the 3D model built from your code: a front view "
                 "(the textbook's viewpoint) and a three-quarter view. Judge it as a strict science teacher. Is every labelled component of the "
                 "diagram present, in the right place and relative size, correctly connected, and does it look like the real object (not a blob "
                 "or a pile of boxes)? Is anything missing, floating, overlapping or in the wrong place? Reply accept=true ONLY if a student "
                 "would recognise the diagram. Otherwise accept=false and list concrete fixes (what to change in the code).")


class ReconstructionError(Exception):
    pass


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Identifier
    op: Literal["ellipsoid", "box", "cylinder", "tube", "union", "subtract", "intersect", "hull"]
    position: Vector = (0, 0, 0)
    size: tuple[Dimension, Dimension, Dimension] = (1, 1, 1)
    rotation: tuple[Angle, Angle, Angle] = (0, 0, 0)
    inputs: list[Identifier] = Field(default_factory=list, max_length=24)
    points: list[Vector] = Field(default_factory=list, max_length=16)
    radius: float = Field(default=0.1, ge=0.02, le=2, allow_inf_nan=False)

    @model_validator(mode="after")
    def operation_inputs(self):
        if self.op in {"union", "subtract", "intersect", "hull"} and len(self.inputs) < 2:
            raise ValueError("A solid operation needs at least two earlier nodes")
        if self.op == "tube" and len(self.points) < 2:
            raise ValueError("A tube needs at least two path points")
        return self


class SourceBox(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: float = Field(ge=0, le=1, allow_inf_nan=False)
    y: float = Field(ge=0, le=1, allow_inf_nan=False)
    width: float = Field(gt=0, le=1, allow_inf_nan=False)
    height: float = Field(gt=0, le=1, allow_inf_nan=False)

    def coordinates(self) -> list[float]:
        return [self.x, self.y, self.width, self.height]


Formula = Annotated[str, Field(max_length=160)]


class PartMotion(BaseModel):
    """How one named solid moves. Speed and amplitude are formulas over param ids and t (seconds)."""
    model_config = ConfigDict(extra="forbid")
    type: Literal["spin", "oscillate", "slide", "pulse", "flow"]
    axis: Literal["x", "y", "z"] = "z"
    pivot: Vector = (0, 0, 0)
    speed: Formula = "1"
    amplitude: Formula = "0.3"


class PlanParam(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,19}$")]
    label: str = Field(max_length=40)
    unit: str | None = Field(default=None, max_length=12)
    min: float = Field(allow_inf_nan=False)
    max: float = Field(allow_inf_nan=False)
    step: float = Field(default=0, allow_inf_nan=False)
    value: float = Field(default=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def sane_range(self):
        if self.min >= self.max:
            raise ValueError(f"Parameter {self.id} has an empty range")
        if self.step <= 0:
            self.step = (self.max - self.min) / 100
        self.value = min(self.max, max(self.min, self.value))
        return self


class PlanReadout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(max_length=40)
    formula: Formula
    unit: str | None = Field(default=None, max_length=12)


PartKind = Literal["solid", "glass", "liquid", "ray", "field"]


class ModelPart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Identifier
    name: str = Field(min_length=1, max_length=70)
    short: str = Field(max_length=100)
    narration: str = Field(max_length=500)
    bbox: SourceBox
    color: str = Field(pattern=r"^#[a-fA-F0-9]{6}$")
    kind: PartKind = "solid"
    attached_to: Identifier | None = Field(default=None, description="Optional moving parent part id (e.g. effort_hand attached_to lever_arm)")
    solid: Identifier | None = None
    opacity: float = Field(default=1.0, ge=0.1, le=1.0, allow_inf_nan=False)
    covers: str = Field(min_length=1, max_length=60, description="The inventory item this part models")
    waypoints: list[Vector] = Field(default_factory=list, max_length=24, description="Ordered 3D points along rays, fields or flow paths in build() coordinates")
    motion: PartMotion | None = None


class ConstructionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inventory: list[str] = Field(min_length=1, max_length=24, description="Every distinct object or labelled component visible in the diagram, including containers and liquids")
    title: str = Field(min_length=1, max_length=80)
    subject: Literal["biology", "physics", "chemistry"]
    concept: str = Field(max_length=150)
    summary: str = Field(max_length=300)
    intro: str = Field(max_length=500)
    inferred: list[str] = Field(max_length=8, description="Hidden shapes or depths supplied by scientific knowledge")
    parts: list[ModelPart] = Field(min_length=1, max_length=24)
    nodes: list[Node] = Field(default_factory=list, max_length=80)
    code: str | None = Field(default=None, max_length=12000, description="Python source defining build() that returns {part_id: solid}")
    params: list[PlanParam] = Field(default_factory=list, max_length=4)
    readouts: list[PlanReadout] = Field(default_factory=list, max_length=3)
    equations: list[str] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def references(self):
        if len({p.id for p in self.params}) != len(self.params):
            raise ValueError("Parameter IDs must be unique")
        if not self.nodes and not self.code:
            raise ValueError("The plan needs code defining build()")
        known: set[str] = set()
        for node in self.nodes:
            if node.id in known or any(ref not in known for ref in node.inputs):
                raise ValueError("Node IDs must be unique and inputs must refer to earlier nodes")
            known.add(node.id)
        covered = {part.covers.strip().lower() for part in self.parts}
        missing = [item for item in self.inventory if item.strip().lower() not in covered]
        if missing:
            raise ValueError(f"The diagram shows {', '.join(missing)} but no part models it. Add a part for every inventory item")
        ids = [part.id for part in self.parts]
        if len(ids) != len(set(ids)):
            raise ValueError("Part IDs must be unique")
        for part in self.parts:
            if self.code is None and part.solid not in known:
                raise ValueError(f"Missing output solid for {part.id}")
            x, y, w, h = part.bbox.coordinates()
            if x + w > 1.001 or y + h > 1.001:
                raise ValueError(f"Invalid source-image box for {part.id}")
        return self


PROMPT = """You are the design engine of Paper2Lab, which turns a school textbook diagram into an accurate, interactive 3D
teaching model. You build the model by WRITING PYTHON CODE against a geometry toolkit. Return a ConstructionPlan JSON
matching the schema, with the Python source in `code` (leave `nodes` empty and omit each part's `solid`).

WORK LIKE THIS
1. inventory: FIRST list EVERY distinct object, container, liquid, electrode, wire, meter, organ or labelled component
   you can see (for an electrochemical cell: both beakers, both solutions, both electrodes, the salt bridge, the wire, the
   meter and its needle). List each physical object ONCE. Give every inventory item its own entry in parts whose `covers`
   repeats that item's exact text. A plan that omits an item is rejected.
2. Understand the science: what the structure is, how it works, which parts touch or connect, what is hidden behind or
   inside. State each depth, back surface or hidden structure you supply from scientific knowledge in `inferred`.
3. Copy the arrangement of the picture: the left of the image is negative x, the top is positive y, nearer the viewer is
   +z. Separate objects (two beakers, two electrodes) must never share a position. Spread the layout across about 5 units
   of width. Keep the whole scene within x +/-2.5, y +/-1.8, z +/-1.5.
4. Model real 3D volumes, not flat extrusions: fronts, sides and backs. Containers are HOLLOW (use vessel) with the liquid
   as a separate solid (liquid). Organic bodies (a heart chamber, a leaf, a cell) are lofted or hulled from several
   ellipsoids, with scientifically plausible thickness and cavities. A cross-section diagram becomes a cutaway of a volumetric
   object. Repeated things (cells in a tissue, teeth, petals) are made with loops, array_polar or array_linear.
   Wires, vessels, bridges and stems are tubes whose ends touch the parts they connect. Never fill an opening with a solid.
5. Write build(): it returns a dict {part_id: solid} with EXACTLY one entry per part id in `parts`. A part may be a union of
   several shapes. Build helper values with plain Python variables, loops and np/math. Keep it under about 80 lines.
   Scientific correctness takes priority over decorative detail.

CODE RULES: no import statements, classes, lambdas, try/with, or names starting with an underscore. Everything below is
already defined. Code that breaks these rules, crashes, returns an empty solid, or returns the wrong part ids is sent back to
you with the error: fix it.

""" + TOOLKIT_DOC + """

PARTS: each part has id, name, short, narration (what it is and what it does, for a student), kind, opacity, attached_to, bbox {x,y,width,height}
as FRACTIONS 0..1 of the supplied image enclosing the depicted structure itself (not the printed text), color #RRGGBB, and
covers. Use summary and intro to explain this is a simplified teaching model with inferred depth.

BIOLOGICAL SYSTEM SCOPE (CRITICAL FOR NIH 3D ORGAN/SYSTEM MATCHING):
- When the diagram is biological, ALWAYS distinguish a full organ system / bilateral organ pair from an isolated single organ:
  * Both lungs + trachea/bronchi/larynx/alveoli -> set `title` to `"Human Respiratory System"` (NOT single `"Lung"`).
  * Both kidneys + renal arteries/veins (aorta/vena cava) + ureters/bladder -> set `title` to `"Human Excretory System"` or `"Bilateral Human Kidneys"` (vs single cross-section `"Single Kidney Anatomy"` only if one kidney split open is drawn).
  * Heart + full systemic/pulmonary vessels -> set `title` to `"Human Circulatory System"` (vs `"Human Heart"` for the isolated heart chamber/valve diagram).

MECHANICAL ATTACHMENT (`attached_to`):
- If a part rests ON TOP OF, HANGS FROM, or MOVES RIGIDLY WITH a moving arm, beam, rod, piston, or wheel (for example: on a lever, `effort_hand`, `load_block`, and force arrows sit directly on `lever_arm`; on a pendulum, `bob` hangs on `rod`), set `attached_to` to that moving parent part's `id`, and place the child TOUCHING that parent surface in `build()`. Then the child moves cleanly as one rigid body with the parent instead of floating detached!

SEMANTIC PART KINDS (`kind`) — CRITICAL FOR RENDERING & ANIMATION IN BLENDER/WEBGL:
- "solid": opaque apparatus, lenses/mirror frames, mounts, blocks, wheels, magnets, electrodes, organs, cell walls, stands, corks, metal samples, cotton/glass wool (opacity 1.0).
- "glass": transparent refractive optical components & glassware — convex/concave lenses, prisms, glass blocks, test tubes, boiling tubes, delivery tubes, troughs, beakers, flasks (opacity 0.25-0.45).
- "liquid": solutions, water, blood, cytoplasm inside containers/chambers (opacity 0.5-0.75).
- "ray": light beams, incident/refracted/reflected rays, laser paths, flame light, optical/sound wave propagation paths.
  For every "ray", build ONLY a very thin guide tube (radius 0.015-0.025) in build(), set opacity ~0.4, AND provide ordered
  3D `waypoints: [[x,y,z], ...]` in build() coordinates from source -> surface/bend -> focus/end so Blender & WebGL can render
  glowing beams and animate traveling photons along the exact path!
- "field": magnetic/electric field lines, current/electron/ion flow paths, steam/gas/bubble paths, force vectors, fluid streamlines.
  For every "field", build a thin guide tube (radius 0.015-0.025) with ordered `waypoints` and `motion` type "flow".

- For every connected lab apparatus (e.g. Steam on Metal: boiling tube, glass wool, metal sample, cork, delivery tube, trough, inverted test tube, clamp, retort stand, Bunsen burner, flame), keep ALL primary vessels, tubes, stoppers, contents and clamps COAXIAL on the z = 0 plane (`z = 0`), facing the front XY plane:
  * Horizontal boiling tube: ALWAYS use `test_tube(r, h, wall=0.05, axis='x', at=...)` (smooth rounded U-shaped dome closed on `-x`, open on `+x` into the tapered frustum cork `cylinder(r-0.01, 0.22, axis='x', r2=r+0.03)` — NEVER `axis='z'` and NEVER spherical cork!). Place `glass_wool` INSIDE the closed `-x` end and `metal_sample` INSIDE the middle section of the horizontal boiling tube.
  * Inverted gas-collection test tube over water: ALWAYS use `test_tube(r, h, wall=0.05, axis='-y', at=...)` so it has a **smooth rounded dome closed at the top** and an **open rim at the bottom** submerged in trough water, with the delivery `tube(...)` entering smoothly from cork -> trough water -> open bottom of the inverted test tube.
- NEVER merge the stationary Bunsen burner stand/base with its flame into one mesh! Keep `burner` / `bunsen_burner` (`kind: "solid"`, `motion: null`) completely static directly beneath the glass-wool end, and build `flame` (`flame(r=0.14, h=0.45, at=(burner_x, nozzle_top_y + 0.225, 0))`, `kind: "solid"`, `motion: {type: "pulse", axis: "y", pivot: [burner_x, nozzle_top_y, 0], speed: "...", amplitude: "0.3"}`) seated right ON TOP of the burner nozzle tip.

CONCEPT-DRIVEN PARAMETERS, EQUATIONS & MOTION (for ANY physics, optics, chemistry, or mechanism diagram):
- params: Derive sliders directly from the independent PHYSICAL QUANTITIES in the governing equations — NEVER just a dummy constant or arbitrary slider!
  For example:
  * DC Motor / Electromagnetism: include real variables such as `voltage` (V), `current` (A), `magnetic_field` (T), `turns` (or signed `polarity` / `direction` from `-1` to `1` defaulting to `1`, or signed `voltage`/`current` where negative reverses spin!) and drive rotor/coil `motion.speed` with the FULL physical formula (e.g. `direction * voltage * magnetic_field * 0.4` or `current * magnetic_field * turns * 0.05`) so changing ANY equation variable OR reversing polarity visibly changes speed and direction!
  * Lever / Torque: `effort_force` (N), `load_force` (N), `effort_arm` (m), `load_arm` (m).
  * Steam / Gas generation apparatus: `heat_level` or `burner_temp` (°C), `water_amount`, `reaction_rate`.
  * Pulley / Incline: `mass`, `angle`, `friction`.
- equations: Up to 3 governing equations in CLEAN PLAIN UNICODE TEXT (e.g. `Fₑ × Lₑ = Fₗ × Lₗ`, `MA = L_effort / L_load`, `3Fe + 4H₂O → Fe₃O₄ + 4H₂`). NEVER write raw LaTeX commands such as `\\times`, `\\frac{...}{...}`, or curly-brace subscripts like `L_{effort}`.
- On moving or flowing parts set `motion`:
  * Rotating wheels, coils, rotors, gears -> type "spin", pivot = axle center, axis = shaft axis.
  * Equilibrium / slider-controlled tilt or deflection (e.g., lever beam tilting under torque difference `effort_force * effort_arm - load_force * load_arm`) -> type "oscillate", pivot = fulcrum/pivot point, axis = "z", speed = "0", amplitude = "clamp((effort_force * effort_arm - load_force * load_arm) * 0.015, -0.35, 0.35)" (static deflection driven directly by parameters!).
  * Swinging pendulums, vibrating waves/reeds -> type "oscillate", pivot = suspension/fulcrum point, axis = "z", amplitude in radians, speed = angular frequency (e.g. "sqrt(9.81 / length)").
  * Pistons, blocks on slopes, sliding lenses -> type "slide", axis = motion axis, amplitude in plan units.
  * Beating heart, expanding lungs/vacuole, flame flicker -> type "pulse".
  * Light rays ("ray"), electric/magnetic field fluxes, gas bubbles, steam/fluid flow ("field") -> type "flow" with `waypoints` populated!
- Move ONLY the elements that really move or change. For chemistry/heating setups (e.g. Action of Steam on a Metal), animate ONLY the `flame` (`pulse`) and rising `bubbles` / `hydrogen_gas` / `steam` (`flow` with vertical/tube `waypoints` or upward `slide`); keep retort stands, clamps, corks, tubes, burners and troughs completely static.
- Formulas may use only param ids, t (seconds), numbers, + - * / ^, parentheses and the functions sin cos tan sqrt abs min max
  pow exp log floor sign clamp. Use real physical relationships. Never return code inside a formula.
- readouts: up to 3 live numbers (label, formula over param ids, unit — e.g. Mechanical Advantage `effort_arm / load_arm`, Required Effort `(load_force * load_arm) / effort_arm`).
If nothing moves or flows, leave motion empty while keeping relevant params, readouts and equations.
"""


def available() -> bool:
    return all(importlib.util.find_spec(module) is not None for module in ("cv2", "numpy", "manifold3d", "trimesh"))


def response_schema() -> dict[str, Any]:
    """Keep Google's constrained decoder small. Pydantic enforces all limits after generation."""
    raw = ConstructionPlan.model_json_schema()
    definitions = raw.get("$defs", {})

    def simplify(value):
        if isinstance(value, list):
            return [simplify(item) for item in value]
        if not isinstance(value, dict):
            return value
        if "$ref" in value:
            return simplify(definitions[value["$ref"].split("/")[-1]])
        if "prefixItems" in value:
            return {"type": "array", "items": {"type": "number"}}
        allowed = {"type", "properties", "items", "required", "enum", "additionalProperties"}
        return {key: ({name: simplify(spec) for name, spec in item.items()} if key == "properties" else simplify(item))
                for key, item in value.items() if key in allowed}

    return simplify(raw)


def prepare_image(image_b64: str) -> str:
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(base64.b64decode(image_b64, validate=True), np.uint8), cv2.IMREAD_COLOR)
    if image is None or image.size > 60_000_000:
        raise ReconstructionError("The uploaded file could not be decoded as a supported diagram image.")
    ratio = min(1, 1280 / max(image.shape[:2]))
    if ratio < 1:
        image = cv2.resize(image, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 94])
    if not ok:
        raise ReconstructionError("The diagram could not be prepared for analysis.")
    return base64.b64encode(encoded).decode()


def check_layout(plan: ConstructionPlan, by_part: dict[str, Any]) -> None:
    """Reject plans where duplicate solid parts pile identically on top of each other."""
    by_meta = {p.id: p for p in plan.parts}
    items = list(by_part.items())
    for i, (a_id, a) in enumerate(items):
        for b_id, b in items[i + 1:]:
            pa, pb = by_meta.get(a_id), by_meta.get(b_id)
            ka, kb = (pa.kind if pa else "solid"), (pb.kind if pb else "solid")
            # Optical rays, fields, glass vessels, liquids, and attached subassemblies naturally overlap/nest.
            if ka != "solid" or kb != "solid":
                continue
            if (pa and pa.attached_to == b_id) or (pb and pb.attached_to == a_id):
                continue
            smaller, larger = sorted((a.volume(), b.volume()))
            if smaller < 1e-6:
                continue
            overlap = (a ^ b).volume()
            # Nested/smaller internals inside apparatus are valid; only reject duplicate near-identical solids.
            if smaller / larger > 0.35 and overlap / smaller > 0.78:
                if overlap / smaller > 0.92:
                    raise ReconstructionError(
                        f"Parts {a_id} and {b_id} are the same object listed twice (they fill the same space). "
                        f"MERGE them: keep one inventory entry, one part and one node for it, and delete the other.")
                raise ReconstructionError(
                    f"Parts {a_id} and {b_id} occupy almost the same space. Give every shape its own position "
                    f"copied from the layout of the diagram, and keep separate objects apart.")


def _solids_from_code(plan: ConstructionPlan, manifold, np) -> dict[str, Any]:
    """Run the model's build() in the sandbox and turn its meshes back into checked solids, one per teaching part."""
    try:
        meshes = run_code(plan.code or "")
    except CodeError as exc:
        raise ReconstructionError(f"Your code was rejected: {exc}") from exc
    missing = [part.id for part in plan.parts if part.id not in meshes]
    if missing:
        raise ReconstructionError(f"build() must return a solid for every part id; missing {', '.join(missing)}. It returned: {', '.join(meshes) or 'nothing'}.")
    result: dict[str, Any] = {}
    for part in plan.parts:
        vertices, faces = meshes[part.id]
        if len(faces) == 0:
            raise ReconstructionError(f"Part {part.id} came out empty (a subtraction may have removed all of it).")
        solid = manifold.Manifold(manifold.Mesh(vert_properties=vertices.astype(np.float32), tri_verts=faces.astype(np.uint32)))
        if solid.status() != manifold.Error.NoError or solid.is_empty():
            raise ReconstructionError(f"Part {part.id} is not a valid closed solid.")
        result[part.id] = solid
    return result


def build_model(plan: ConstructionPlan) -> tuple[str, dict[str, Any]]:
    import manifold3d as manifold
    import numpy as np
    import trimesh

    solids: dict[str, Any] = {}
    scene = trimesh.Scene()
    triangles = 0
    for node in plan.nodes:
        if node.op == "ellipsoid":
            solid = manifold.Manifold.sphere(0.5, 32).scale(node.size)
        elif node.op == "box":
            solid = manifold.Manifold.cube(node.size, center=True)
        elif node.op == "cylinder":
            solid = manifold.Manifold.cylinder(node.size[2], node.size[0] / 2, circular_segments=32, center=True)
            solid = solid.scale((1, node.size[1] / node.size[0], 1))
        elif node.op == "tube":
            sections = []
            for a, b in zip(node.points, node.points[1:]):
                direction = np.array(b) - a
                length = np.linalg.norm(direction)
                if length < 0.01:
                    raise ReconstructionError(f"Tube {node.id} has coincident path points.")
                angles = (0, math.degrees(math.acos(float(direction[2] / length))), math.degrees(math.atan2(direction[1], direction[0])))
                section = manifold.Manifold.cylinder(float(length), node.radius, circular_segments=20).rotate(angles).translate(a)
                sections.append(section)
            sections.extend(manifold.Manifold.sphere(node.radius, 20).translate(p) for p in node.points)
            solid = manifold.Manifold.batch_boolean(sections, manifold.OpType.Add)
        else:
            inputs = [solids[ref] for ref in node.inputs]
            operation = {"union": manifold.OpType.Add, "hull": manifold.OpType.Add, "subtract": manifold.OpType.Subtract, "intersect": manifold.OpType.Intersect}[node.op]
            solid = manifold.Manifold.batch_boolean(inputs, operation)
            if node.op == "hull":
                solid = solid.hull()
        solid = solid.rotate(node.rotation).translate(node.position)
        if solid.status() != manifold.Error.NoError or solid.is_empty():
            raise ReconstructionError(f"Construction node {node.id} produced empty or invalid geometry.")
        if solid.num_tri() > 150_000:
            raise ReconstructionError("The construction exceeds the geometry budget.")
        solids[node.id] = solid

    if plan.code:
        by_part = _solids_from_code(plan, manifold, np)
    else:
        by_part = {part.id: solids[part.solid] for part in plan.parts}

    for part in plan.parts:
        solid = by_part[part.id]
        if solid.volume() < 1e-6:
            raise ReconstructionError(f"Part {part.id} has no solid volume.")
        mesh_data = solid.to_mesh()
        mesh = trimesh.Trimesh(vertices=mesh_data.vert_properties[:, :3], faces=mesh_data.tri_verts, process=False)
        triangles += len(mesh.faces)
        if triangles > 100_000:
            raise ReconstructionError("The model has too many triangles for this mobile trial.")
        if not mesh.is_watertight:
            raise ReconstructionError(f"Part {part.id} has an open boundary.")
        rgb = list(bytes.fromhex(part.color[1:]))
        eff_opacity = part.opacity
        if part.kind == "glass" or (
            not any(k in part.id.lower() for k in ("wool", "cork", "stopper", "stand", "clamp", "burner", "flame", "metal", "sample"))
            and any(k in part.id.lower() for k in ("tube", "beaker", "flask", "trough", "funnel", "lens", "prism"))
        ):
            eff_opacity = min(eff_opacity, 0.32)
        elif part.kind == "liquid":
            eff_opacity = min(eff_opacity, 0.62)
        elif part.kind == "ray":
            eff_opacity = min(eff_opacity, 0.45)
        mesh.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
            baseColorFactor=[*rgb, round(eff_opacity * 255)], metallicFactor=0, roughnessFactor=0.42,
            alphaMode="BLEND" if eff_opacity < 0.98 else "OPAQUE",
        ))
        scene.add_geometry(mesh, node_name=part.id, geom_name=part.id, metadata={"partId": part.id, "partKind": part.kind})
    check_layout(plan, by_part)
    bounds = scene.bounds
    size = bounds[1] - bounds[0]
    scale = min(5.2 / max(size[0], 0.01), 3.6 / max(size[1], 0.01), 3.4 / max(size[2], 0.01))
    transform = np.eye(4)
    transform[:3, :3] *= scale
    transform[:3, 3] = -(bounds[0] + bounds[1]) / 2 * scale
    scene.apply_transform(transform)
    parts_by_id = {part.id: part for part in plan.parts}

    def label_nodes(tree):
        for node in tree["nodes"]:
            if "mesh" in node and node.get("name") in parts_by_id:
                p = parts_by_id[node["name"]]
                extras = node.setdefault("extras", {})
                extras["partId"] = p.id
                extras["partKind"] = p.kind

    data = trimesh.exchange.gltf.export_glb(scene, include_normals=True, tree_postprocessor=label_nodes)
    if len(data) > 2_000_000:
        raise ReconstructionError("The generated model exceeds the download budget.")
    return "data:model/gltf-binary;base64," + base64.b64encode(data).decode(), {
        "bytes": len(data), "triangles": triangles, "parts": len(plan.parts), "watertight": True,
        "scale": float(scale), "offset": [float(v) for v in transform[:3, 3]],
    }


def prepare_motion(plan: ConstructionPlan, scale: float, offset: list[float]) -> tuple[dict[str, Any], Report]:
    """Validate every AI formula over the full slider range, then express pivots in final model space."""
    report = Report()
    params = [p.model_dump(exclude_none=True) for p in plan.params]
    moving: dict[str, Any] = {}
    for part in plan.parts:
        m = part.motion
        if m is None:
            continue
        speed = _check_formula(m.speed, params, f"the speed of {part.id}", report, MAX_SPEED)
        amp = _check_formula(m.amplitude, params, f"the amplitude of {part.id}", report)
        if speed is None:
            continue
        if amp is None:
            amp = "0.3"
        if m.type in {"slide", "flow"}:
            amp = f"({amp})*{scale:.6g}"  # plan units -> model units
        pivot = [round(float(c) * scale + o, 5) for c, o in zip(m.pivot, offset)]
        moving[part.id] = {"type": m.type, "axis": m.axis, "pivot": pivot, "speed": speed, "amplitude": amp}
    readouts = []
    for r in plan.readouts:
        f = _check_formula(r.formula, params, f"the readout {r.label!r}", report)
        if f is not None:
            readouts.append(r.model_dump(exclude_none=True) | {"formula": f})
    if moving and not plan.equations:
        report.warnings.append("no governing equations given; treat the motion as illustrative")
    return {"motions": moving, "params": params, "readouts": readouts}, report


def _build_static_manifold_fallback(raw: dict[str, Any]) -> tuple[ConstructionPlan, str, dict[str, Any]] | None:
    """If full CSG build() code fails, still produce valid separated static Manifold3D solids from the planned parts."""
    try:
        raw_parts = raw.get("parts") if isinstance(raw, dict) else None
        if not raw_parts or not isinstance(raw_parts, list):
            return None
        fallback_parts = []
        nodes = []
        seen_ids: set[str] = set()
        for idx, p in enumerate(raw_parts[:24]):
            if not isinstance(p, dict):
                continue
            pid = str(p.get("id") or f"part_{idx}").strip().lower()
            pid = re.sub(r"[^a-z0-9_]", "_", pid) or f"part_{idx}"
            if not pid[0].isalpha():
                pid = f"p_{pid}"
            if pid in seen_ids:
                pid = f"{pid}_{idx}"
            seen_ids.add(pid)
            bbox = p.get("bbox") if isinstance(p.get("bbox"), dict) else {"x": 0.1 + (idx % 4) * 0.2, "y": 0.2 + (idx // 4) * 0.2, "width": 0.15, "height": 0.15}
            bx = max(0.0, min(0.95, float(bbox.get("x", 0.1))))
            by = max(0.0, min(0.95, float(bbox.get("y", 0.1))))
            bw = max(0.04, min(1.0 - bx, float(bbox.get("width", 0.15))))
            bh = max(0.04, min(1.0 - by, float(bbox.get("height", 0.15))))
            cx = round((bx + bw / 2 - 0.5) * 4.6, 3)
            cy = round((0.5 - (by + bh / 2)) * 3.0, 3)
            cz = round(((idx % 3) - 1) * 0.28, 3)
            sx = round(max(0.22, bw * 4.2), 3)
            sy = round(max(0.20, bh * 2.7), 3)
            sz = round(0.45 if p.get("kind") != "ray" else 0.12, 3)
            nid = f"n_{pid}"
            op = "cylinder" if p.get("kind") in {"glass", "liquid"} or any(w in pid for w in ("tube", "flask", "beaker", "stand", "burner", "cork", "rod")) else "box"
            nodes.append({
                "id": nid,
                "op": op,
                "size": [sx, sy, sz],
                "position": [cx, cy, cz],
                "rotation": [0, 0, 0],
                "inputs": [],
                "points": [],
                "radius": 0.05,
            })
            color = str(p.get("color") or "#a9c6f7")
            if not re.fullmatch(r"^#[a-fA-F0-9]{6}$", color):
                color = "#a9c6f7"
            name = str(p.get("name") or pid.replace("_", " ").title())[:60]
            fallback_parts.append({
                "id": pid,
                "name": name,
                "short": str(p.get("short") or name)[:90],
                "narration": str(p.get("narration") or f"Static 3D component for {name}.")[:350],
                "bbox": {"x": bx, "y": by, "width": bw, "height": bh},
                "color": color,
                "kind": p.get("kind") if p.get("kind") in {"solid", "glass", "liquid", "ray", "field"} else "solid",
                "solid": nid,
                "opacity": float(p.get("opacity", 1.0)) if 0.1 <= float(p.get("opacity", 1.0)) <= 1.0 else 1.0,
                "covers": name,
            })
        if not fallback_parts:
            return None
        candidate = ConstructionPlan.model_validate({
            "inventory": [fp["covers"] for fp in fallback_parts],
            "title": str(raw.get("title") or "Scientific Apparatus")[:80],
            "subject": raw.get("subject") if raw.get("subject") in {"biology", "physics", "chemistry"} else "chemistry",
            "concept": str(raw.get("concept") or "3D component reconstruction")[:150],
            "summary": str(raw.get("summary") or "Static Manifold3D component layout extracted from the diagram.")[:300],
            "intro": str(raw.get("intro") or "Explore the labeled 3D components reconstructed from your diagram.")[:500],
            "inferred": [str(x) for x in (raw.get("inferred") or ["Static depth estimated from diagram layout"])[:8]],
            "parts": fallback_parts,
            "nodes": nodes,
            "code": None,
            "params": [],
            "readouts": [],
            "equations": [str(x) for x in (raw.get("equations") or [])[:3]],
        })
        glb, measurements = build_model(candidate)
        measurements["staticFallback"] = True
        return candidate, glb, measurements
    except Exception as exc:
        log.warning("Static Manifold fallback could not recover plan: %s", exc)
        return None


class ReconstructionAgent:
    def __init__(self, gemini: GeminiClient):
        self.gemini = gemini

    async def from_image(self, image_b64: str, enhance_with_blender: bool | None = None) -> dict[str, Any]:
        if not available():
            raise ReconstructionError("Install the backend geometry dependencies to enable full 3D construction.")
        image = await asyncio.to_thread(prepare_image, image_b64)
        plan = glb = measurements = meta = None
        best = None  # the latest plan that built cleanly, kept in case the review rounds run out
        last_raw: dict[str, Any] | None = None
        feedback = ""
        last_error = "unknown error"
        reviews_left = REVIEW_ROUNDS
        reviewed = False
        for attempt in range(MAX_ATTEMPTS + REVIEW_ROUNDS):
            parts = [{"text": PROMPT + feedback}, {"inline_data": {"mime_type": "image/jpeg", "data": image}}]
            raw, meta = await self.gemini.json(
                "reconstruct", {"v": 14, "image": image, "attempt": attempt, "feedback": feedback},
                parts, schema=response_schema(),
            )
            if isinstance(raw, dict) and raw.get("parts"):
                last_raw = raw
                if attempt == 0:
                    repo_match = await asyncio.to_thread(resolve_upload_to_repository, raw, get_asset_store())
                    if repo_match is not None:
                        log.info("Matched upload to open scientific repository asset: %s", repo_match.get("meta", {}).get("assetId"))
                        return repo_match
                    if os.getenv("PYTEST_CURRENT_TEST") is None:
                        from ..scientific_assets.shared_store import get_shared_store

                        concept_hit = await asyncio.to_thread(get_shared_store().lookup_concept, raw)
                        if concept_hit is not None:
                            log.info("Reused shared S3 simulation for concept %r", raw.get("title"))
                            return concept_hit
                    if str(raw.get("subject", "")).lower() == "biology" and os.getenv("PYTEST_CURRENT_TEST") is None:
                        try:
                            from .organic import OrganicGeneratorAgent

                            log.info("No NIH asset matched for biological diagram %r; routing to HuggingFace TRELLIS", raw.get("title"))
                            return await OrganicGeneratorAgent(self.gemini).generate(image, "trellis", raw)
                        except Exception as exc:
                            log.warning("Auto-TRELLIS step skipped (%s), falling back to CAD/organic builder", exc)
            try:
                plan = ConstructionPlan.model_validate(raw)
                glb, measurements = await asyncio.to_thread(build_model, plan)
            except ValidationError as exc:
                err = exc.errors(include_input=False)[0]
                last_error = f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}"
                plan = None
            except ReconstructionError as exc:
                last_error, plan = str(exc), None
            except Exception:
                last_error, plan = "the geometry builder crashed on this plan", None
            if plan is None:
                # Generation never falls back to a demo: tell Gemini exactly what failed and ask for a corrected plan.
                feedback = (f"\n\nYOUR PREVIOUS PLAN WAS REJECTED: {last_error}. Return a corrected, complete plan "
                            f"that fixes this. Previous plan: {json.dumps(raw)[:7000]}")
                continue
            best = (plan, glb, measurements, meta)
            if reviews_left <= 0:
                break
            # The model looks at a render of its own result next to the textbook diagram and accepts or corrects it.
            reviews_left -= 1
            try:
                png = await asyncio.to_thread(render_png, base64.b64decode(glb.split(",")[1]))
                verdict, _ = await self.gemini.json(
                    "reconstruct", {"v": 8, "review": attempt, "image": image, "plan": json.dumps(raw)[:3000]},
                    [{"text": REVIEW_PROMPT}, {"inline_data": {"mime_type": "image/jpeg", "data": image}},
                     {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(png).decode()}}],
                    schema=REVIEW_SCHEMA,
                )
            except Exception:
                reviewed = False  # a busy or failing review must never block a model that already built correctly
                break
            if verdict.get("accept") or not verdict.get("problems"):
                reviewed = True
                break
            feedback = ("\n\nA RENDER OF YOUR PREVIOUS MODEL WAS REVIEWED AND NEEDS CORRECTION: "
                        + "; ".join(str(x) for x in verdict["problems"])[:1500]
                        + f". Return an improved complete plan. Previous plan: {json.dumps(raw)[:7000]}")
            plan = None
        if plan is None and best is not None:
            plan, glb, measurements, meta = best  # the review asked for changes we could not complete: keep the last good model
        if plan is None and last_raw is not None:
            recovered = await asyncio.to_thread(_build_static_manifold_fallback, last_raw)
            if recovered is not None:
                plan, glb, measurements = recovered
                meta = meta or {}
        if plan is None:
            raise ReconstructionError(f"The 3D model could not be generated after {MAX_ATTEMPTS} attempts ({last_error}). Please try again.")
        scale, offset = measurements.pop("scale"), measurements.pop("offset")
        try:
            motion, motion_report = prepare_motion(plan, scale, offset)
        except Exception as exc:
            log.warning("Animation prep failed, returning static Manifold3D components: %s", exc)
            motion = {"motions": {}, "params": [], "readouts": []}
            motion_report = Report(warnings=[f"Interactive animation could not be compiled ({exc}); showing static 3D components."])

        out_parts = []
        for part in plan.parts:
            entry = {
                **part.model_dump(exclude={"solid", "bbox", "motion", "waypoints"}, exclude_none=True),
                "bbox": part.bbox.coordinates(),
            }
            if part.waypoints:
                entry["waypoints"] = [
                    [round(float(c) * scale + o, 5) for c, o in zip(wp, offset)]
                    for wp in part.waypoints
                ]
            if part.id in motion["motions"]:
                entry["motion"] = motion["motions"][part.id]
            out_parts.append(entry)

        builder_name = "manifold3d"
        use_blender = (
            enhance_with_blender
            if enhance_with_blender is not None
            else (settings.blender_executable.exists() and os.getenv("PYTEST_CURRENT_TEST") is None)
        )
        if use_blender:
            try:
                raw_bytes = base64.b64decode(glb.split(",")[1])
                stem = "recon_" + hashlib.sha256(image.encode("utf-8")).hexdigest()[:8]
                blender_meta = {
                    "title": plan.title,
                    "subject": plan.subject,
                    "parts": out_parts,
                    "params": motion["params"],
                }
                enhanced_bytes, blend_path = await asyncio.to_thread(
                    postprocess_with_blender,
                    raw_bytes,
                    blender_meta,
                    blender_exe=settings.blender_executable,
                    script_path=settings.blender_postprocess_script,
                    out_dir=settings.blender_output_dir,
                    stem=stem,
                )
                glb = "data:model/gltf-binary;base64," + base64.b64encode(enhanced_bytes).decode()
                measurements["bytes"] = len(enhanced_bytes)
                builder_name = "manifold3d+blender"
                if blend_path:
                    measurements["blenderBlend"] = f"/models/{stem}.blend"
                log.info("Blender post-processed Manifold3D GLB (%s): %d bytes", stem, len(enhanced_bytes))
            except Exception as e:
                log.warning("Blender post-processing skipped, keeping Manifold3D GLB: %s", e)

        return {
            "mode": "generic",
            "spec": {
                "template": "generic", **plan.model_dump(include={"title", "subject", "concept", "summary", "intro"}),
                "parts": out_parts,
                "params": motion["params"], "equations": plan.equations, "readouts": motion["readouts"], "model": glb,
            },
            "note": (
                "Built from Gemini's construction plan using Manifold3D and enhanced in Blender 5.3. Mesh checks passed. The scientific interpretation needs review."
                if builder_name == "manifold3d+blender"
                else "Built from Gemini's construction plan using Manifold3D. Mesh checks passed. The scientific interpretation needs review."
            ),
            "validation": {"ok": True, "warnings": [*plan.inferred, *motion_report.warnings], "repairs": motion_report.repairs, "scientificReview": "pending"},
            "meta": {**meta, "builder": builder_name, "reviewed": reviewed, **measurements},
            "construction": plan.model_dump(),
        }
