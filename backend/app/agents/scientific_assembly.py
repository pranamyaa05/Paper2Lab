"""Validate a scientific netlist before building or repairing its CAD assembly."""
from __future__ import annotations

import ast
import math
import re
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from . import cadkit
from .component_library import between_terminals, use_asset
from ..core.config import settings
from ..core.generation_trace import enforce_budget

VERSION = "series-assembly-1"
NETWORK_VERSION = "circuit-network-1"
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")]
Kind = Literal["resistor", "inductor", "capacitor", "voltage_source", "switch", "bulb", "ammeter", "voltmeter", "lamp", "led", "diode"]
Point = tuple[float, float, float]


class AssemblyError(ValueError):
    pass


class NeedsConfirmation(AssemblyError):
    review = "confirmation_required"


class UnsupportedCircuit(NeedsConfirmation):
    review = "unsupported_topology"


class InvalidCircuit(NeedsConfirmation):
    review = "invalid_circuit"


class AssemblyPart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Identifier
    kind: Kind
    value_si: float | None = Field(default=None, allow_inf_nan=False)
    closed: bool | None = None


class CircuitInterpretation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal["series-assembly-1", "circuit-network-1"]
    waveform: Literal["dc", "sine", "unknown"]
    status: Literal["clear", "missing_connection", "ambiguous"]
    evidence: str = Field(min_length=1, max_length=600)
    components: list[AssemblyPart] = Field(min_length=2)
    connections: list[tuple[str, str]]
    suggested_connection: tuple[str, str] | None = None
    frequency_hertz: float | None = Field(default=None, gt=0, le=10000, allow_inf_nan=False)


def validate_series(spec: CircuitInterpretation, expected_ids: set[str]) -> list[tuple[AssemblyPart, bool]]:
    if spec.status != "clear" or spec.waveform == "unknown":
        raise NeedsConfirmation(spec.evidence)
    parts = {part.id: part for part in spec.components}
    if len(parts) != len(spec.components) or not parts.keys() <= expected_ids:
        raise AssemblyError("Component IDs must occur once in the diagram's named parts.")
    sources = [part for part in parts.values() if part.kind == "voltage_source"]
    if len(sources) != 1:
        raise NeedsConfirmation("This assembly requires a single clearly identified voltage source.")
    source = sources[0]
    terminals = {f"{part.id}:{pin}" for part in parts.values() for pin in ("p", "n")}
    edges: dict[str, str] = {}
    for a, b in spec.connections:
        if a not in terminals or b not in terminals or a.split(":")[0] == b.split(":")[0] or a in edges or b in edges:
            raise NeedsConfirmation("A wire endpoint is unclear, duplicated, or introduces a junction. Confirm the two terminals on each component.")
        edges[a], edges[b] = b, a
    if set(edges) != terminals:
        raise NeedsConfirmation("An open connection was found. Confirm its endpoints or draw the complete closed loop before generating a series model.")
    order: list[tuple[AssemblyPart, bool]] = [(source, False)]
    cursor = edges[f"{source.id}:p"]
    seen = {source.id}
    while cursor != f"{source.id}:n":
        component_id, terminal = cursor.split(":")
        if component_id in seen:
            raise NeedsConfirmation("The diagram does not define one continuous series loop.")
        seen.add(component_id)
        order.append((parts[component_id], terminal == "p"))
        cursor = edges[f"{component_id}:{'n' if terminal == 'p' else 'p'}"]
    if len(seen) != len(parts):
        raise NeedsConfirmation("The diagram contains separate loops. Select one supported series loop.")
    return order


NAMES = {"voltage_source": "Voltage source", "resistor": "Resistor", "inductor": "Inductor", "capacitor": "Capacitor",
         "switch": "Switch", "bulb": "Bulb", "ammeter": "Ammeter", "voltmeter": "Voltmeter"}
COLORS = {"voltage_source": "#34526b", "resistor": "#bb7944", "inductor": "#bc6940", "capacitor": "#5e9bc9",
          "switch": "#dba848", "bulb": "#fde047", "ammeter": "#326e72", "voltmeter": "#594c79"}


def parameters(part: AssemblyPart, spec: CircuitInterpretation) -> tuple[dict, bool]:
    supplied = part.value_si
    if part.kind in ("ammeter", "voltmeter"):
        return {}, False
    if part.kind == "voltage_source":
        voltage = supplied if supplied is not None else 5
        if abs(voltage) > 1000 or (spec.waveform == "sine" and voltage <= 0):
            raise AssemblyError("The source voltage is outside the supported teaching range.")
        if spec.waveform == "sine":
            return {"voltageVolts": 0, "amplitudeVolts": voltage, "frequencyHertz": spec.frequency_hertz or 60, "phaseRadians": 0}, supplied is None or spec.frequency_hertz is None
        return {"voltageVolts": voltage}, supplied is None
    field, default, minimum, maximum = {
        "resistor": ("resistanceOhms", 100, .01, 1e7),
        "inductor": ("inductanceHenries", .1, 1e-6, 100),
        "capacitor": ("capacitanceFarads", 1e-6, 1e-12, .1),
        "switch": ("onResistanceOhms", .01, .001, 1e3),
        "bulb": ("resistanceOhms", 60, .01, 1e7),
    }[part.kind]
    if supplied is not None and not minimum <= supplied <= maximum:
        raise AssemblyError(f"{part.id} has a value outside the supported SI range.")
    result = {field: supplied if supplied is not None else default}
    if part.kind == "capacitor":
        result["initialVoltageVolts"] = 0
    elif part.kind == "inductor":
        result["initialCurrentAmps"] = 0
    elif part.kind == "switch":
        result["closed"] = part.closed if part.closed is not None else True
    return result, supplied is None or part.kind == "switch" and part.closed is None


def canonical_terminals(order: list[tuple[AssemblyPart, bool]]) -> dict[str, Point]:
    """Lay out the validated loop by its traversal order, independently of image pixels."""
    terminals: dict[str, Point] = {}
    loads = len(order) - 1
    for number, (part, forward) in enumerate(order):
        if number == 0:
            first, second = (-2.2, .48, 0.), (-2.2, -.48, 0.)
        elif number == loads:
            first, second = (2.2, .54, 0.), (2.2, -.54, 0.)
        else:
            span = 3.7 / max(1, loads - 1)
            x = -1.85 + (number - .5) * span
            first, second = (x - span * .34, 1.27, 0.), (x + span * .34, 1.27, 0.)
        terminals[f"{part.id}:{'p' if forward or number == 0 else 'n'}"] = first
        terminals[f"{part.id}:{'n' if forward or number == 0 else 'p'}"] = second
    return terminals


def default_route(a: Point, b: Point) -> list[Point]:
    if a[1] < 0 and b[1] < 0:
        return [a, (a[0], -1.25, 0.), (b[0], -1.25, 0.), b]
    if a[1] < 1.27 and b[1] < 1.27:
        return [a, (a[0], 1.27, 0.), (b[0], 1.27, 0.), b]
    corner = (a[0], b[1], 0.) if a[1] < b[1] else (b[0], a[1], 0.)
    return [a, b] if corner == a or corner == b else [a, corner, b]


def read_wire_code(code: str | None, edges: list[tuple[str, str]]) -> dict[tuple[str, str], list[Point]]:
    """Read Python syntax as data. Never import or execute model-written circuit code."""
    if not code:
        return {}
    try:
        tree = ast.parse(code, mode="eval")
        if len(list(ast.walk(tree))) > 700 or not isinstance(tree.body, ast.Call):
            raise ValueError
        call = tree.body
        if not isinstance(call.func, ast.Name) or call.func.id != "series_assembly" or call.keywords or len(call.args) != 1:
            raise ValueError
        literal = ast.literal_eval(call.args[0])
        if not isinstance(literal, list) or len(literal) > len(edges):
            raise ValueError
        result = {}
        for a, b, points in literal:
            if (a, b) not in edges or (a, b) in result or not isinstance(points, list) or not 2 <= len(points) <= 6:
                raise ValueError
            if any(not isinstance(point, (list, tuple)) or len(point) != 3 or
                   not all(type(v) in (int, float) and math.isfinite(v) and abs(v) <= 3 for v in point) for point in points):
                raise ValueError
            result[a, b] = [tuple(point) for point in points]
        return result
    except (SyntaxError, ValueError, TypeError, RecursionError, OverflowError) as exc:
        raise AssemblyError("The CAD proposal was not a bounded series_assembly call.") from exc


TERMINAL_ASSETS = {"resistor", "inductor", "capacitor", "lamp", "led", "diode", "battery"}


def component_body(kind, length, *, closed=True):
    half = length / 2
    def lead(start, end):
        return cadkit.tube([(0, start, 0), (0, end, 0)], .04)

    body = min(half * .64, .36)
    if kind == "voltage_source":
        solid = cadkit.union(cadkit.cylinder(.35, .17, "z"), lead(-half, -.31), lead(.31, half))
    elif kind == "battery":
        solid = cadkit.union(cadkit.rounded_box(.40, 2 * body, .29, .045),
                             cadkit.cylinder(.10, .10, at=(0, body, 0)), lead(-half, -body * .90), lead(body, half))
    elif kind in ("ammeter", "voltmeter"):
        radius = min(half * .72, .30)
        solid = cadkit.union(cadkit.cylinder(radius, .21, "z"), lead(-half, -.9 * radius), lead(.9 * radius, half))
    elif kind == "inductor":
        spring = cadkit.helix(.135, 2 * body / 5, 5, .032)
        posts = [cadkit.tube([(0, end * half, 0), (0, end * body, 0), (.135, end * body, 0)], .036) for end in (-1, 1)]
        solid = cadkit.union(spring, *posts)
    elif kind == "capacitor":
        solid = cadkit.union(*[cadkit.union(cadkit.cylinder(.21, .055, at=(0, side * .08, 0)),
                                             lead(side * .08, side * half)) for side in (-1, 1)])
    elif kind == "switch":
        lower, upper = lead(-half, -body * .55), lead(body * .55, half)
        handle = cadkit.tube([(0, -body * .55, 0), (0 if closed else .17, body * .55, 0)], .035)
        solid = cadkit.union(lower, upper, handle)
    elif kind in ("lamp", "bulb"):
        globe = cadkit.ellipsoid(body * 1.85, body * 1.50, body * 1.85, at=(0, body * .27, 0))
        socket = cadkit.cylinder(body * .56, body * .72, at=(0, -body * .56, 0))
        bands = [cadkit.torus(body * .55, .024, at=(0, -body * n, 0)) for n in (.37, .58, .79)]
        solid = cadkit.union(globe, socket, *bands, lead(-half, -body * .68), lead(body * .78, half))
    elif kind == "led":
        housing = cadkit.union(cadkit.cylinder(.14, .27, at=(0, .015, 0)),
                               cadkit.sphere(.28, at=(0, .15, 0)),
                               cadkit.cylinder(.173, .038, at=(0, -.115, 0)))
        solid = cadkit.union(housing, lead(-half, -.10), lead(.25, half))
    elif kind == "diode":
        solid = cadkit.union(cadkit.cylinder(.11, 2 * body), cadkit.cylinder(.12, .06, at=(0, body * .68, 0)),
                             lead(-half, -body * .86), lead(body * .86, half))
    else:
        solid = cadkit.union(cadkit.cylinder(.13, 2 * body), lead(-half, -body * .85), lead(body * .85, half))
    return solid


def component_solid(kind, a: Point, b: Point, *, closed=True):
    center = (np.asarray(a) + b) / 2
    direction = np.asarray(b) - a
    length = float(np.linalg.norm(direction))
    if not .18 <= length <= 3:
        raise AssemblyError("Component terminal spacing is outside the assembly range.")
    asset_kind = "lamp" if kind == "bulb" else kind
    if asset_kind in TERMINAL_ASSETS:
        asset = between_terminals(asset_kind, a, b)
        if asset is not None:
            use_asset(asset_kind, placement="circuit")
            return asset
    solid = component_body(kind, length, closed=closed)
    degrees = math.degrees(math.atan2(-direction[0], direction[1]))
    return solid.rotate((0, 0, degrees)).translate(tuple(center))


def routed_wire(points, radius):
    if len(points) == 2:
        solid = between_terminals("wire", *points, radius=radius)
        if solid is not None:
            use_asset("wire", placement="circuit")
            return solid
    return cadkit.tube(points, radius)


def validate_solid(solid, name: str, endpoints: list[Point] | None = None):
    if solid.is_empty() or solid.volume() <= 1e-6 or solid.num_tri() > 50000:
        raise AssemblyError(f"{name} is empty, invalid, or exceeds the mesh budget.")
    if endpoints:
        for endpoint in endpoints:
            # Independently test the generated solid at the declared port, rather
            # than merely checking the two input coordinates are equal.
            probe = cadkit.sphere(.035, endpoint)
            if (solid ^ probe).volume() <= 1e-7:
                raise AssemblyError(f"{name} does not reach its declared terminal.")


def compile_series(spec: CircuitInterpretation, expected_ids: set[str], code: str | None, *, visual_kinds=None):
    order = validate_series(spec, expected_ids)
    terminals = canonical_terminals(order)
    repairs: list[str] = []
    try:
        proposed = read_wire_code(code, spec.connections)
    except AssemblyError:
        proposed = {}
        repairs.append("Rejected the malformed CAD proposal and generated wires from the validated terminals.")
    components = {}
    for part, _ in order:
        ends = [terminals[f"{part.id}:{pin}"] for pin in ("p", "n")]
        solid = component_solid((visual_kinds or {}).get(part.id, part.kind), *ends, closed=part.closed is not False)
        validate_solid(solid, part.id, ends)
        components[part.id] = solid
    for index, (a_id, a) in enumerate(components.items()):
        for b_id, b in list(components.items())[index + 1:]:
            if (a ^ b).volume() > 1e-6:
                raise AssemblyError(f"Components {a_id} and {b_id} intersect.")
    wires = {}
    routes = []
    for index, (a, b) in enumerate(spec.connections, 1):
        wire_id = f"circuit-wire-{index}"
        ends = [terminals[a], terminals[b]]
        path = proposed.get((a, b))
        def build_wire(points):
            if not points or math.dist(points[0], ends[0]) > 1e-6 or math.dist(points[-1], ends[-1]) > 1e-6:
                raise AssemblyError("wire endpoints do not match the terminals")
            if any(math.dist(p, q) < .01 for p, q in zip(points, points[1:])):
                raise AssemblyError("wire path has coincident points")
            wire = routed_wire(points, .042)
            validate_solid(wire, wire_id, ends)
            if len(wire.decompose()) != 1:
                raise AssemblyError("wire path has disconnected geometry")
            owners = {a.split(":")[0], b.split(":")[0]}
            for part_id, part_solid in components.items():
                overlap = (part_solid ^ wire).volume()
                if overlap > (.001 if part_id in owners else 1e-7):
                    raise AssemblyError(f"wire intersects {part_id} outside its terminal")
            if any((wire ^ other).volume() > 1e-7 for other in wires.values()):
                raise AssemblyError("wire intersects a different electrical connection")
            return wire
        if path is not None:
            try:
                wire = build_wire(path)
            except AssemblyError as exc:
                repairs.append(f"{wire_id}: {exc}. Rebuilt this wire between {a} and {b}.")
                path = None
        elif proposed:
            repairs.append(f"{wire_id}: filled in the missing route for the declared connection.")
        if path is None:
            path = default_route(*ends)
            wire = build_wire(path)
        wires[wire_id] = wire
        routes.append({"id": wire_id, "from": a, "to": b, "points": path})
    return order, terminals, components | wires, routes, repairs


def circuit_nodes(spec: CircuitInterpretation, expected_ids: set[str]) -> dict[str, str]:
    """Pairwise drawn connections describe electrical equivalence, including junctions."""
    enforce_budget("circuit components", len(spec.components), settings.scene_part_budget)
    enforce_budget("circuit connections", len(spec.connections), settings.scene_relationship_budget)
    if spec.status != "clear" or spec.waveform == "unknown":
        raise NeedsConfirmation(spec.evidence)
    parts = {part.id: part for part in spec.components}
    if len(parts) != len(spec.components) or not parts.keys() <= expected_ids:
        raise NeedsConfirmation("The circuit's component IDs do not match the visible parts.")
    neighbors = {f"{part.id}:{pin}": set() for part in parts.values() for pin in ("p", "n")}
    for a, b in spec.connections:
        if a not in neighbors or b not in neighbors or a == b:
            raise NeedsConfirmation("A wire endpoint could not be matched to a visible component terminal.")
        neighbors[a].add(b)
        neighbors[b].add(a)
    if any(not adjacent for adjacent in neighbors.values()):
        raise NeedsConfirmation("A terminal is open or its wiring is unclear. Confirm the visible connections.")
    nodes: dict[str, str] = {}
    next_node = 1
    for port in neighbors:
        if port in nodes:
            continue
        node = f"n{next_node}"
        next_node += 1
        pending = [port]
        for related in pending:
            if related not in nodes:
                nodes[related] = node
                pending.extend(neighbors[related] - nodes.keys())
    for source in (part for part in parts.values() if part.kind == "voltage_source"):
        short_nodes = {nodes[f"{source.id}:p"]}
        for _ in parts:
            for meter in (part for part in parts.values() if part.kind == "ammeter"):
                ends = {nodes[f"{meter.id}:{pin}"] for pin in ("p", "n")}
                if ends & short_nodes:
                    short_nodes.update(ends)
        if nodes[f"{source.id}:n"] in short_nodes:
            if source.value_si == 0 and spec.waveform == "dc":
                raise UnsupportedCircuit("A bypassed zero-volt source does not have a unique ideal branch current.")
            raise InvalidCircuit("The voltage source terminals are shorted by wires or ideal ammeters.")
    return nodes


def recover_open_switch_status(spec: CircuitInterpretation, expected_ids: set[str]) -> CircuitInterpretation:
    """An open blade is an electrical state when all of its external wires are present."""
    evidence = spec.evidence.casefold()
    if (spec.status != "missing_connection" or spec.suggested_connection or "switch" not in evidence
            or not re.search(r"\b(?:open|opened|gap|break)\b", evidence)
            or re.search(r"\b(?:lead|wire|terminal)\b.{0,20}\b(?:missing|ambiguous|unclear|unconnected)\b", evidence)
            or not any(part.kind == "switch" and part.closed is False for part in spec.components)):
        return spec
    candidate = spec.model_copy(update={"status": "clear"})
    try:
        circuit_nodes(candidate, expected_ids)
    except AssemblyError:
        return spec
    return candidate


def schematic_connections(spec: CircuitInterpretation, wire_ids: set[str], ground_ids: set[str]):
    """Resolve numbered terminal shorthand and explicit pass-through wire nodes for display."""
    parts = {part.id for part in spec.components}
    aliases = {"1": "p", "2": "n", "p": "p", "n": "n"}
    graph: dict[str, set[str]] = {}
    virtual = set()
    grounds = set()
    for edge in spec.connections:
        terminals = []
        for terminal in edge:
            id, sep, pin = terminal.partition(":")
            if sep and id in parts and pin in aliases:
                terminals.append(f"{id}:{aliases[pin]}")
            elif id in ground_ids and (not pin or pin.casefold() in {"p", "n", "1", "2", "gnd", "ground"}):
                label = f"{id}:ground"
                terminals.append(label)
                grounds.add(label)
            elif sep and id in wire_ids and pin:
                terminals.append(terminal)
                virtual.add(terminal)
            else:
                raise NeedsConfirmation("A wire endpoint could not be matched to a visible component terminal.")
        a, b = terminals
        if a == b:
            raise NeedsConfirmation("A connection joins a terminal to itself.")
        graph.setdefault(a, set()).add(b)
        graph.setdefault(b, set()).add(a)
    pairs = []
    for terminal in sorted(virtual):
        if len(graph[terminal]) != 2:
            raise NeedsConfirmation("A drawn wire junction needs explicit terminal relationships.")
        a, b = sorted(graph.pop(terminal))
        graph[a].remove(terminal)
        graph[b].remove(terminal)
        graph[a].add(b)
        graph[b].add(a)
    ground_ports = {}
    for ground in sorted(grounds):
        neighbors = sorted(graph.pop(ground))
        if not neighbors or any(port.split(":")[0] not in parts for port in neighbors):
            raise NeedsConfirmation("The depicted ground symbol needs an identifiable component terminal.")
        ground_ports[ground.split(":")[0]] = neighbors[0]
        for port in neighbors:
            graph[port].remove(ground)
        for port in neighbors[1:]:
            graph[neighbors[0]].add(port)
            graph[port].add(neighbors[0])
    for a, neighbors in sorted(graph.items()):
        pairs.extend((a, b) for b in sorted(neighbors) if a < b)
    return spec.model_copy(update={"connections": pairs}), ground_ports


def compile_network(spec: CircuitInterpretation, nodes: dict[str, str], *, visual_kinds=None):
    """Route each electrical net on its own isolated layer behind the components."""
    order = sorted(spec.components, key=lambda part: part.kind != "voltage_source")
    if sum(part.kind == "voltage_source" for part in order) != 1:
        raise UnsupportedCircuit("The interactive upload runtime currently supports one independent voltage source.")
    grouped = {node: [] for node in dict.fromkeys(nodes.values())}
    ports, joints, solids, wires = {}, {}, {}, []
    for row, part in enumerate(order):
        a, b = (f"{part.id}:{pin}" for pin in ("p", "n"))
        points = [(-.62, -.82 * row, 0.), (.62, -.82 * row, 0.)]
        for terminal, point in zip((a, b), points):
            ports[terminal] = point
            grouped[nodes[terminal]].append(terminal)
        solids[part.id] = component_solid((visual_kinds or {}).get(part.id, part.kind), *points, closed=part.closed is not False)
        validate_solid(solids[part.id], part.id, points)
    enforce_budget("wire segments", sum(2 * len(terminals) - 1 for terminals in grouped.values()), settings.scene_relationship_budget)

    def add_wire(start, end, points):
        id = f"circuit-wire-{len(wires) + 1}"
        solid = routed_wire(points, .033)
        validate_solid(solid, id, [points[0], points[-1]])
        if len(solid.decompose()) != 1:
            raise AssemblyError(f"Wire {id} has disconnected geometry.")
        wires.append({"id": id, "from": start, "to": end, "points": points})
        solids[id] = solid

    for layer, (node, terminals) in enumerate(grouped.items()):
        z = -.55 - layer * .22
        previous = None
        for index, terminal in enumerate(terminals, 1):
            x, y, _ = ports[terminal]
            joint = f"{node}:joint-{index}"
            # Distinct ends of a bypassed component occupy the same row.
            joint_y = y + (.09 if x < 0 else -.09)
            joints[joint] = (0., joint_y, z)
            outer_x = math.copysign(.92, x)
            add_wire(terminal, joint, [ports[terminal], (outer_x, y, 0.), (outer_x, y, z),
                                       (outer_x, joint_y, z), joints[joint]])
            if previous:
                add_wire(previous, joint, [joints[previous], joints[joint]])
            previous = joint
    return [(part, False) for part in order], ports, solids, wires, joints


def compile_meter_circuit(spec: CircuitInterpretation, nodes: dict[str, str]):
    """Lay out one resistor and series ammeter with a shunt voltmeter."""
    parts = {part.kind: part for part in spec.components}
    if len(spec.components) != 4 or parts.keys() != {"voltage_source", "resistor", "ammeter", "voltmeter"}:
        raise UnsupportedCircuit("The branched circuit layout supports one source, one resistor, a series ammeter and a voltmeter across the resistor.")
    source, resistor, ammeter, voltmeter = (parts[kind] for kind in ("voltage_source", "resistor", "ammeter", "voltmeter"))

    def ends(part):
        return {nodes[f"{part.id}:{pin}"] for pin in ("p", "n")}

    if (len(set(nodes.values())) != 3 or ends(voltmeter) != ends(resistor) or
            any(len(ends(part)) != 2 for part in parts.values()) or
            len({frozenset(ends(part)) for part in (source, resistor, ammeter)}) != 3):
        raise UnsupportedCircuit("This layout requires a series source, ammeter and resistor, with both voltmeter leads across the resistor.")
    positive, negative = (nodes[f"{source.id}:{pin}"] for pin in ("p", "n"))
    # Either side of the source can contain the series ammeter. The meter and
    # resistor polarities follow their recognized terminals, even when reversed.
    hot = positive if positive in ends(ammeter) else negative
    return_node = negative if hot == positive else positive
    shunt = (ends(resistor) - {return_node}).pop()
    ports: dict[str, Point] = {}

    def place(part, left, right, left_point, right_point):
        for pin in ("p", "n"):
            key = f"{part.id}:{pin}"
            ports[key] = {left: left_point, right: right_point}[nodes[key]]

    place(source, hot, return_node, (-2.25, .56, 0.), (-2.25, -.56, 0.))
    place(ammeter, hot, shunt, (-1.82, 1.24, 0.), (-.70, 1.24, 0.))
    place(resistor, shunt, return_node, (.05, 1.24, 0.), (1.30, 1.24, 0.))
    place(voltmeter, shunt, return_node, (.05, .04, 0.), (1.30, .04, 0.))
    shunt_joint = f"{shunt}:joint"
    return_joint = f"{return_node}:joint"
    joints = {shunt_joint: (-.34, 1.24, 0.), return_joint: (1.84, .04, 0.)}
    coordinates = ports | joints
    order = [(part, False) for part in (source, ammeter, resistor, voltmeter)]
    solids = {}
    for part, _ in order:
        a, b = (ports[f"{part.id}:{pin}"] for pin in ("p", "n"))
        if part == source and spec.waveform == "dc":
            body = cadkit.box(.63, .68, .32, (-2.25, 0, 0))
            leads = [cadkit.tube([(-2.25, point[1] * .53, 0.), point], .065) for point in (a, b)]
            solid = cadkit.union(body, *leads)
        else:
            solid = component_solid(part.kind, a, b)
        validate_solid(solid, part.id, [a, b])
        solids[part.id] = solid

    def port(part, node):
        return next(key for key in (f"{part.id}:p", f"{part.id}:n") if nodes[key] == node)

    paths = [
        (port(source, hot), port(ammeter, hot), [(-2.25, 1.24, 0.)]),
        (port(ammeter, shunt), shunt_joint, []),
        (port(resistor, shunt), shunt_joint, []),
        (port(voltmeter, shunt), shunt_joint, [(-.34, .04, 0.)]),
        (port(resistor, return_node), return_joint, [(1.84, 1.24, 0.)]),
        (port(voltmeter, return_node), return_joint, []),
        (port(source, return_node), return_joint, [(-2.25, -1.24, 0.), (1.84, -1.24, 0.)]),
    ]
    routes = []
    wires = {}
    for index, (a, b, bends) in enumerate(paths, 1):
        key = f"circuit-wire-{index}"
        path = [coordinates[a], *bends, coordinates[b]]
        wire = routed_wire(path, .042)
        validate_solid(wire, key, [coordinates[a], coordinates[b]])
        if len(wire.decompose()) != 1:
            raise AssemblyError("Wire path has disconnected geometry.")
        for part_id, solid in solids.items():
            if (wire ^ solid).volume() > (.001 if part_id in (a.split(":")[0], b.split(":")[0]) else 1e-7):
                raise AssemblyError(f"Wire {key} intersects {part_id} outside its terminal.")
        for route in routes:
            overlap = wire ^ wires[route["id"]]
            shared = {a, b} & {route["from"], route["to"]}
            if shared:
                overlap -= cadkit.sphere(.15, coordinates[next(iter(shared))])
            if overlap.volume() > 1e-7:
                raise AssemblyError(f"Wire {key} contacts a different route away from its junction.")
        wires[key] = wire
        routes.append({"id": key, "from": a, "to": b, "points": path})
    return order, ports, solids | wires, routes, joints
