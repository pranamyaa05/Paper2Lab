"""Build local component solids and enforce the interpreted spatial relationships."""
from __future__ import annotations

import asyncio
import ast
import copy
import importlib.util
import json
import math
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..core.efficiency import CallResult
from ..core.config import settings
from ..core.generation_trace import record, stage
from . import cadkit
from .component_library import catalog, family, fit_component, match_component, use_asset
from .sandbox import CodeError, CodeTimeout, run_code

ID = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")]
Coord = Annotated[float, Field(ge=-8, le=8, allow_inf_nan=False)]
Point = tuple[Coord, Coord, Coord]
Size = Annotated[float, Field(ge=.02, le=5, allow_inf_nan=False)]
Angle = Annotated[float, Field(ge=-360, le=360, allow_inf_nan=False)]
Builder = Literal["cad", "tube", "panel", "disc", "sphere", "open_vessel", "liquid", "shell"]
CAD_VERSION = 3


class SpatialAssemblyError(ValueError):
    def __init__(self, message: str, component_id: str | None = None):
        super().__init__(message)
        self.component_id = component_id


class Anchor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: ID
    point: Point


FACES = {"left": (0, -1), "right": (0, 1), "bottom": (1, -1), "top": (1, 1), "back": (2, -1), "front": (2, 1)}


class GeometryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: ID
    kind: str = Field(min_length=1, max_length=70)
    builder: Builder = "cad"
    size: tuple[Size, Size, Size] | None = None
    rotation: tuple[Angle, Angle, Angle] = (0, 0, 0)
    features: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(default_factory=list)
    anchors: list[Anchor] = Field(default_factory=list)
    cavity: bool = False
    cavity_bounds: tuple[Point, Point] | None = None
    outline: Literal["rectangular", "round", "irregular"] | None = None
    independent_reason: str | None = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def unique_anchors(self):
        if len({anchor.id for anchor in self.anchors}) != len(self.anchors):
            raise ValueError("Attachment anchors must have unique IDs")
        if self.builder == "tube" and len(self.anchors) != 2:
            raise ValueError("A tube needs two named endpoint anchors")
        if self.cavity_bounds:
            low, high = self.cavity_bounds
            if not self.cavity or any(a >= b for a, b in zip(low, high)):
                raise ValueError("Cavity bounds must enclose a positive empty region in a component marked as a cavity")
            if self.size and any(max(abs(a), abs(b)) > size / 2 + .001 for a, b, size in zip(low, high, self.size)):
                raise ValueError("Cavity bounds extend outside the local body dimensions")
        return self


class Relation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["attach", "connect", "align", "support", "contain", "insert", "intersect", "orient", "position"]
    source: ID
    target: ID
    anchor: ID | None = None
    target_anchor: ID | None = None
    offset: Point = (0, 0, 0)
    axis: Literal["x", "y", "z"] | None = None

    @model_validator(mode="after")
    def relation_inputs(self):
        if self.source == self.target:
            raise ValueError("A relationship must connect different components")
        if self.kind in {"attach", "connect"} and (not self.anchor or not self.target_anchor or any(self.offset)):
            raise ValueError("A connection needs two named anchors at the same point")
        if self.kind in {"align", "orient"} and not self.axis:
            raise ValueError("Alignment and orientation require a local axis")
        return self


class ComponentLayout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    components: list[GeometryRequest] = Field(min_length=1)
    relations: list[Relation] = Field(default_factory=list)

    def verify_inventory(self, part_ids: set[str]):
        entries = {component.id: {a.id for a in component.anchors} for component in self.components}
        if entries.keys() != part_ids or len(entries) != len(self.components):
            missing = sorted(part_ids - entries.keys())
            raise ValueError(f"Geometry entries must match the component inventory. Missing: {', '.join(missing) or 'none'}")
        for link in self.relations:
            if (link.source not in entries or link.target not in entries
                    or link.anchor and link.anchor not in entries[link.source]
                    or link.target_anchor and link.target_anchor not in entries[link.target]):
                raise ValueError(f"Relationship {link.source} → {link.target} refers to an unknown part or anchor")

    @model_validator(mode="before")
    @classmethod
    def supply_named_faces(cls, data):
        """A relation can reference a canonical face of a component with explicit dimensions."""
        if not isinstance(data, dict) or not isinstance(data.get("components"), list) or not isinstance(data.get("relations", []), list):
            return data
        relations = data.get("relations", [])
        entries = [({**item, "anchors": list(item.get("anchors", []))}
                    if isinstance(item, dict) and isinstance(item.get("anchors", []), list) else item) for item in data["components"]]
        components = {item["id"]: item for item in entries if isinstance(item, dict) and isinstance(item.get("id"), str)
                      and isinstance(item.get("anchors"), list)}
        for relation in relations:
            if not isinstance(relation, dict):
                continue
            for body_key, anchor_key in (("source", "anchor"), ("target", "target_anchor")):
                name, id = relation.get(anchor_key), relation.get(body_key)
                if not isinstance(name, str) or name not in FACES or not isinstance(id, str) or id not in components:
                    continue
                component = components[id]
                size = component.get("size")
                if not isinstance(size, (list, tuple)) or len(size) != 3 or any(type(value) not in (int, float) for value in size):
                    continue
                if any(isinstance(anchor, dict) and anchor.get("id") == name for anchor in component["anchors"]):
                    continue
                axis, sign = FACES[name]
                point = [0., 0., 0.]
                point[axis] = sign * size[axis] / 2
                component["anchors"].append({"id": name, "point": point})
                record("schematic_face_anchor", component=id, anchor=name)
        for id, component in components.items():
            if component.get("builder") != "tube" or len(component["anchors"]) >= 2:
                continue
            refs = set()
            for relation in relations:
                if isinstance(relation, dict) and relation.get("kind") in {"attach", "connect"}:
                    for body, anchor in (("source", "anchor"), ("target", "target_anchor")):
                        if relation.get(body) == id:
                            value = relation.get(anchor)
                            refs.add(value if isinstance(value, str) else None)
            provided = {anchor["id"] for anchor in component["anchors"] if isinstance(anchor, dict) and isinstance(anchor.get("id"), str)}
            size = component.get("size")
            known_size = isinstance(size, (list, tuple)) and len(size) == 3 and all(
                type(value) in (int, float) and value > 0 for value in size
            )
            axis = max(range(3), key=size.__getitem__) if known_size else 0
            features = component.get("features") or []
            kind = component.get("kind") or ""
            bent = component.get("outline") == "irregular" or re.search(
                r"\b(?:bent|curve[ds]?|circular|loop|ring|coil|junction|branch\w*)\b", f"{kind} {features}", re.I
            )
            faces = [(name, sign) for name, (direction, sign) in FACES.items() if direction == axis]
            endpoints = faces if (refs | provided) & {name for name, _ in faces} else [("start", -1), ("end", 1)]
            if (known_size and not bent and size[axis] >= 2.5 * max(value for index, value in enumerate(size) if index != axis)
                    and refs | provided <= {name for name, _ in endpoints}):
                for name, sign in endpoints:
                    if name in provided:
                        continue
                    point = [0., 0., 0.]
                    point[axis] = sign * size[axis] / 2
                    component["anchors"].append({"id": name, "point": point})
                record("schematic_tube_endpoints", component=id, axis="xyz"[axis])
            elif refs <= provided:
                # A closed or curved shape without termination relationships belongs to component CAD.
                component["builder"] = "cad"
                record("schematic_tube_requires_profile", component=id)
        return {**data, "components": entries}

    def unplaced_groups(self):
        """Find the spatially separate groups without an explanation for their separation."""
        edges = {part.id: set() for part in self.components}
        for link in self.relations:
            edges[link.source].add(link.target)
            edges[link.target].add(link.source)
        groups = []
        available = set(edges)
        for part in self.components:
            if part.id not in available:
                continue
            group = {part.id}
            pending = [part.id]
            for node in pending:
                for neighbor in edges[node] - group:
                    group.add(neighbor)
                    pending.append(neighbor)
            available -= group
            groups.append(group)
        if len(groups) < 2:
            return []
        main = max(groups, key=len)
        independent = {part.id for part in self.components if part.independent_reason}
        return [sorted(group) for group in groups if group is not main and not group & independent]

    def verify_apparatus(self):
        if groups := self.unplaced_groups():
            raise ValueError(f"Missing placement relationship for {', '.join(groups[0])}. Describe its physical attachment or intentional gap.")


LAYOUT_INSTRUCTIONS = """
For unfamiliar apparatus prefer a layout instead of whole-scene Python. Layout has components and relations.
Use one components entry per existing part ID. Set kind to the real component type, size to schematic [width,height,depth]
in a scene roughly 5 units across, rotation to local Euler degrees XYZ, and features to recognizable physical subcomponents
needed by CAD. Part bounding boxes supply relative front-view placement. Local geometry is centered on the component.
Describe the outline as rectangular, round or irregular whenever visible. Use panel for rectangular surfaces, disc for
round flat surfaces, tube for simple open paths with two endpoints. Use cad for closed loops, branching paths,
or bends that need more geometry than two anchors,
sphere for genuinely spherical parts, shell for an elliptical hollow boundary, open_vessel for an upright open
round vessel, liquid for the cylindrical fill of a vessel. A surrounding biological boundary is never an upright vessel.
Set cavity=true when contents must fit inside an empty cavity without intersecting the physical walls. Give cavity_bounds
as two local XYZ corners only when the entire stated region is clear. Coordinates are relative to the component's center
and must lie within +/-size/2. Use null for an unknown interior profile. With outline=round, a supplied cavity is elliptical in XZ.
Keep walls and contents as separate part IDs. Put cosmetic color or surface appearance in material fields.
Use cad for unfamiliar or complex shapes, including non-cylindrical apparatus and recognizable anatomical structures.
Name standard apparatus explicitly, such as resistor, test tube or beaker, so a compatible local asset can supply its solid.
Use a recognizable scientific type (such as a specific organelle or instrument), and list essential features or occurrences.
Use independent_reason on a separate part only when the diagram shows that it is deliberately unconnected.
For a clamp holding an object from the side use two matching contact anchors, not a base support. Represent a visible
air gap with a relative position. Do not invent structural contact to make a scene look connected.
An anchor has an id and a point in component-local coordinates, in the same units as size. Tubes must define start/end.
For every visible physical connection give a relation from source/anchor to target/target_anchor using stable IDs.
Use attach or connect for exact coincidence. Name both anchors, using top/bottom/left/right for centered face contacts.
For support, source rests on target. Use contain only for completely enclosed parts. For a body that extends through
the mouth of an upright vessel but protrudes outside it, use insert with that body as source and the vessel as target.
Use intersect separately for intentional contact with contents. Use position for a
relative offset in world units, orient for parallel local axes, or align for a shared centerline (x, y or z).
Do not encode labels as solids. Do not duplicate geometry in Python/nodes when providing layout. For formula-driven
motion with world pivots, continue to use the existing explicit CAD/node plan.
"""

PROCEDURAL_NAMES = {
    "panel": r"\b(panel|plate|plank|board|surface|interface|sheet|table|screen|mirror|beam|block|slab)\b",
    "disc": r"\b(disc|disk|plate|cover|lid|wheel|washer)\b",
    "sphere": r"\b(ball|sphere|bob|bead|droplet)\b",
    "open_vessel": r"\b(beaker|cup|jar|cylinder|vial|test tube|straight.walled vessel)\b",
    "liquid": r"\b(water|liquid|filtrate|solution|fluid|sample)\b",
    "tube": r"\b(tube|pipe|rod|ray|wire|line|rope|string|lead|connector|beam|hose)\b",
    "shell": r"\b(shell|spherical wall|membrane|boundary)\b",
}


def resolve_builders(layout: ComponentLayout, parts):
    """Use stock shapes only for component names that describe their geometry."""
    names = {part.id: part.name for part in parts}
    resolved = []
    for component in layout.components:
        name = names[component.id]
        geometry = PROCEDURAL_NAMES.get(component.builder)
        if component.builder == "panel" and component.outline == "round" and not component.features:
            component = component.model_copy(update={"builder": "disc"})
            record("procedural_profile_selected", component=component.id, method="disc")
        elif geometry and (component.outline == "irregular" or not re.search(geometry, name, re.I) or (
                component.features and component.builder != "liquid")):
            old = component.builder
            component = component.model_copy(update={"builder": "cad", "kind": name,
                                                       "cavity": component.cavity or old == "open_vessel"})
            record("procedural_shape_rejected", component=component.id, kind=name, proposed=old)
        resolved.append(component)
    return layout.model_copy(update={"components": resolved})


def dimensions(component, part):
    if component.size:
        return component.size
    width, height = part.bbox.width * 5, part.bbox.height * 5
    return max(.04, width), max(.04, height), max(.04, min(1, max(width, height) * .55))


def compare_proportions(layout, parts, aspect):
    """Put estimated dimensions and footprint centers in the same projected coordinate frame."""
    boxes = {part.id: part.bbox for part in parts}
    labels = {part.id: part.name for part in parts}
    estimated = []
    for component in layout.components:
        box = boxes[component.id]
        width = max(.035, 5 * box.width)
        height = max(.035, 5 * box.height / aspect)
        role = component_role(component)
        standard = catalog().get(family(labels[component.id]), {})
        thin_axis = min(range(2), key=(width, height).__getitem__)
        depth = width if role in ("vessel", "contents") and width < height * 3 else min(1., max(width, height) * .55)
        if component.builder == "panel" and min(width, height) < .22 * max(width, height):
            depth = min(1.4, max(width, height) * .42) if thin_axis == 1 else min(.28, width)
        if not component.size and not any(component.rotation):
            asset = catalog().get(match_component(labels[component.id], component.kind, component.features), {})
            if "schematicDepthRatio" in asset:
                depth = width * asset["schematicDepthRatio"]
            if "schematicHeightLimit" in asset:
                height = min(height, width * asset["schematicHeightLimit"])
        if component.size:
            if standard.get("schematicHeightLimit") and not any(component.rotation) and not component.cavity_bounds:
                given_width, given_height, given_depth = component.size
                thickness = min(given_height, max(.02, given_width * standard["schematicHeightLimit"]))
                if thickness < given_height:
                    component = component.model_copy(update={"size": (given_width, thickness, given_depth),
                        "anchors": [anchor.model_copy(update={"point": (anchor.point[0],
                            anchor.point[1] * thickness / given_height, anchor.point[2])}) for anchor in component.anchors]})
                    record("thin_component_profile_adjusted", component=component.id, original=given_height, estimated=thickness)
            # Retain authored local coordinates where scaling would shift explicit joints, cavities, or rotated features.
            if component.anchors or component.cavity_bounds or any(component.rotation) or component.builder == "tube":
                estimated.append(component)
                continue
            given_width, given_height, given_depth = component.size
            discrepancy = (given_width / given_height) / (width / height)
            factors = [width / given_width, height / given_height]
            shared = math.sqrt(factors[0] * factors[1])
            # Source boxes can include labels or perspective. Only correct substantial, consistent discrepancies.
            if .68 <= discrepancy <= 1.47 and .66 <= shared <= 1.55:
                estimated.append(component)
                continue
            if .5 <= discrepancy <= 2:
                width, height, depth = given_width * shared, given_height * shared, given_depth * shared
            else:
                depth = width if role in ("vessel", "contents") else given_depth
            record("schematic_size_adjusted", component=component.id, original=component.size,
                   estimated=[width, height, depth], source="diagram_projection")
        size = tuple(round(min(5., max(.02, value)), 5) for value in (width, height, depth))
        estimated.append(component.model_copy(update={"size": size}))
    by_id = {component.id: component for component in estimated}
    original_requests = {component.id: component for component in layout.components}
    for link in layout.relations:
        child, parent = by_id[link.source], by_id[link.target]
        if (link.kind not in {"contain", "insert"} or not parent.cavity or component_role(child) not in {"contents", "vessel"}
                or child.anchors or child.cavity_bounds or any(child.rotation) or any(parent.rotation)):
            continue
        raw_child, raw_parent = original_requests[child.id], original_requests[parent.id]
        if raw_child.size and raw_parent.size and component_role(child) == "contents":
            matched = tuple(new_parent * old_child / old_parent for new_parent, old_child, old_parent
                            in zip(parent.size, raw_child.size, raw_parent.size))
            child = child.model_copy(update={"size": matched})
            by_id[child.id] = child
        original = child.size
        limits = [hi - lo for lo, hi in zip(*parent.cavity_bounds)] if parent.cavity_bounds else [value * .84 for value in parent.size]
        if link.kind == "insert":
            limits[1] = original[1]
        fitted = tuple(min(old, limit) for old, limit in zip(original, limits))
        if fitted != original and all(new >= old * .62 for new, old in zip(fitted, original)):
            by_id[child.id] = child.model_copy(update={"size": fitted})
            record("nested_component_dimensions_adjusted", component=child.id, container=parent.id,
                   original=original, estimated=fitted)
    return layout.model_copy(update={"components": list(by_id.values())})


def cad_solid(code: str, size, *, preserve_frame=False, strict_size=False):
    """Use the existing restricted runner for a single canonical asset."""
    import numpy as np
    from manifold3d import Error, Manifold, Mesh

    meshes = run_code(code, restricted=True)
    if set(meshes) != {"body"}:
        raise SpatialAssemblyError("CAD must return exactly one solid named body")
    vertices, faces = meshes["body"]
    if len(faces) > 35_000 or not np.isfinite(vertices).all():
        raise SpatialAssemblyError("Part exceeds the mesh budget or has non-finite vertices")
    solid = Manifold(Mesh(vert_properties=vertices.astype(np.float32), tri_verts=faces.astype(np.uint32)))
    if solid.status() != Error.NoError or solid.is_empty() or solid.volume() < 1e-6:
        raise SpatialAssemblyError("CAD did not produce a valid closed solid")
    low, high = np.asarray(solid.bounding_box()).reshape(2, 3)
    if np.any(high - low < .005):
        raise SpatialAssemblyError("CAD is effectively flat")
    if preserve_frame:
        if np.any(high - low > 2 * np.asarray(size)) or np.any(low < -5) or np.any(high > 5):
            raise SpatialAssemblyError("Cavity geometry exceeds its schematic scale")
        if strict_size and np.any(np.abs((high - low) - size) > np.maximum(.008, .12 * np.asarray(size))):
            raise SpatialAssemblyError(f"Local dimensions {tuple(np.round(high - low, 4))} differ from the required {tuple(size)}")
        if strict_size and np.any(np.abs((high + low) / 2) > np.maximum(.008, .08 * np.asarray(size))):
            raise SpatialAssemblyError("CAD is offset from the declared local origin. Return the body centered at zero")
        return solid
    return solid.translate(tuple(-(high + low) / 2)).scale(tuple(np.asarray(size) / (high - low)))


def standard_solid(builder, size, anchors):
    x, y, z = size
    if builder == "panel":
        return cadkit.box(x, y, z)
    if builder == "disc":
        axis = min(zip(size, "xyz"))[1]
        return cadkit.cylinder(.5, 1, axis=axis).scale((x, y, z))
    if builder == "sphere":
        return cadkit.ellipsoid(x, y, z)
    if builder == "shell":
        return cadkit.subtract(cadkit.ellipsoid(x, y, z), cadkit.ellipsoid(x * .93, y * .93, z * .93))
    if builder == "open_vessel":
        return cadkit.vessel(.5, 1, min(.08, max(.025, .045 / y))).scale((x, y, z))
    if builder == "liquid":
        return cadkit.cylinder(.5, 1).scale((x, y, z))
    return cadkit.tube(list(anchors.values()), max(.012, min(.15, min(size) / 2)))


def check_anchors(solid, anchors, *, vessel=False):
    for label, point in anchors.items():
        if (solid ^ cadkit.sphere(.08, tuple(point))).volume() >= 1e-7:
            continue
        x, y, z = point
        left, bottom, back, right, top, front = solid.bounding_box()
        if (vessel and label == "top" and abs(y - top) < .015
                and abs(x - (left + right) / 2) < .015 and abs(z - (back + front) / 2) < .015):
            # A stopper's axial reference is at the center of the opening, inside empty space.
            rim = cadkit.box(right - left, .012, front - back, ((left + right) / 2, top - .01, (back + front) / 2))
            if (solid ^ rim).volume() >= 1e-7:
                continue
        raise SpatialAssemblyError(f"Geometry misses attachment {label}")


def repair_face_contacts(solid, requirements):
    """Close short gaps at schematic face contacts using the existing material beside the face."""
    import numpy as np

    if requirements["role"] in {"vessel", "contents"}:
        return solid
    size = np.asarray(requirements["size"])
    radius = min(.028, max(.008, min(size) * .06))
    for label, position in requirements["anchors"].items():
        face = FACES.get(label)
        if not face or (solid ^ cadkit.sphere(radius * 1.5, position)).volume() >= 1e-7:
            continue
        axis, direction = face
        center = np.zeros(3)
        center[axis] = direction * size[axis] / 2
        if np.linalg.norm(center - position) > .001:
            continue
        vertices = solid.to_mesh().vert_properties[:, :3]
        cap = vertices[np.abs(vertices[:, axis] - center[axis]) < max(.014, .06 * size[axis])]
        if not len(cap):
            continue
        distances = np.linalg.norm(cap - center, axis=1)
        index = int(np.argmin(distances))
        if not .008 < distances[index] <= min(.25, .16 * max(size)):
            continue
        extension = cadkit.tube([tuple(cap[index]), position], radius)
        if (extension ^ solid).volume() < 1e-7 or extension.volume() > .05 * solid.volume():
            continue
        solid = cadkit.union(solid, extension)
        record("schematic_contact_repaired", component=requirements["id"], anchor=label,
               gap=round(float(distances[index]), 4))
    return solid


def validated_cad(code, requirements):
    strict = requirements["strict_frame"]
    solid = cad_solid(code, requirements["size"], preserve_frame=requirements["cavity"] or strict,
                      strict_size=strict)
    solid = repair_face_contacts(solid, requirements)
    check_local_fit(solid, requirements)
    return solid


def check_local_fit(solid, requirements):
    import numpy as np

    check_anchors(solid, requirements["anchors"], vessel=requirements["cavity"])
    if requirement := requirements.get("cavity_bounds"):
        low, high = np.asarray(requirement)
        if requirements["outline"] == "round":
            clear_volume = cadkit.cylinder(.5, 1).scale(tuple(high - low)).translate(tuple((high + low) / 2))
        else:
            clear_volume = cadkit.box(*(high - low), tuple((high + low) / 2))
        if (solid ^ clear_volume).volume() > max(1e-7, .003 * clear_volume.volume()):
            raise SpatialAssemblyError("The generated body occupies the required empty cavity. Return only the vessel walls")


def component_requirements(layout, parts):
    """Compile local manufacturing constraints before any worker or provider call."""
    parts = {part.id: part for part in parts}
    components = {component.id: component for component in layout.components}
    sizes = {id: dimensions(component, parts[id]) for id, component in components.items()}
    roles = {id: component_role(component) for id, component in components.items()}
    for link in layout.relations:
        source, target = components[link.source], components[link.target]
        if link.kind != "contain" or roles[source.id] != "contents" or not target.cavity_bounds or source.anchors:
            continue
        low, high = target.cavity_bounds
        original = sizes[source.id]
        # The round fill is centered on the vertical axis. Only adjust small
        # schematic discrepancies and keep the drawn liquid level.
        limits = [2 * min(-low[axis], high[axis]) - .001 for axis in (0, 2)]
        adjusted = (min(original[0], limits[0]), original[1], min(original[2], limits[1]))
        if all(a >= .90 * old for a, old in zip(adjusted, original)) and adjusted != original:
            sizes[source.id] = adjusted
            record("schematic_liquid_fit_planned", component=source.id, original=original, planned=adjusted)
    requirements = {}
    for id, component in components.items():
        role = roles[id]
        relationships = []
        contacts = set()
        for relation in layout.relations:
            if id not in (relation.source, relation.target):
                continue
            peer = relation.target if relation.source == id else relation.source
            if relation.kind in {"attach", "connect"}:
                contacts.add(relation.anchor if relation.source == id else relation.target_anchor)
            relationships.append({**relation.model_dump(mode="json"), "other_size": sizes[peer],
                                  "other_rotation": components[peer].rotation})
        requirements[id] = {
            "id": id, "label": parts[id].name, "kind": component.kind, "role": role,
            "size": sizes[id], "outline": component.outline, "features": component.features,
            "local_frame": {"origin": "component center", "up": "+Y", "front": "+Z", "units": "schematic",
                            "assembly_rotation_degrees": component.rotation},
            "anchors": {anchor.id: anchor.point for anchor in component.anchors
                        if anchor.id in contacts or component.builder == "tube"},
            "reference_anchors": {anchor.id: anchor.point for anchor in component.anchors
                                  if anchor.id not in contacts and component.builder != "tube"},
            "cavity": role == "vessel", "cavity_bounds": component.cavity_bounds,
            "contained_sizes": [sizes[link.source] for link in layout.relations if link.kind == "contain" and link.target == id],
            "relationships": relationships,
            "strict_frame": bool(component.anchors or component.cavity_bounds),
        }
    return requirements


def component_role(component):
    if component.cavity or component.builder == "open_vessel":
        return "vessel"
    if component.builder == "liquid" or re.search(PROCEDURAL_NAMES["liquid"], component.kind, re.I) and component.outline == "round":
        return "contents"
    return "connector" if component.builder == "tube" else "body"


def profiled_fill(wall, center, height, width, depth):
    """Find the clear cross section of a verified round vessel at each liquid height."""
    lower_y = center[1] - height / 2
    profile = [(0., lower_y)]
    for index in range(9):
        y = lower_y + height * index / 8
        lower, upper = 0., 1.
        for _ in range(9):
            fraction = (lower + upper) / 2
            sample = cadkit.cylinder(.5, .006).scale((width * fraction, 1, depth * fraction))
            sample = sample.translate((center[0], y, center[2]))
            if (sample ^ wall).volume() <= 1e-7:
                lower = fraction
            else:
                upper = fraction
        if lower < .12:
            return None
        profile.append((lower * .485, y))
    profile.append((0., lower_y + height))
    fill = cadkit.lathe(profile).scale((width, 1, depth)).translate((center[0], 0., center[2]))
    return fill if fill.volume() > 1e-6 and (fill ^ wall).volume() < max(1e-6, fill.volume() * .003) else None


def assemble(layout: ComponentLayout, parts, local_solids, *, aspect=1.):
    import numpy as np
    from trimesh.transformations import euler_matrix

    components = {entry.id: entry for entry in layout.components}
    labels = {part.id: part.name for part in parts}
    size = {part.id: dimensions(components[part.id], part) for part in parts}
    initial = {part.id: np.array([(part.bbox.x + part.bbox.width / 2 - .5) * 5,
                                 (.5 - part.bbox.y - part.bbox.height / 2) * 5 / aspect, 0.]) for part in parts}
    rotations = {id: np.asarray(component.rotation) for id, component in components.items()}
    for relation in layout.relations:
        if relation.kind in {"align", "orient"}:
            rotations[relation.source] = rotations[relation.target]
    matrices = {id: euler_matrix(*np.deg2rad(rotation))[:3, :3] for id, rotation in rotations.items()}
    solids = {id: solid.rotate(tuple(rotations[id])) for id, solid in local_solids.items()}
    for id, component in components.items():
        if component.builder != "shell" or any(rotations[id]):
            continue
        enclosed = [r.source for r in layout.relations if r.kind == "contain" and r.target == id]
        if enclosed:
            required = max(solids[source].bounding_box()[5] - solids[source].bounding_box()[2] for source in enclosed)
            solids[id] = solids[id].scale((1, 1, max(1, 1.2 * required / size[id][2])))
    anchors = {id: {anchor.id: matrices[id] @ anchor.point for anchor in component.anchors}
               for id, component in components.items()}
    bounds = {id: np.asarray(solid.bounding_box()).reshape(2, 3) for id, solid in solids.items()}

    routes = {}
    for relation in layout.relations:
        if components[relation.source].builder == "tube" and relation.kind in {"connect", "attach"}:
            routes.setdefault(relation.source, []).append(relation)
    flexible = {id for id, links in routes.items()
                if {link.anchor for link in links} == anchors[id].keys() and len(links) == 2}
    relative_positions = {frozenset([link.source, link.target]) for link in layout.relations if link.kind == "position"}
    placed_pairs = {frozenset((link.source, link.target)) for link in layout.relations
                    if link.kind in {"position", "attach", "connect", "support", "contain", "insert"}}
    graph = {id: [] for id in components}
    incoming = dict.fromkeys(graph, 0)
    for relation in layout.relations:
        a, b = relation.source, relation.target
        if a in flexible and relation in routes[a]:
            continue
        if relation.kind in {"contain", "insert"} and frozenset([a, b]) in relative_positions:
            continue
        p = anchors[a].get(relation.anchor, np.zeros(3))
        q = anchors[b].get(relation.target_anchor, np.zeros(3))
        delta = q - p + relation.offset
        if relation.kind == "support" and not (relation.anchor and relation.target_anchor):
            delta = initial[a] - initial[b]
            delta[1] = bounds[b][1, 1] - bounds[a][0, 1]
            # Keep a plausible offset while bringing the footprint onto its support.
            for axis in (0, 2):
                minimum = bounds[b][0, axis] - bounds[a][1, axis] + .04
                maximum = bounds[b][1, axis] - bounds[a][0, axis] - .04
                if minimum <= maximum:
                    adjusted = np.clip(delta[axis], minimum, maximum)
                    if abs(adjusted - delta[axis]) < .17:
                        delta[axis] = adjusted
        elif relation.kind == "insert" and not (relation.anchor or relation.target_anchor or any(relation.offset)):
            delta = initial[a] - initial[b]
            low = bounds[b][0, 1] - bounds[a][0, 1] + .10 * np.ptp(bounds[b][:, 1])
            rim = bounds[b][1, 1]
            delta[1] = np.clip(delta[1], max(low, rim - bounds[a][1, 1] + .04), rim - bounds[a][0, 1] - .04)
            for axis in (0, 2):
                reach = max(0., .42 * np.ptp(bounds[b][:, axis]) - .5 * np.ptp(bounds[a][:, axis]))
                delta[axis] = np.clip(delta[axis], -reach, reach)
        elif relation.kind == "contain" and not (relation.anchor or relation.target_anchor or any(relation.offset)):
            lower, upper = bounds[b][0] - bounds[a][0], bounds[b][1] - bounds[a][1]
            delta = np.clip(initial[a] - initial[b], lower, upper)
            if components[b].cavity_bounds and not any(rotations[b]):
                low, high = (np.asarray(point) for point in components[b].cavity_bounds)
                delta = np.clip(delta, low - bounds[a][0], high - bounds[a][1])
                if component_role(components[a]) == "contents":
                    delta[[0, 2]] = ((low + high) / 2)[[0, 2]]
                    delta[1] = low[1] - bounds[a][0, 1] + .001
            elif components[b].builder == "open_vessel" or components[b].cavity:
                delta[1] = lower[1] + .085 * (bounds[b][1, 1] - bounds[b][0, 1])
                if component_role(components[a]) == "contents":
                    delta[0] = delta[2] = 0
        elif relation.kind == "align":
            if frozenset((a, b)) in placed_pairs:
                continue
            axis = matrices[b][:, "xyz".index(relation.axis)]
            separation = initial[a] - initial[b] + relation.offset
            delta = axis * float(axis @ separation)
        elif relation.kind in {"orient", "intersect"}:
            continue
        graph[b].append((a, delta))
        graph[a].append((b, -delta))
        incoming[b] += 1

    positions = {}
    for id in sorted(graph, key=incoming.get, reverse=True):
        if id in positions:
            continue
        positions[id] = initial[id]
        queue = [id]
        for current in queue:
            for adjacent, delta in graph[current]:
                proposed = positions[current] + delta
                if adjacent in positions:
                    if np.linalg.norm(proposed - positions[adjacent]) > .025:
                        raise SpatialAssemblyError(f"Conflicting placement constraints between {current} and {adjacent}")
                else:
                    positions[adjacent] = proposed
                    queue.append(adjacent)
    assembled = {id: solid.translate(tuple(positions[id])) for id, solid in solids.items()}
    world_ports = {id: {name: tuple(point + positions[id]) for name, point in ports.items()} for id, ports in anchors.items()}
    for id in flexible:
        ends = {r.anchor: world_ports[r.target][r.target_anchor] for r in routes[id]}
        start, end = ends.values()
        if np.linalg.norm(np.subtract(end, start)) < .02:
            raise SpatialAssemblyError(f"{id} has coincident connection endpoints")
        assembled[id] = standard_solid("tube", size[id], ends)
        world_ports[id].update(ends)

    fitted_liquids = {}
    for relation in layout.relations:
        a, b = relation.source, relation.target
        source, vessel = components[a], components[b]
        if (relation.kind != "contain" or component_role(source) != "contents"
                or source.anchors or any(rotations[a]) or not (vessel.cavity or vessel.builder == "open_vessel")):
            continue
        liquid, wall = assembled[a], assembled[b]
        center = np.asarray(liquid.bounding_box()).reshape(2, 3).mean(axis=0)

        def fits(body):
            return (body ^ wall).volume() <= max(1e-6, body.volume() * .012)

        if fits(liquid):
            continue
        vessel_asset = match_component(labels[b], vessel.kind, vessel.features)
        if not any(rotations[b]) and catalog().get(vessel_asset, {}).get("roundCrossSection"):
            width, height, depth = np.ptp(np.asarray(liquid.bounding_box()).reshape(2, 3), axis=0)
            fill = profiled_fill(wall, center, height, width, depth)
            if fill is not None:
                assembled[a] = fill
                record("schematic_profile_fill", component=a, container=b)
                continue
        def resize(factor):
            return liquid.translate(tuple(-center)).scale((factor, 1, factor)).translate(tuple(center))

        lower, upper = .90, 1.
        if fits(resize(lower)):
            for _ in range(7):
                middle = (lower + upper) / 2
                if fits(resize(middle)):
                    lower = middle
                else:
                    upper = middle
            assembled[a] = resize(lower)
            fitted_liquids[a] = round(lower, 4)
            record("schematic_liquid_fitted", component=a, container=b, widthDepthFactor=fitted_liquids[a])

    immersion = set()
    for insertion in (link for link in layout.relations if link.kind == "insert"):
        inner = insertion.source
        for fill in (link for link in layout.relations if link.kind == "contain" and link.target == insertion.target):
            if component_role(components[fill.source]) != "contents":
                continue
            envelope = assembled[inner].hull()
            liquid = assembled[fill.source]
            if (liquid ^ envelope).volume() > 1e-6:
                remaining = liquid - envelope
                if remaining.volume() > 1e-6:
                    assembled[fill.source] = remaining
                    immersion.add(frozenset((inner, fill.source)))
                    record("liquid_displacement_fitted", component=inner, contents=fill.source)

    for relation in layout.relations:
        a, b = relation.source, relation.target
        left, right = assembled[a], assembled[b]
        if relation.kind in {"attach", "connect"}:
            if np.linalg.norm(np.subtract(world_ports[a][relation.anchor], world_ports[b][relation.target_anchor])) > .025:
                raise SpatialAssemblyError(f"Connection {a}:{relation.anchor} to {b}:{relation.target_anchor} does not meet")
        if relation.kind == "contain":
            inner, outer = (np.asarray(solid.bounding_box()).reshape(2, 3) for solid in (left, right))
            if np.any(inner[0] < outer[0] - .025) or np.any(inner[1] > outer[1] + .025):
                raise SpatialAssemblyError(f"{a} does not fit inside {b}", b)
            if (components[b].builder == "open_vessel" or components[b].cavity) and (left ^ right).volume() > max(1e-6, left.volume() * .012):
                raise SpatialAssemblyError(f"{a} overlaps the walls of {b}", b)
        if relation.kind == "insert":
            inner, outer = (np.asarray(solid.bounding_box()).reshape(2, 3) for solid in (left, right))
            if (not components[b].cavity or inner[0, 1] < outer[0, 1] or not inner[0, 1] < outer[1, 1] < inner[1, 1]
                    or any(inner[0, axis] < outer[0, axis] or inner[1, axis] > outer[1, axis] for axis in (0, 2))
                    or (left ^ right).volume() > max(1e-6, left.volume() * .004)):
                raise SpatialAssemblyError(f"{a} must pass through the opening of {b} and clear its walls", b)
        if relation.kind == "support":
            item, base = (np.asarray(solid.bounding_box()).reshape(2, 3) for solid in (left, right))
            if not (relation.anchor and relation.target_anchor) and (
                abs(item[0, 1] - base[1, 1]) > .025 or
                any(item[1, axis] < base[0, axis] or base[1, axis] < item[0, axis] for axis in (0, 2))
            ):
                raise SpatialAssemblyError(f"{a} does not meet the supporting surface of {b}")
            if relation.anchor and relation.target_anchor and np.linalg.norm(
                np.subtract(world_ports[a][relation.anchor], world_ports[b][relation.target_anchor])
            ) > .025:
                raise SpatialAssemblyError(f"{a} does not meet the supporting anchor of {b}")
            if (left.translate((0, -.026, 0)) ^ right).volume() < 1e-7:
                raise SpatialAssemblyError(f"{a} has no geometric contact with its support {b}", b)
        if relation.kind == "intersect" and frozenset((a, b)) not in immersion and (left ^ right).volume() < 1e-6:
            raise SpatialAssemblyError(f"{a} does not intersect {b} as depicted")
        if relation.kind in {"align", "orient"}:
            axis = "xyz".index(relation.axis)
            target_axis = matrices[b][:, axis]
            if float(matrices[a][:, axis] @ target_axis) < .999:
                raise SpatialAssemblyError(f"{a} is not oriented with {b} on the {relation.axis} axis")
            if relation.kind == "align" and np.linalg.norm(np.cross(positions[a] - positions[b], target_axis)) > .025:
                raise SpatialAssemblyError(f"{a} does not share the declared centerline with {b}")
    meta = {id: {"componentType": components[id].kind, "terminals": ports, "relationships": []} for id, ports in world_ports.items()}
    for id, factor in fitted_liquids.items():
        meta[id]["schematicLiquidFit"] = factor
    for relation in layout.relations:
        meta[relation.source]["relationships"].append(relation.model_dump(mode="json", exclude_none=True, exclude={"source", "offset"}))
    motions = {part.id: part.motion for part in parts if part.motion and part.motion.type in {"rotate", "spin", "oscillate"}}
    for relation in layout.relations:
        if relation.kind != "align":
            continue
        for id in (relation.source, relation.target):
            motion = motions.get(id)
            if not motion or motion.axis != relation.axis:
                continue
            meta[id]["motionPivot"] = tuple(positions[id])
            for link in layout.relations:
                child = motions.get(link.source)
                if link.target == id and link.kind in {"attach", "position"} and child and child.axis == motion.axis and child.pivot == motion.pivot:
                    meta[link.source]["motionPivot"] = meta[id]["motionPivot"]
    return assembled, meta


CAD_RESPONSE = {"type": "object", "required": ["components"], "properties": {
    "components": {"type": "array", "items": {"type": "object", "required": ["id", "setup", "expression"], "properties": {
        "id": {"type": "string"}, "setup": {"type": "array", "items": {"type": "string"}}, "expression": {"type": "string"},
    }}},
}}


def component_program(reply):
    setup, expression = reply.get("setup"), reply.get("expression")
    if (not isinstance(setup, list) or len(setup) > 32 or not isinstance(expression, str)
            or any(not isinstance(line, str) or "\n" in line or "\r" in line for line in [*setup, expression])):
        raise SpatialAssemblyError("provider omitted the CAD expression or returned invalid local assignments")
    statements = [*setup, f'return {{"body": {expression}}}']
    source = "def build():\n" + "\n".join(f"    {line}" for line in statements)
    if len(source) > 12_000:
        raise SpatialAssemblyError("CAD exceeds the component source budget")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise SpatialAssemblyError(f"Invalid CAD syntax on line {exc.lineno}") from exc
    expanded = ExpandCadCopies().visit(tree)
    return ast.unparse(ast.fix_missing_locations(expanded))


class ExpandCadCopies(ast.NodeTransformer):
    """Expand only literal numeric unions before the unchanged CAD sandbox validates the result."""
    def visit_Call(self, node):
        if not isinstance(node.func, ast.Name) or node.func.id != "union":
            return self.generic_visit(node)
        arguments = []
        for arg in node.args:
            copies = arg.value if isinstance(arg, ast.Starred) else None
            if not isinstance(copies, ast.ListComp) or len(copies.generators) != 1:
                arguments.append(arg)
                continue
            rule = copies.generators[0]
            if (not isinstance(rule.target, ast.Name) or not isinstance(rule.iter, ast.List)
                    or not 1 <= len(rule.iter.elts) <= 8 or rule.ifs or rule.is_async):
                arguments.append(arg)
                continue
            try:
                values = [ast.literal_eval(item) for item in rule.iter.elts]
            except (ValueError, TypeError):
                arguments.append(arg)
                continue
            if any(type(value) not in (int, float) for value in values):
                arguments.append(arg)
                continue
            for value in values:
                class Substitute(ast.NodeTransformer):
                    def visit_Name(self, reference):
                        return ast.Constant(value) if reference.id == rule.target.id else reference
                arguments.append(Substitute().visit(copy.deepcopy(copies.elt)))
        node.args = arguments
        return node


async def component_solids(client, layout, parts, *, existing=None, failed_assembly=None, cache_writes=None, asset_ids=None):
    """Batch CAD only for unresolved components. Retry only locally rejected items."""
    contracts = component_requirements(layout, parts)
    record("component_contracts", output=contracts, parts=len(contracts))
    solids, missing, repairs = dict(existing or {}), {}, []
    failures = {}
    efficiency = getattr(client, "eff", None)
    for component in layout.components:
        repair = failed_assembly and failed_assembly.component_id == component.id
        if component.id in solids and not repair:
            continue
        requirements = contracts[component.id]
        size, anchors = requirements["size"], requirements["anchors"]
        if repair and asset_ids is not None:
            asset_ids.pop(component.id, None)
        if not repair and component.outline != "irregular":
            asset_id = match_component(requirements["label"], component.kind, component.features)
            if asset_id and asset_id not in {"wire", "ground"} and bool(catalog()[asset_id].get("cavity")) == requirements["cavity"]:
                solid = await asyncio.to_thread(fit_component, asset_id, size)
                if solid is not None:
                    try:
                        check_local_fit(solid, requirements)
                    except SpatialAssemblyError as exc:
                        record("component_library_incompatible", asset=asset_id, component=component.id, reason=str(exc))
                    else:
                        solids[component.id] = solid
                        if asset_ids is not None:
                            asset_ids[component.id] = asset_id
                        use_asset(asset_id, component=component.id, placement="layout")
                        continue
        if component.builder != "cad":
            solids[component.id] = standard_solid(component.builder, size, anchors)
            if solids[component.id].is_empty():
                raise SpatialAssemblyError(f"Procedural geometry for {component.id} ({component.kind}) is empty")
            try:
                check_anchors(solids[component.id], anchors, vessel=requirements["cavity"])
            except SpatialAssemblyError as exc:
                raise SpatialAssemblyError(f"{component.id}: {exc}") from exc
            record("geometry_resolved", component=component.id, kind=component.kind, method=component.builder, engine="manifold3d")
            continue
        key = {"componentGeometry": requirements, "v": CAD_VERSION}
        hit = efficiency.lookup("reconstruct", key) if efficiency and not repair else None
        if hit:
            try:
                with stage("cad_execution"):
                    solids[component.id] = await asyncio.to_thread(validated_cad, json.loads(hit.text)["code"], requirements)
                record("geometry_resolved", component=component.id, kind=component.kind, method="cached_cad")
                continue
            except (CodeError, ValueError, KeyError, TypeError):
                pass
        missing[component.id] = (requirements, key, str(failed_assembly) if repair else "supply geometry")

    for _ in range(1 if failed_assembly else 2):
        if not missing:
            break
        request = {id: {**requirements, "repair": issue} for id, (requirements, _, issue) in missing.items()}
        if not getattr(client, "enabled", True):
            raise SpatialAssemblyError("Component CAD is unavailable for: " + ", ".join(request))
        prompt = (
            "Design local solids for the listed scientific components only. Return components [{id,setup,expression}]. "
            "Setup is an array of one-line local assignments, e.g. [\"s = sphere(.4)\"], or [] if unnecessary. "
            "Expression is a one-line Python expression evaluating to the solid, e.g. \"union(s, box(.1,.4,.1))\". "
            "Do not write a function, a return statement, loops or semicolons. "
            "Create recognizable 3D geometry, include the listed features and touch the specified anchors. "
            "Follow the exact local coordinate frame, dimensions and geometry requirements. The assembly applies the listed rotation "
            "and relationships. Return only this body. Never include its mating part, liquid, labels or contents in its solid. "
            "Use the stated bounding size centered at zero, with +Y up. With cavity=true keep the cavity centered "
            "and unobstructed for the given contained_sizes. Handles and other exterior details may extend outside "
            "the nominal body size. Never shrink or offset the cavity to make room for exterior details. "
            "A named attachment must touch real material at its exact point. Include a short joined end or tab when needed. "
            "No imports, loops, source-image analysis, arbitrary world coordinates, or placeholder solids. "
            "Preserve each requested ID.\n" + json.dumps(request) + "\n" + cadkit.DOC
        )
        if importlib.util.find_spec("cadquery") is not None:
            prompt += (
                "\nFor accurate machined openings or wall profiles use CadQuery: cq_block(width,height,depth), "
                "cq_round(radius,height), cq_bore(body,radius,depth,face='top',x=0,z=0), "
                "cq_revolve([[radius,y],...]), cq_translate(body,x,y,z), cq_join(a,b), cq_cut(a,b). "
                "Return the finished CadQuery body directly. Combine CadQuery bodies only with the cq_* functions."
            )
        replies = {}
        origin = {}
        ids = list(request)
        for offset in range(0, len(ids), settings.component_cad_batch_size):
            batch = {id: request[id] for id in ids[offset:offset + settings.component_cad_batch_size]}
            with stage("component_cad"):
                out, meta = await client.json("reconstruct", {"componentBatch": batch, "v": CAD_VERSION},
                                              [{"text": prompt.replace(json.dumps(request), json.dumps(batch), 1)}], schema=CAD_RESPONSE)
                record("cad_instructions", output=out, components=list(batch), model=meta["model"], cached=bool(meta.get("cached")))
            entries = out.get("components")
            if isinstance(entries, list):
                for item in entries:
                    if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"] in batch:
                        replies[item["id"]] = item
                        origin[item["id"]] = meta["model"]
        for id, (requirements, key, previous) in list(missing.items()):
            try:
                if id not in replies:
                    raise SpatialAssemblyError("provider omitted component CAD")
                code = component_program(replies[id])
                with stage("cad_execution"):
                    solids[id] = await asyncio.to_thread(validated_cad, code, requirements)
            except (CodeError, ValueError) as exc:
                failures[id] = exc
                missing[id] = (requirements, key, str(exc)[:240])
                continue
            del missing[id]
            record("geometry_resolved", component=id, method="generated_cad", model=origin[id])
            if previous != "supply geometry":
                repairs.append(f"Repaired {id}: {previous}")
            if efficiency and cache_writes is not None:
                from ..core.efficiency import cache_key
                cache_writes[cache_key("reconstruct", key)] = (key, CallResult(json.dumps({"code": code}), origin[id]))
    if missing:
        reason = "; ".join(f"{id}: {issue}" for id, (_, _, issue) in missing.items())
        if any(isinstance(failures.get(id), CodeTimeout) for id in missing):
            raise CodeTimeout(reason)
        raise SpatialAssemblyError(reason)
    return solids, repairs
