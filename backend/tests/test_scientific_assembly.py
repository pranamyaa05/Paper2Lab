import base64
import json
import struct

import pytest

from app.agents.reconstruction import ConstructionPlan, ReconstructionAgent, make_circuit_result, recover_meter_reading
from app.agents.scientific_assembly import CircuitInterpretation, NeedsConfirmation, compile_series, validate_series
from app.agents.sandbox import CodeError, validate_cad_program


PAIR = ("L1:n", "V1:n")


def circuit_plan(status="clear"):
    names = {"V1": "AC voltage source", "R1": "Resistor", "L1": "Inductor", "wire": "Connecting wire"}
    return {
        "inventory": list(names.values()), "title": "RL Series Circuit", "subject": "physics", "concept": "AC series RL",
        "summary": "Three components in a series loop.", "intro": "Explore the circuit.", "inferred": [],
        "observed_relationships": ["One source, resistor and inductor connected in series."],
        "parts": [{"id": key, "name": name, "covers": name, "short": name, "narration": name, "color": "#778899",
                   "bbox": {"x": .1, "y": .2, "width": .3, "height": .4}} for key, name in names.items()],
        "code": "series_assembly([])",
        "circuit": {
            "version": "series-assembly-1", "status": status, "waveform": "sine",
            "evidence": "Confirm the return wire from L1 to V1." if status == "missing_connection" else "One AC series loop.",
            "components": [{"id": "V1", "kind": "voltage_source"}, {"id": "R1", "kind": "resistor"}, {"id": "L1", "kind": "inductor"}],
            "connections": [("V1:p", "R1:p"), ("R1:n", "L1:p")] + ([PAIR] if status == "clear" else []),
            **({"suggested_connection": PAIR} if status == "missing_connection" else {}),
        },
    }


def test_series_compiles_named_ports_and_valid_export():
    result = make_circuit_result(ConstructionPlan.model_validate(circuit_plan()), {}, None)
    spec = result["spec"]
    assert result["validation"]["scientificReview"] == "validated_series_topology"
    assert result["meta"]["watertight"] and not result["meta"]["reviewed"]
    assembly = spec["assembly"]
    assert {item["type"] for item in assembly["components"]} == {"voltage_source", "resistor", "inductor"}
    for route in assembly["wires"]:
        assert route["points"][0] == assembly["terminals"][route["from"]]
        assert route["points"][-1] == assembly["terminals"][route["to"]]
    data = base64.b64decode(spec["model"].split(",")[1])
    length, tag = struct.unpack_from("<II", data, 12)
    gltf = json.loads(data[20:20 + length])
    assert tag == 0x4E4F534A
    assert {node["extras"]["partId"] for node in gltf["nodes"] if "mesh" in node} == {
        "V1", "R1", "L1", "circuit-wire-1", "circuit-wire-2", "circuit-wire-3", "circuit-source-symbol",
        "circuit-band-2-1", "circuit-band-2-2", "circuit-band-2-3", "circuit-band-2-4",
    }


@pytest.mark.parametrize("redundant_layout", [False, True])
def test_unsupported_lamp_routes_visible_terminals_without_a_solver(redundant_layout):
    import asyncio

    raw = circuit_plan()
    raw.update(code=None, title="Lamp and switch", inventory=["Battery", "Light bulb", "Switch", "Connecting wire"])
    for part, name in zip(raw["parts"], raw["inventory"]):
        part.update(name=name, covers=name)
    raw["circuit"].update(
        version="circuit-network-1", waveform="dc",
        components=[{"id": "V1", "kind": "voltage_source"}, {"id": "R1", "kind": "resistor"},
                    {"id": "L1", "kind": "switch", "closed": False}],
        connections=[("V1:p", "wire:1"), ("wire:1", "R1:1"), ("R1:2", "wire:2"), ("wire:2", "L1:1"), ("L1:2", "V1:n")],
    )
    if redundant_layout:
        raw["circuit"]["components"][1]["kind"] = "lamp"
        raw["circuit"]["connections"] = [("V1:p", "R1:p"), ("R1:n", "L1:p"), ("L1:n", "V1:n")]
        raw["layout"] = {
            "components": [{"id": part["id"], "kind": "body"} for part in raw["parts"]],
            "relations": [{"kind": "connect", "source": "V1", "target": "R1"}],
        }

    class Vision:
        async def json(self, task, payload, parts, schema=None):
            assert payload["attempt"] == 0
            return raw, {"model": "fixture"}

    result = asyncio.run(ReconstructionAgent(Vision()).build_from_image("sample", None, False))
    assert result["validation"]["simulation"] == "unavailable"
    assert "assembly" not in result["spec"]
    model = base64.b64decode(result["spec"]["model"].partition(",")[2])
    length, _ = struct.unpack_from("<II", model, 12)
    document = json.loads(model[20:20 + length])
    extras = {node["extras"]["partId"]: node["extras"] for node in document["nodes"] if "mesh" in node}
    assert extras["R1"]["componentType"] == "lamp"
    terminals = {f"{id}:{pin}": value for id, node in extras.items() for pin, value in node.get("terminals", {}).items()}
    wires = [part for part in extras.values() if "wireFrom" in part]
    assert len(wires) == 3
    assert all(wire["path"][0] == terminals[wire["wireFrom"]] and wire["path"][-1] == terminals[wire["wireTo"]] for wire in wires)


def test_led_ground_is_one_node_and_uses_matching_component_assets():
    import asyncio
    from app.agents.asset_processing import read_glb

    raw = circuit_plan()
    raw.update(code=None, title="Grounded LED circuit",
               inventory=["9V battery", "Resistor", "Light Emitting Diode", "Ground", "Connecting wires"])
    for part, name in zip(raw["parts"], raw["inventory"]):
        part.update(name=name, covers=name)
    raw["parts"][-1]["id"] = "GND"
    raw["circuit"].update(
        waveform="dc",
        components=[{"id": "V1", "kind": "voltage_source"}, {"id": "R1", "kind": "resistor"}, {"id": "L1", "kind": "lamp"}],
        connections=[("V1:p", "R1:p"), ("R1:n", "L1:p"), ("L1:n", "GND:p"), ("GND:n", "V1:n")],
    )
    raw["layout"] = {
        "components": [{"id": part["id"], "kind": part["name"], "builder": "tube"} for part in raw["parts"]],
        "relations": [{"kind": "connect", "source": "V1", "target": "R1"}],
    }

    class Vision:
        async def json(self, task, payload, parts, schema=None):
            assert payload["attempt"] == 0
            return raw, {"model": "fixture"}

    result = asyncio.run(ReconstructionAgent(Vision()).build_from_image("sample", None, False))
    document, _ = read_glb(base64.b64decode(result["spec"]["model"].partition(",")[2]))
    extras = {node["extras"]["partId"]: node["extras"] for node in document["nodes"] if "mesh" in node}
    assert [extras[id]["assetId"] for id in ("V1", "R1", "L1", "GND")] == ["battery", "resistor", "led", "ground"]
    ground = extras["GND"]["terminals"]["ground"]
    assert ground in [extras["V1"]["terminals"]["n"], extras["L1"]["terminals"]["n"]]
    assert "assembly" not in result["spec"] and result["validation"]["simulation"] == "unavailable"


def test_deterministic_repair_rebuilds_only_bad_route():
    model = CircuitInterpretation.model_validate(circuit_plan()["circuit"])
    _, ports, baseline, routes, _ = compile_series(model, {"V1", "R1", "L1"}, None)
    proposals = [(route["from"], route["to"], route["points"][:]) for route in routes]
    bad = proposals[0][2][0]
    proposals[0][2][0] = (bad[0], bad[1] + .12, bad[2])
    _, _, repaired, final, fixes = compile_series(model, {"V1", "R1", "L1"}, f"series_assembly({proposals!r})")
    assert repaired["L1"].num_tri() == baseline["L1"].num_tri()
    assert final == routes and len(fixes) == 1 and "circuit-wire-1" in fixes[0]
    assert final[0]["points"][0] == ports[final[0]["from"]]


def test_unconfirmed_and_ambiguous_connections_never_produce_glb():
    missing = ConstructionPlan.model_validate(circuit_plan("missing_connection"))
    with pytest.raises(NeedsConfirmation, match="Confirm"):
        make_circuit_result(missing, {}, None)
    with pytest.raises(NeedsConfirmation):
        make_circuit_result(missing, {}, ("wrong:p", "wrong:n"))
    result = make_circuit_result(missing, {}, PAIR)
    assert result["interpretation"]["circuit"]["status"] == "missing_connection"
    assert "confirmed by the student" in result["validation"]["repairs"][0]
    ambiguous = ConstructionPlan.model_validate(circuit_plan("ambiguous"))
    with pytest.raises(NeedsConfirmation):
        make_circuit_result(ambiguous, {}, PAIR)


def test_duplicate_or_branched_terminal_is_rejected():
    raw = circuit_plan()["circuit"]
    raw["connections"][1] = ("V1:p", "L1:p")
    with pytest.raises(NeedsConfirmation, match="duplicated"):
        validate_series(CircuitInterpretation.model_validate(raw), {"V1", "R1", "L1"})


@pytest.mark.parametrize("parallel", [False, True])
def test_large_netlists_keep_all_components_and_connected_ports(parallel):
    raw = circuit_plan()
    components = [{"id": "V1", "kind": "voltage_source", "value_si": 9}]
    components += [{"id": f"R{i}", "kind": "resistor", "value_si": 100} for i in range(1, 8)]
    raw["parts"] = [{**raw["parts"][1], "id": p["id"], "name": p["id"], "covers": p["id"]} for p in components]
    raw["inventory"] = [p["id"] for p in components]
    series_links = [(f"{p['id']}:n", f"{q['id']}:p") for p, q in zip(components, components[1:] + components[:1])]
    parallel_links = [(f"V1:{pin}", f"R{i}:{pin}") for i in range(1, 8) for pin in ("p", "n")]
    raw["circuit"].update(components=components, connections=parallel_links if parallel else series_links, waveform="dc")
    result = make_circuit_result(ConstructionPlan.model_validate(raw), {}, None)
    assembly = result["spec"]["assembly"]
    assert len(assembly["components"]) == 8
    assert len(assembly["wires"]) > 7
    assert set(item["id"] for item in assembly["components"]) <= {p["id"] for p in result["spec"]["parts"]}
    coordinates = {**assembly["terminals"], **assembly.get("junctions", {})}
    for wire in assembly["wires"]:
        assert wire["points"][0] == coordinates[wire["from"]]
        assert wire["points"][-1] == coordinates[wire["to"]]
    if parallel:
        assert result["validation"]["scientificReview"] == "validated_network_topology"
        for i in range(1, 8):
            for pin in ("p", "n"):
                assert assembly["nodes"][f"R{i}:{pin}"] == assembly["nodes"][f"V1:{pin}"]


def test_restricted_toolkit_accepts_geometry_and_rejects_dynamic_code():
    validate_cad_program('def build():\n    part = vessel(.5, 1)\n    return {"beaker": part}')
    with pytest.raises(CodeError, match="Only simple"):
        validate_cad_program('def build():\n    for i in range(3):\n        part = box(1, 1, 1)\n    return {"beaker": part}')


def test_optional_local_vision_uses_same_assembly_validation():
    import asyncio
    from app.agents.reconstruction import ReconstructionAgent
    from app.core.gemini import GeminiBusy
    import cv2
    import numpy as np

    class BusyProvider:
        enabled = True

        async def json(self, *args, **kwargs):
            raise GeminiBusy("test outage")

    class Adapter:
        async def recognize(self, image_b64, *, prompt, schema):
            assert image_b64 and "circuit" in schema["properties"]
            return circuit_plan(), {"model": "test-adapter"}

    ok, image = cv2.imencode(".png", np.full((16, 16, 3), 240, np.uint8))
    assert ok
    result = asyncio.run(ReconstructionAgent(BusyProvider(), Adapter()).from_image(base64.b64encode(image).decode()))
    assert result["meta"]["recognitionProvider"] == "local"
    assert result["validation"]["scientificReview"] == "validated_series_topology"


def meter_plan():
    """Terminal evidence from the previously rejected Gemini reading."""
    names = {"battery": "Battery", "ammeter_A": "Ammeter", "resistor_R": "Resistor", "voltmeter_V": "Voltmeter"}
    raw = circuit_plan()
    raw.update(
        title="Simple DC Circuit with Ammeter and Voltmeter", inventory=[*names.values(), "Connecting wires"], code=None,
        observed_relationships=["Ammeter is in series with the battery and resistor.", "Voltmeter is in parallel with the resistor."],
        parts=[{**raw["parts"][0], "id": key, "name": name, "covers": name} for key, name in names.items()],
        circuit={
            "version": "circuit-network-1", "status": "clear", "waveform": "dc",
            "evidence": "The ammeter is in series and the voltmeter bridges the resistor leads.",
            "components": [{"id": key, "kind": kind} for key, kind in zip(names, ("voltage_source", "ammeter", "resistor", "voltmeter"))],
            "connections": [("battery:p", "ammeter_A:n"), ("ammeter_A:p", "resistor_R:n"), ("resistor_R:p", "battery:n"),
                            ("voltmeter_V:p", "resistor_R:p"), ("voltmeter_V:n", "resistor_R:n")],
        },
    )
    return raw


@pytest.mark.parametrize("legacy", [False, True])
def test_meter_assembly_preserves_terminal_nodes_and_exports_seven_continuous_wires(legacy):
    raw = meter_plan()
    if legacy:
        raw["circuit"]["version"] = "series-assembly-1"
        for part in raw["circuit"]["components"]:
            if part["kind"] in ("ammeter", "voltmeter"):
                part["kind"] = "resistor"
        raw = recover_meter_reading(raw)
    result = make_circuit_result(ConstructionPlan.model_validate(raw), {}, None)
    assert result["validation"]["scientificReview"] == "validated_network_topology"
    assembly = result["spec"]["assembly"]
    nodes = assembly["nodes"]
    assert nodes["battery:p"] == nodes["ammeter_A:n"]
    assert nodes["ammeter_A:p"] == nodes["resistor_R:n"] == nodes["voltmeter_V:n"]
    assert nodes["battery:n"] == nodes["resistor_R:p"] == nodes["voltmeter_V:p"]
    assert len(set(nodes.values())) == 3
    expected_types = {"battery": "voltage_source", "ammeter_A": "ammeter", "resistor_R": "resistor", "voltmeter_V": "voltmeter"}
    binary = base64.b64decode(result["spec"]["model"].split(",")[1])
    size, tag = struct.unpack_from("<I4s", binary, 12)
    assert tag == b"JSON" and result["meta"]["watertight"]
    meshes = {node["name"]: node["extras"] for node in json.loads(binary[20:20 + size])["nodes"] if "mesh" in node}
    assert {key: meshes[key]["componentType"] for key in expected_types} == expected_types
    assert len(assembly["junctions"]) == 2 and len(assembly["wires"]) == 7
    points = assembly["terminals"] | assembly["junctions"]
    for wire in assembly["wires"]:
        assert wire["points"][0] == points[wire["from"]] and wire["points"][-1] == points[wire["to"]]
        assert meshes[wire["id"]]["path"] == wire["points"]


@pytest.mark.parametrize("fault, diagnostic", [
    ("branched", "validated_network_topology"),
    ("invalid", "invalid_circuit"),
    ("ambiguous", "confirmation_required"),
])
def test_circuit_science_flag_gates_simulation_but_not_sandboxed_cad(monkeypatch, fault, diagnostic):
    import asyncio
    import cv2
    import numpy as np
    from app.agents.reconstruction import ReconstructionAgent

    raw = meter_plan()
    if fault == "branched":
        raw["circuit"]["connections"][-2:] = [("voltmeter_V:p", "battery:p"), ("voltmeter_V:n", "battery:n")]
    elif fault == "invalid":
        raw["circuit"]["connections"].append(("battery:p", "battery:n"))
    else:
        raw["circuit"]["status"] = "ambiguous"
    raw["code"] = """def build():
    battery = box(.5, .7, .25, (-1.5, 0, 0))
    ammeter = cylinder(.3, .18, "z", (0, 1, 0))
    resistor = box(.75, .25, .18, (1.5, 0, 0))
    voltmeter = cylinder(.3, .18, "z", (0, -1, 0))
    return {"battery": battery, "ammeter_A": ammeter, "resistor_R": resistor, "voltmeter_V": voltmeter}
"""
    raw["inventory"].remove("Connecting wires")
    sizes = {"battery": [.5, .7, .25], "ammeter_A": [.6, .6, .18], "resistor_R": [.75, .25, .18], "voltmeter_V": [.6, .6, .18]}
    offsets = {"ammeter_A": [1.5, 1, 0], "resistor_R": [3, 0, 0], "voltmeter_V": [1.5, -1, 0]}
    raw["layout"] = {
        "components": [{"id": id, "kind": id, "builder": "cad", "size": size} for id, size in sizes.items()],
        "relations": [{"kind": "position", "source": id, "target": "battery", "offset": offset}
                      for id, offset in offsets.items()],
    }

    class Provider:
        enabled = True

        async def json(self, task, payload, parts, schema=None):
            if "componentBatch" in payload:
                return {"components": [{"id": id, "setup": [], "expression": f"box({', '.join(map(str, sizes[id]))})"}
                                       for id in payload["componentBatch"]]}, {"model": "test-adapter"}
            return raw, {"model": "test-adapter"}

    ok, image = cv2.imencode(".png", np.full((16, 16, 3), 240, np.uint8))
    assert ok
    encoded = base64.b64encode(image).decode()
    agent = ReconstructionAgent(Provider())
    monkeypatch.setenv("STRICT_SCIENTIFIC_VALIDATION", "true")
    strict = asyncio.run(agent.from_image(encoded))
    if fault == "branched":
        assert strict["validation"]["scientificReview"] == diagnostic
        assert strict["validation"]["simulation"] == "solver"
        assert strict["spec"]["assembly"]["nodes"]["voltmeter_V:p"] == strict["spec"]["assembly"]["nodes"]["battery:p"]
        return
    if fault == "ambiguous":
        assert strict["mode"] == "confirmation" and strict["validation"]["scientificReview"] == diagnostic
    else:
        assert strict["mode"] == "generic" and strict["validation"]["scientificDiagnostic"] == diagnostic
        assert strict["validation"]["simulation"] == "unavailable"
    monkeypatch.setenv("STRICT_SCIENTIFIC_VALIDATION", "false")
    optional = asyncio.run(agent.from_image(encoded))
    assert optional["validation"]["scientificReview"] == "unverified_circuit"
    assert optional["validation"]["scientificDiagnostic"] == diagnostic
    assert optional["interpretation"]["circuit"]["connections"] == [list(pair) for pair in raw["circuit"]["connections"]]
    assert optional["spec"]["model"].startswith("data:model/gltf-binary;base64,")
    assert "electrical simulation is unavailable" in optional["note"]
    assert "assembly" not in optional["spec"]

    if fault == "unsupported":
        from app.agents.reconstruction import ReconstructionError
        raw["code"] = "import math\n" + raw["code"]
        with pytest.raises(ReconstructionError, match="Your code was rejected"):
            asyncio.run(ReconstructionAgent(Provider()).from_image(encoded))


def test_bulb_and_switch_series_circuit_builds_transparent_bulb_and_solver_assembly():
    raw = circuit_plan()
    raw.update(
        title="Switch and Bulb DC Circuit",
        inventory=["DC battery", "Glass Bulb", "Switch", "Connecting wire", "wire_return", "wire_branch_1"],
    )
    for part, name in zip(raw["parts"], raw["inventory"]):
        part.update(name=name, covers=name)
    raw["circuit"].update(
        waveform="dc",
        components=[
            {"id": "V1", "kind": "voltage_source", "value_si": 9},
            {"id": "R1", "kind": "bulb", "value_si": 60},
            {"id": "L1", "kind": "switch", "closed": False},
        ],
    )
    result = make_circuit_result(ConstructionPlan.model_validate(raw), {}, None)
    assert result["validation"]["simulation"] == "solver"
    by_id = {c["id"]: c for c in result["spec"]["assembly"]["components"]}
    assert by_id["R1"]["type"] == "bulb"
    assert by_id["R1"]["parameters"]["resistanceOhms"] == 60
    assert by_id["L1"]["type"] == "switch"
    assert by_id["L1"]["parameters"]["closed"] is False
    parts_by_id = {p["id"]: p for p in result["spec"]["parts"]}
    assert parts_by_id["R1"]["opacity"] == pytest.approx(0.35)


def test_open_blade_status_is_recovered_only_with_both_external_wires():
    from app.agents.scientific_assembly import CircuitInterpretation, recover_open_switch_status

    raw = circuit_plan()["circuit"]
    raw.update(status="missing_connection", waveform="dc",
               evidence="The switch S1 is open, creating a break in the loop.")
    raw["components"][2].update(kind="switch", closed=False)
    full = CircuitInterpretation.model_validate(raw)
    expected = {part.id for part in full.components}
    assert recover_open_switch_status(full, expected).status == "clear"
    incomplete = full.model_copy(update={"connections": full.connections[:-1]})
    assert recover_open_switch_status(incomplete, expected).status == "missing_connection"
