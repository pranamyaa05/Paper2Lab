import asyncio
import base64
import json
import struct

import pytest

from app.agents.asset_processing import refine_glb
from app.agents.cadkit import sphere
from app.agents.component_library import between_terminals, catalog, load_component
from app.agents.component_assembly import (ComponentLayout, SpatialAssemblyError, component_program, component_requirements, resolve_builders,
                                           standard_solid, validated_cad)
from app.agents.reconstruction import (ConstructionPlan, ReconstructionAgent, infer_facing_contacts, prepare_motion,
                                       split_grouped_inventory, validate_recognized_plan)
from app.agents.sandbox import CodeError, validate_cad_program
from app.core.efficiency import Efficiency


def apparatus():
    def part(id, x, y):
        return {"id": id, "name": id.title(), "covers": id, "short": "", "narration": "",
                "bbox": {"x": x, "y": y, "width": .17, "height": .14}, "color": "#77aadd"}

    parts = [part("base", .12, .60), part("holder", .12, .35), part("fixture", .70, .42), part("lead", .4, .38)]
    return {
        "title": "Bench apparatus", "subject": "other", "inventory": [p["id"] for p in parts], "concept": "Placement",
        "summary": "", "intro": "", "inferred": [], "parts": parts,
        "layout": {"components": [
            {"id": "base", "kind": "baseplate", "builder": "panel", "size": [1.0, .2, .8]},
            {"id": "holder", "kind": "tapered holder", "size": [.6, .85, .6],
             "anchors": [{"id": "port", "point": [0, .425, 0]}]},
            {"id": "fixture", "kind": "round fixture", "builder": "sphere", "size": [.5, .5, .5],
             "anchors": [{"id": "port", "point": [-.25, 0, 0]}]},
            {"id": "lead", "kind": "round connector", "builder": "tube", "size": [1, .055, .055],
             "anchors": [{"id": "start", "point": [-.5, 0, 0]}, {"id": "end", "point": [.5, 0, 0]}]},
        ], "relations": [
            {"kind": "support", "source": "holder", "target": "base"},
            {"kind": "connect", "source": "lead", "target": "holder", "anchor": "start", "target_anchor": "port"},
            {"kind": "connect", "source": "lead", "target": "fixture", "anchor": "end", "target_anchor": "port"},
        ]},
    }


def nodes(model):
    data = base64.b64decode(model.split(",")[1])
    size = struct.unpack_from("<I", data, 12)[0]
    return {node["extras"]["partId"]: node["extras"] for node in json.loads(data[20:20 + size])["nodes"] if "mesh" in node}


def test_component_cad_repairs_only_missing_body_then_reuses_checked_geometry(tmp_path):
    calls = []

    class Provider:
        eff = Efficiency(tmp_path, 8)

        async def json(self, task, payload, parts, schema=None):
            if "componentBatch" in payload:
                calls.append(payload["componentBatch"])
                return {"components": [{"id": "holder", "setup": ["import os"] if len(calls) == 1 else [],
                                        "expression": "cylinder(.3,.85,r2=.15)"}]}, {"model": "fixture"}
            return apparatus(), {"model": "fixture"}

    async def run():
        agent = ReconstructionAgent(Provider())
        result = await agent.build_from_image("sample-image", None, False)
        assert result["validation"]["repairs"][0].startswith("Repaired holder")
        assert result["meta"]["constraintsChecked"] == 3
        document = nodes(result["spec"]["model"])
        assert set(document) == {"base", "holder", "fixture", "lead"}
        assert document["lead"]["terminals"]["start"] == document["holder"]["terminals"]["port"]
        assert document["lead"]["terminals"]["end"] == document["fixture"]["terminals"]["port"]
        new = await agent.build_from_image("different-image", None, False)
        assert new["spec"]["model"] == result["spec"]["model"]

    asyncio.run(run())
    assert [set(call) for call in calls] == [{"holder"}, {"holder"}]
    assert calls[1]["holder"]["repair"] != "supply geometry"


def test_generic_replacement_reuses_other_parts_and_keeps_revision_on_rejection(tmp_path):
    calls = []

    class Provider:
        eff = Efficiency(tmp_path, 8)

        async def json(self, task, payload, parts, schema=None):
            if "replacementReview" in payload:
                if payload["replacementReview"]["requested"] == "unrelated organ":
                    return {"compatible": False, "reason": "It would remove the holder.", "features": []}, {"model": "fixture"}
                return {"compatible": True, "reason": "Fits the same support", "builder": "cad", "features": ["rim collar"]}, {"model": "fixture"}
            if "componentBatch" in payload:
                calls.append(payload["componentBatch"])
                return {"components": [{"id": "holder", "setup": [],
                                        "expression": "union(cylinder(.24,.85),torus(.24,.06,at=(0,.25,0)))"}]}, {"model": "fixture"}
            return apparatus(), {"model": "fixture"}

    async def run():
        agent = ReconstructionAgent(Provider())
        source = await agent.build_from_image("sample-image", None, False)
        revision = source["spec"]["componentAssemblyId"]
        agent.retain(("test", revision), source)
        changed = await agent.replace_assembled_component(revision, "holder", "clamping collar")
        assert changed["replacement"] == "Clamping collar"
        assert changed["spec"]["componentAssemblyId"] != revision
        assert next(part for part in changed["spec"]["parts"] if part["id"] == "holder")["name"] == "Clamping collar"
        assert changed["spec"]["model"] != source["spec"]["model"]
        with pytest.raises(Exception, match="remove the holder"):
            await agent.replace_assembled_component(changed["spec"]["componentAssemblyId"], "holder", "unrelated organ")
        assert agent.completed[("test", revision)] is source

    asyncio.run(run())
    assert [set(request) for request in calls] == [{"holder"}, {"holder"}]


def test_unmet_spatial_support_is_reported():
    original = apparatus()
    original["layout"]["components"][1]["builder"] = "panel"
    original["parts"][1]["bbox"]["x"] = .75
    plan = ConstructionPlan.model_validate(original)
    with pytest.raises(SpatialAssemblyError, match="supporting surface"):
        asyncio.run(ReconstructionAgent(object()).build_component_layout(plan))


def test_only_finite_literal_cad_repetitions_are_expanded_before_sandbox_validation():
    good = "union(*[move(box(.2,.2,.2), x, 0, 0) for x in [-.3, .3]])"
    source = component_program({"setup": [], "expression": good})
    assert " for " not in source and source.count("move(") == 2
    validate_cad_program(source)
    for expression in [good.replace("[-.3, .3]", "range(2)"), good.replace("box(.2,.2,.2)", "open('localfile')")]:
        with pytest.raises(CodeError):
            validate_cad_program(component_program({"setup": [], "expression": expression}))


def test_round_cavity_accepts_real_cadquery_bore_and_rejects_solid_body():
    pytest.importorskip("cadquery")
    raw = apparatus()
    raw["parts"] = raw["parts"][:1]
    raw["inventory"] = ["base"]
    raw["layout"] = {"components": [{
        "id": "base", "kind": "open vessel", "size": [.42, .45, .42], "outline": "round",
        "cavity": True, "cavity_bounds": [[-.185, -.18, -.185], [.185, .219, .185]],
    }]}
    plan = ConstructionPlan.model_validate(raw)
    requirement = component_requirements(plan.layout, plan.parts)["base"]
    assert requirement["local_frame"]["up"] == "+Y"
    def program(expression):
        return component_program({"setup": [], "expression": expression})
    assert validated_cad(program("cq_bore(cq_round(.21,.45),.19,.41)"), requirement).num_tri() > 200
    with pytest.raises(SpatialAssemblyError, match="empty cavity"):
        validated_cad(program("box(.42,.45,.42)"), requirement)


def test_existing_unambiguous_face_attachment_gets_canonical_ports():
    raw = apparatus()
    raw["layout"]["relations"][0] = {"kind": "attach", "source": "holder", "target": "base"}
    plan = ConstructionPlan.model_validate(infer_facing_contacts(raw))
    relation = plan.layout.relations[0]
    assert (relation.anchor, relation.target_anchor) == ("bottom", "top")
    assert next(anchor for anchor in plan.layout.components[1].anchors if anchor.id == "bottom").point == (0, -.425, 0)
    assert plan.inferred


def test_blender_launch_failure_preserves_the_validated_asset(tmp_path):
    source = b"validated GLB"
    assert refine_glb(source, {"parts": {}, "motions": {}}, str(tmp_path / "missing-blender.exe")) == (
        source, {"assetRefinement": "base_glb"}
    )


def test_round_profile_and_rotation_use_the_declared_axis():
    disc = standard_solid("disc", (2, 2, .1), {})
    assert disc.volume() == pytest.approx(.1 * 3.14159, rel=.015)
    assert (disc ^ sphere(.03, (.8, .8, 0))).is_empty()
    raw = apparatus()
    raw["parts"][0]["motion"] = {"type": "rotate", "axis": "z", "amplitude": "2 * t", "pivot": [0, 0, 0]}
    raw["layout"]["relations"].append({"kind": "align", "source": "holder", "target": "base"})
    plan = ConstructionPlan.model_validate(infer_facing_contacts(raw))
    assert plan.layout.relations[-1].axis == "z"
    motion, report = prepare_motion(plan, 1, [0, 0, 0])
    assert motion["motions"]["base"]["type"] == "spin"
    assert motion["motions"]["base"]["speed"] == "2"
    assert not report.repairs


def test_unambiguous_straight_tube_gains_endpoints_and_closed_path_uses_cad():
    layout = ComponentLayout.model_validate({"components": [
        {"id": "line", "kind": "straight rod", "builder": "tube", "size": [1, .06, .06]},
        {"id": "loop", "kind": "circular loop", "builder": "tube", "size": [1, 1, .04]},
    ]})
    line, loop = layout.components
    assert [anchor.point for anchor in line.anchors] == [(-.5, 0, 0), (.5, 0, 0)]
    assert loop.builder == "cad"


def test_stock_test_tube_reuses_a_hollow_glb_without_cad_requests():
    raw = apparatus()
    raw.update(parts=raw["parts"][:1], inventory=["base"], subject="chemistry")
    raw["parts"][0]["name"] = "Test tube"
    raw["layout"] = {"components": [{
        "id": "base", "kind": "test_tube", "builder": "tube", "size": [.42, 1.2, .42],
        "features": ["rounded_bottom", "open_top"],
    }]}
    plan = validate_recognized_plan(raw)
    model, _, _ = asyncio.run(ReconstructionAgent(object()).build_component_layout(plan))
    assert nodes(model)["base"]["assetId"] == "test-tube"
    tube = load_component("test-tube")
    assert (tube ^ sphere(.07, (0, .3, 0))).is_empty()
    assert (tube ^ sphere(.06, (0, -.57, 0))).volume() > 0


def test_library_glbs_are_closed_and_straight_wire_reaches_its_ports():
    assert {"resistor", "inductor", "capacitor", "wire", "battery", "test-tube", "conical-flask", "lab-tripod", "wire-gauze"} <= catalog().keys()
    assert all(load_component(asset_id).volume() > 0 for asset_id in catalog())
    ports = [(-.8, 0, .1), (.8, .4, .3)]
    wire = between_terminals("wire", *ports, radius=.025)
    assert all((wire ^ sphere(.035, port)).volume() > 1e-7 for port in ports)


def test_grouped_repeated_parts_run_through_restricted_cad_without_rereading_inventory(monkeypatch):
    monkeypatch.setenv("GEMINI_GEOMETRY_REVIEW", "false")
    raw = apparatus()
    names = ["Observation marker on the left mounting point", "Observation marker on the right mounting point"]
    first = {**raw["parts"][0], "covers": ", ".join(names)}
    holder = raw["parts"][1]
    raw.update(parts=[first, holder], inventory=[*names, holder["covers"]], layout=None, subject="chemistry")
    seen = []

    class Vision:
        async def json(self, task, payload, parts, schema=None):
            seen.append(payload)
            if "groupGeometry" not in payload:
                return raw, {"model": "fixture"}
            assert payload["groupGeometry"]["grouped_ids"] == ["base", "base-2"]
            position = ".55" if "correction" in payload else "-.55"
            if "correction" in payload:
                assert "same object listed twice" in payload["correction"]
            return {
                "code": ('def build():\n    return {"base": sphere(.22, (-.55,0,0)), "base-2": sphere(.22, (' + position + ',0,0)), '
                         '"holder": box(1.4,.1,.35, at=(0,-.3,0))}'),
                "placements": [
                    {"id": "base", "bbox": {"x": .2, "y": .2, "width": .1, "height": .1}},
                    {"id": "base-2", "bbox": {"x": .6, "y": .2, "width": .1, "height": .1}},
                    {"id": "holder", "bbox": holder["bbox"]},
                ],
            }, {"model": "fixture"}

    result = asyncio.run(ReconstructionAgent(Vision()).build_from_image("sample", None, False))
    assert result["meta"]["geometryMode"] == "grouped_cad"
    assert set(nodes(result["spec"]["model"])) == {"base", "base-2", "holder"}
    assert len(seen) == 3


def test_colored_point_group_uses_observed_count_and_discrete_source_boxes():
    import cv2
    import numpy as np

    image = np.full((350, 350, 3), 248, np.uint8)
    for position in [(115, 95), (170, 145), (210, 190)]:
        cv2.circle(image, position, 8, (215, 96, 42), -1)
    cv2.circle(image, (155, 190), 8, (42, 96, 215), -1)
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    raw = apparatus()
    raw.update(inventory=["spots"], inferred=["There are 5 spots."], parts=[{
        **raw["parts"][0], "covers": "spots", "color": "#2a60d7", "bbox": {"x": .2, "y": .2, "width": .55, "height": .42},
    }], layout={"components": [{"id": "base", "kind": "sphere", "features": ["individual_markers"]}]})
    expanded, grouped, _ = split_grouped_inventory(raw, base64.b64encode(encoded).decode())
    assert grouped == {"base", "base-2", "base-3"}
    assert expanded["inferred"] == []
    assert len({part["bbox"]["x"] for part in expanded["parts"]}) == 3


def test_containment_failure_repairs_only_the_generated_enclosure():
    raw = apparatus()
    raw["parts"] = raw["parts"][:2]
    raw["inventory"] = ["base", "holder"]
    raw["layout"] = {"components": [
        {"id": "base", "kind": "glass container", "size": [1.2, 1.4, 1.2], "cavity": True},
        {"id": "holder", "kind": "liquid", "size": [.94, .7, .94], "builder": "liquid"},
    ], "relations": [{"kind": "contain", "source": "holder", "target": "base"}]}
    calls = []

    class Provider:
        async def json(self, task, payload, parts, schema=None):
            request = payload["componentBatch"]
            calls.append(request)
            wall = .20 if len(calls) == 1 else .08
            return {"components": [{"id": "base", "setup": [], "expression": f"vessel(.6,1.4,{wall})"}]}, {"model": "fixture"}

    plan = ConstructionPlan.model_validate(raw)
    _, metrics, repairs = asyncio.run(ReconstructionAgent(Provider()).build_component_layout(plan))
    assert metrics["constraintsChecked"] == 1
    assert repairs == ["Repaired base: holder overlaps the walls of base"]
    assert [set(call) for call in calls] == [{"base"}, {"base"}]


def test_invalid_layout_repairs_geometry_without_renaming_the_recognized_parts():
    class Provider:
        async def json(self, task, payload, parts, schema=None):
            raw = apparatus()
            if "componentBatch" in payload:
                return {"components": [{"id": "holder", "setup": [], "expression": "cylinder(.3,.85)"}]}, {"model": "fixture"}
            if payload["attempt"] == 0:
                raw["layout"]["components"][-1]["anchors"] = []
                return raw, {"model": "fixture"}
            assert "inventory" not in schema["properties"]
            assert "A tube needs two named endpoint anchors" in parts[0]["text"]
            return {"layout": raw["layout"]}, {"model": "fixture"}

    result = asyncio.run(ReconstructionAgent(Provider()).build_from_image("sample-image", None, False))
    assert {part["id"] for part in result["spec"]["parts"]} == {"base", "holder", "fixture", "lead"}
    assert result["meta"]["constraintsChecked"] == 3


def test_mismatched_procedural_shape_resolves_to_cad():
    raw = apparatus()
    raw["parts"][0]["name"] = "Tripod stand"
    plan = ConstructionPlan.model_validate(raw)
    result = resolve_builders(plan.layout, plan.parts)
    assert result.components[0].builder == "cad" and result.components[0].kind == "Tripod stand"
    assert plan.layout.components[0].builder == "panel"


def test_named_local_face_is_derived_from_dimensions_but_arbitrary_ports_are_rejected():
    raw = apparatus()
    raw["layout"]["relations"][0].update(anchor="bottom", target_anchor="top")
    plan = ConstructionPlan.model_validate(raw)
    base = next(item for item in plan.layout.components if item.id == "base")
    assert base.anchors[0].point == (0, .1, 0)
    raw["layout"]["relations"][0]["target_anchor"] = "unidentifiedClamp"
    with pytest.raises(ValueError, match="unknown part or anchor"):
        ConstructionPlan.model_validate(raw)


def test_round_outline_without_anchors_or_cavity_allows_orbital_proportions():
    raw = apparatus()
    raw["parts"] = raw["parts"][:1]
    raw["inventory"] = ["orbits"]
    raw["parts"][0].update(id="p_orbits", name="Electron Orbits", covers="orbits")
    raw["layout"] = {"components": [{
        "id": "p_orbits", "kind": "orbital rings", "builder": "cad", "outline": "round", "size": [4.0, 4.0, 4.0],
    }]}
    plan = ConstructionPlan.model_validate(raw)
    requirement = component_requirements(plan.layout, plan.parts)["p_orbits"]
    assert requirement["strict_frame"] is False
    solid = validated_cad(component_program({"setup": [], "expression": "torus(1.6, 0.25, 'y')"}), requirement)
    assert solid.volume() > 0
