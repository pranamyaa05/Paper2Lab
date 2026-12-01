"""Exercise the upload-to-Manifold path with a deterministic Gemini stand-in."""
import base64
import copy
import json
import struct

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.agents.reconstruction import ConstructionPlan, build_model, ReconstructionError
from app.main import app


def plan():
    return {
        "inventory": ["shell", "vessel"],
        "title": "Hollow cell", "subject": "biology", "concept": "A cutaway model",
        "summary": "Simplified cell with inferred depth.", "intro": "Tap the shell or vessel.",
        "inferred": ["The diagram does not specify the back surface."],
        "parts": [
            {"id": "shell", "name": "Cell shell", "short": "A hollow wall", "narration": "The wall surrounds a cavity.",
             "bbox": {"x": 0.1, "y": 0.1, "width": 0.6, "height": 0.6}, "color": "#88cc99", "solid": "wall", "covers": "shell"},
            {"id": "vessel", "name": "Vessel", "short": "A curved path", "narration": "The path has full round depth.",
             "bbox": {"x": 0.7, "y": 0.2, "width": 0.2, "height": 0.6}, "color": "#cc8899", "solid": "path", "covers": "vessel"},
        ],
        "nodes": [
            {"id": "outer", "op": "ellipsoid", "size": [2, 2, 2]},
            {"id": "inner", "op": "ellipsoid", "size": [1.5, 1.5, 1.5]},
            {"id": "wall", "op": "subtract", "inputs": ["outer", "inner"]},
            {"id": "path", "op": "tube", "points": [[1, -0.5, 0], [1.1, 0.3, 0.2], [1.3, 0.7, 0.5]], "radius": 0.1},
        ],
    }


def test_source_image_to_named_solid_model(monkeypatch):
    calls = []

    async def fake_json(self, task, cache_payload, parts, schema=None):
        calls.append((task, parts, schema))
        proposal = plan()
        proposal["nodes"] = []
        proposal["layout"] = {"components": [
            {"id": "shell", "kind": "cell wall", "builder": "shell", "size": [2, 2, 2]},
            {"id": "vessel", "kind": "vessel", "builder": "tube", "size": [.14, 1.4, .14]},
        ], "relations": [{"kind": "position", "source": "vessel", "target": "shell", "offset": [1.5, 0, 0]}]}
        return proposal, {"model": "test-stub", "cached": False}

    monkeypatch.setattr("app.core.gemini.GeminiClient.json", fake_json)
    monkeypatch.setattr("app.core.gemini.GeminiClient.enabled", property(lambda self: True))
    ok, image = cv2.imencode(".png", np.full((32, 48, 3), 220, np.uint8))
    assert ok
    with TestClient(app) as client:
        response = client.post("/api/v1/diagram/analyze", json={
            "image": base64.b64encode(image).decode(), "mime": "image/png", "build_3d": True,
        })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["mode"] == "generic"
    assert result["meta"]["builder"] == "manifold3d"
    assert result["validation"]["scientificReview"] == "pending"
    assert calls[0][0] == "reconstruct"
    assert "layout" in calls[0][2]["properties"]
    assert "nodes" not in calls[0][2]["properties"]
    contents = base64.b64decode(result["spec"]["model"].split(",")[1])
    assert contents[:4] == b"glTF"
    size, kind = struct.unpack_from("<I4s", contents, 12)
    assert kind == b"JSON"
    document = json.loads(contents[20:20 + size])
    assert {node["extras"]["partId"] for node in document["nodes"] if "mesh" in node} == {"shell", "vessel"}


def test_component_generation_builds_and_reuses_sandboxed_body(monkeypatch):
    calls = []

    async def fake_json(self, task, cache_payload, parts, schema=None):
        calls.append(cache_payload["component"])
        return {"code": 'def build():\n    return {"body": cylinder(.18, 1.4, "x")}'}, {"model": "test-stub"}

    monkeypatch.setattr("app.core.gemini.GeminiClient.json", fake_json)
    monkeypatch.setattr("app.core.gemini.GeminiClient.enabled", property(lambda self: True))
    with TestClient(app) as client:
        first = client.post("/api/v1/component/model", json={"variant": "wirewound_rheostat"})
        second = client.post("/api/v1/component/model", json={"variant": "wirewound_rheostat"})
        unsupported = client.post("/api/v1/component/model", json={"variant": "unknown"})
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json() and first.json()["model"].startswith("data:model/gltf-binary;base64,")
    assert calls == ["wirewound_rheostat"] and unsupported.status_code == 422


def test_plan_rejects_forward_reference_and_bad_source_box():
    raw = plan()
    raw["nodes"][2]["inputs"] = ["outer", "path"]
    with pytest.raises(ValidationError, match="earlier nodes"):
        ConstructionPlan.model_validate(raw)
    raw = plan()
    raw["parts"][0]["bbox"] = {"x": 0.9, "y": 0, "width": 0.5, "height": 0.5}
    with pytest.raises(ValidationError, match="Invalid source-image"):
        ConstructionPlan.model_validate(raw)


def test_builder_rejects_an_erased_teaching_part():
    raw = copy.deepcopy(plan())
    raw["nodes"][1]["size"] = [3, 3, 3]
    with pytest.raises(ReconstructionError, match="empty or invalid"):
        build_model(ConstructionPlan.model_validate(raw))


def moving_plan():
    raw = plan()
    raw.update(subject="physics", params=[
        {"id": "v", "label": "Rope speed", "unit": "m/s", "min": 0, "max": 4, "step": 0.1, "value": 1},
        {"id": "r", "label": "Wheel radius", "unit": "m", "min": 0.2, "max": 1, "step": 0.05, "value": 0.5},
    ], equations=["omega = v / r"], readouts=[{"label": "Spin", "formula": "v / r", "unit": "rad/s"}])
    raw["parts"][0]["motion"] = {"type": "spin", "axis": "z", "pivot": [0, 0, 0], "speed": "v / r"}
    raw["parts"][1]["motion"] = {"type": "slide", "axis": "y", "pivot": [1.1, 0.3, 0.2], "speed": "v / r", "amplitude": "0.2"}
    return raw


def test_motion_formulas_are_validated_and_pivots_follow_the_model_scaling():
    from app.agents.reconstruction import prepare_motion

    parsed = ConstructionPlan.model_validate(moving_plan())
    _, measured = build_model(parsed)
    out, report = prepare_motion(parsed, measured["scale"], measured["offset"])
    assert out["motions"]["shell"]["speed"] == "v / r"
    # The pivot maps through the same scale and offset the builder applied to the geometry.
    expected = [round(c * measured["scale"] + o, 5) for c, o in zip((1.1, 0.3, 0.2), measured["offset"])]
    assert out["motions"]["vessel"]["pivot"] == expected
    assert "*" in out["motions"]["vessel"]["amplitude"]  # distances are converted to model units
    assert out["readouts"][0]["formula"] == "v / r" and not report.repairs


def test_unsafe_or_unknown_motion_formulas_are_dropped():
    from app.agents.reconstruction import prepare_motion

    raw = moving_plan()
    raw["parts"][0]["motion"]["speed"] = "__import__('os').system('x')"
    raw["parts"][1]["motion"]["speed"] = "v / (r - r)"  # divides by zero
    parsed = ConstructionPlan.model_validate(raw)
    out, report = prepare_motion(parsed, 1.0, [0.0, 0.0, 0.0])
    assert out["motions"] == {} and len(report.repairs) == 2


def test_parameter_with_empty_range_is_rejected():
    raw = moving_plan()
    raw["params"][0]["max"] = 0
    with pytest.raises(ValidationError, match="empty range"):
        ConstructionPlan.model_validate(raw)


def test_failed_plan_is_repaired_by_asking_gemini_again(monkeypatch):
    import asyncio
    from app.agents.reconstruction import ReconstructionAgent

    seen = []
    bad = plan()
    bad["nodes"][2]["inputs"] = ["outer", "path"]  # forward reference

    class FakeGemini:
        async def json(self, task, cache_payload, parts, schema=None):
            seen.append(parts[0]["text"])
            return (bad if len(seen) == 1 else plan()), {"model": "stub", "cached": False}

    ok, image = cv2.imencode(".png", np.full((32, 48, 3), 220, np.uint8))
    result = asyncio.run(ReconstructionAgent(FakeGemini()).from_image(base64.b64encode(image).decode()))
    assert len(seen) == 2 and "REJECTED" in seen[1] and result["spec"]["model"].startswith("data:model/gltf-binary")


def test_generation_gives_up_with_an_error_not_a_demo():
    import asyncio
    from app.agents.reconstruction import ReconstructionAgent

    class AlwaysBad:
        async def json(self, task, cache_payload, parts, schema=None):
            return {"title": "x"}, {}

    ok, image = cv2.imencode(".png", np.full((32, 48, 3), 220, np.uint8))
    with pytest.raises(ReconstructionError, match="after 2 attempts"):
        asyncio.run(ReconstructionAgent(AlwaysBad()).from_image(base64.b64encode(image).decode()))


def test_parts_stacked_at_the_origin_are_rejected():
    raw = copy.deepcopy(plan())
    raw["parts"][1]["solid"] = "wall"  # two teaching parts sharing one solid
    with pytest.raises(ReconstructionError, match="same object listed twice|almost the same space"):
        build_model(ConstructionPlan.model_validate(raw))


def test_plan_must_model_every_inventory_item():
    raw = plan()
    raw["inventory"].append("beaker")  # seen in the diagram but never modelled
    with pytest.raises(ValidationError, match="no part models it"):
        ConstructionPlan.model_validate(raw)


CODE = """
def build():
    return {
        "beaker": vessel(0.6, 1.2, 0.06, at=(-1.2, 0, 0)),
        "water": liquid(0.6, 1.2, 0.7, 0.06, at=(-1.2, 0, 0)),
        "heart": loft([(-0.6, 0.2, 0.2), (-0.1, 1.0, 0.8), (0.4, 0.8, 0.6), (0.7, 0.2, 0.2)], at=(1, 0, 0)),
    }
"""


def code_plan(code=CODE):
    def part(pid, color, opacity=1.0):
        return {"id": pid, "name": pid, "short": "", "narration": "n", "color": color, "opacity": opacity, "covers": pid,
                "bbox": {"x": 0.1, "y": 0.1, "width": 0.3, "height": 0.3}}
    return {"inventory": ["beaker", "water", "heart"], "title": "Mixed CAD toolkit fixtures", "subject": "other", "concept": "c",
            "summary": "s", "intro": "i", "inferred": [], "code": code,
            "parts": [part("beaker", "#9ad1ff", 0.3), part("water", "#3a8dde", 0.6), part("heart", "#c62828")]}


def run_agent(fake):
    import asyncio
    from app.agents.reconstruction import ReconstructionAgent
    ok, image = cv2.imencode(".png", np.full((32, 48, 3), 220, np.uint8))
    return asyncio.run(ReconstructionAgent(fake).from_image(base64.b64encode(image).decode()))


def reflection_plan():
    points = {"incident": [[-1, 1, 0], [0, 0, 0]], "reflected": [[0, 0, 0], [1, 1, 0]], "normal": [[0, 0, 0], [0, 1.6, 0]]}
    names = {"mirror": "Plane mirror", "incident": "Incident ray", "reflected": "Reflected ray", "normal": "Normal"}
    colors = {"mirror": "#56798c", "incident": "#db8b21", "reflected": "#198b89", "normal": "#77668d"}
    raw = {**plan(), "title": "Plane-mirror reflection", "subject": "physics", "inventory": list(names.values()),
           "concept": "Law of reflection", "summary": "Change the incident angle and compare the two rays.",
           "intro": "Both angles are measured from the normal at the point where the rays meet the mirror.",
           "inferred": ["Uses a flat ideal reflecting surface and schematic dimensions."],
           "uncertainty": ["Mirror thickness and refractive index are unspecified."],
           "parts": [{"id": key, "name": name, "covers": name, "solid": key, "short": name, "narration": name,
                      "color": colors[key], "bbox": {"x": .15, "y": .1, "width": .65, "height": .65}}
                     for key, name in names.items()],
           "nodes": [{"id": "mirror", "op": "box", "size": [3.5, .16, 1.3], "position": [0, -.08, 0]},
                     *[{"id": key, "op": "tube", "points": path, "radius": .025} for key, path in points.items()]],
           "params": [{"id": "angle", "label": "Incident angle", "unit": "deg", "min": 5, "max": 85, "step": 1, "value": 45}],
           "equations": ["Angle of reflection equals angle of incidence."],
           "readouts": [{"label": "Reflected angle", "formula": "angle", "unit": "deg"}]}
    for part in raw["parts"]:
        if part["id"] in ("incident", "reflected"):
            part["motion"] = {"type": "rotate", "pivot": [0, 0, 0], "axis": "z",
                              "amplitude": "(angle-45)*0.0174532925199433" if part["id"] == "incident" else "(45-angle)*0.0174532925199433"}
    return raw


def read_plan(raw):
    class Provider:
        async def json(self, *args, **kwargs):
            return raw, {"model": "readiness-fixture"}
    return run_agent(Provider())


def test_optional_properties_do_not_block_formula_based_3d():
    raw = reflection_plan()
    raw["params"].append({"id": "unused", "label": "Unused parameter", "min": 0, "max": 2, "value": 1})
    result = read_plan(raw)
    assert result["mode"] == "generic"
    assert result["validation"]["simulation"] == "formulas"
    assert result["validation"]["geometryScale"] == "schematic"
    assert result["validation"]["assumptions"] == [
        "Uses a flat ideal reflecting surface and schematic dimensions.",
        "Incident angle starts at 45 deg as a teaching value.",
    ]
    assert {part["id"] for part in result["spec"]["parts"]} == {"mirror", "incident", "reflected", "normal"}
    assert [parameter["id"] for parameter in result["spec"]["params"]] == ["angle"]
    incident, reflected = [part["motion"] for part in result["spec"]["parts"] if "motion" in part]
    assert incident["pivot"] == reflected["pivot"] and incident["type"] == reflected["type"] == "rotate"


@pytest.mark.parametrize("scope,expected_mode", [("structure", "confirmation"), ("behavior", "generic")])
def test_readiness_separates_structure_from_behavior(scope, expected_mode):
    raw = plan()
    raw["subject"] = "other"
    raw["ambiguities"] = [{
        "scope": scope, "affected_parts": ["shell", "vessel"],
        "alternatives": ["Vessel joins the shell", "Vessel passes behind the shell"],
        "question": "Does the vessel join the shell at the crossing?",
    }]
    result = read_plan(raw)
    assert result["mode"] == expected_mode
    if scope == "structure":
        assert "spec" not in result and result["alternatives"] == raw["ambiguities"][0]["alternatives"]
    else:
        assert result["validation"]["simulation"] == "unavailable" and "model" in result["spec"]


def test_mismatched_reference_and_missing_formula_inputs_keep_valid_cad():
    raw = plan()
    raw["reference_template"] = "neuron"
    raw["uncertainty"] = ["Scale is unspecified."]
    raw["equations"] = ["speed = length / period"]
    raw["readouts"] = [{"label": "Speed", "formula": "length / period"}]
    result = read_plan(raw)
    assert result["mode"] == "generic" and result["validation"]["simulation"] == "unavailable"
    assert result["spec"]["readouts"] == []
    assert any("suggested reference" in warning for warning in result["validation"]["warnings"])
    assert any("unknown name" in item for item in result["validation"]["repairs"])


def test_a_failed_repair_reports_the_original_build_failure():
    from app.core.gemini import GeminiBusy

    raw = code_plan("import math\n" + CODE)

    class Provider:
        async def json(self, task, request, parts, schema=None):
            if request["attempt"]:
                raise GeminiBusy("provider unavailable")
            return raw, {"model": "test-adapter"}

    with pytest.raises(GeminiBusy, match="Your code was rejected.*repair request failed: provider unavailable") as failure:
        run_agent(Provider())
    assert failure.value.status_code == 503 and failure.value.stage == "interpretation"


@pytest.mark.parametrize("initial_error", [False, True])
def test_recognized_diagram_without_geometry_requests_a_schematic_repair_schema(initial_error):
    first_valid_attempt = int(initial_error)

    class Provider:
        async def json(self, task, request, parts, schema=None):
            raw = reflection_plan()
            if request["attempt"] < first_valid_attempt:
                raw["inventory"].append("Unmapped annotation")
            elif request["attempt"] == first_valid_attempt:
                raw["nodes"] = []
                raw["reference_template"] = "pulley-incline"
            else:
                assert {"layout", "nodes"} <= schema["properties"].keys()
                assert "reference_template" not in schema["properties"]
                assert "solid" in schema["properties"]["parts"]["items"]["required"]
            return raw, {"model": "test-adapter"}

    assert run_agent(Provider())["validation"]["simulation"] == "formulas"


def test_schematic_repair_preserves_dimensions_of_controls_and_separates_quantity_labels():
    from app.agents.reconstruction import merge_schematic, prepare_motion
    from app.core import expr

    raw = reflection_plan()
    raw["observed_relationships"] = ["The lines meet at the apparatus surface."]
    raw["parts"].append({**raw["parts"][0], "id": "label", "name": "Incident angle i", "covers": "Incident angle i",
                         "narration": "A marking between the two paths."})
    raw["inventory"].append("Incident angle i")
    source = ConstructionPlan.model_validate(raw)
    geometry = reflection_plan()
    geometry["nodes"][0]["position"] = [0, 0, 0]
    geometry["nodes"][-1]["radius"] = .01
    geometry["parts"][1]["motion"]["amplitude"] = "angle"
    geometry["parts"][2]["motion"]["amplitude"] = "-angle"
    geometry["params"][0].pop("unit")
    updated = ConstructionPlan.model_validate(merge_schematic(source, geometry))
    assert [part.id for part in updated.parts] == ["mirror", "incident", "reflected", "normal"]
    assert updated.nodes[0].position[1] == -.08
    assert updated.nodes[-1].radius == .02 and updated.params[0].unit == "deg"
    motion, _ = prepare_motion(updated, 1, [0, 0, 0])
    incident = expr.parse(motion["motions"]["incident"]["amplitude"])
    reflected = expr.parse(motion["motions"]["reflected"]["amplitude"])
    assert expr.evaluate(incident, {"angle": 60}) == pytest.approx(.2617993878)
    assert expr.evaluate(reflected, {"angle": 60}) == pytest.approx(-.2617993878)


def test_model_written_code_builds_named_transparent_parts_without_default_review():
    class Fake:
        async def json(self, task, cache_payload, parts, schema=None):
            if schema and "accept" in schema["properties"]:
                return {"accept": True, "problems": []}, {}
            return code_plan(), {"model": "stub"}

    result = run_agent(Fake())
    assert result["meta"]["reviewed"] is False
    contents = base64.b64decode(result["spec"]["model"].split(",")[1])
    size, _ = struct.unpack_from("<I4s", contents, 12)
    document = json.loads(contents[20:20 + size])
    modes = {m.get("alphaMode") for m in document["materials"]}
    assert "BLEND" in modes and {n["extras"]["partId"] for n in document["nodes"] if "mesh" in n} == {"beaker", "water", "heart"}


def test_static_apparatus_requires_structured_relationships_before_export(monkeypatch):
    raw = code_plan('def build():\n    return {"beaker": vessel(.5, 1), "water": cylinder(.3, .3, at=(2, 0, 0))}')
    raw.update(subject="chemistry", inventory=["beaker", "water"], parts=raw["parts"][:2])
    layout = {"components": [
        {"id": "beaker", "kind": "glass beaker", "builder": "open_vessel", "size": [1, 1, 1]},
        {"id": "water", "kind": "water", "builder": "liquid", "size": [.66, .3, .66]},
    ], "relations": [{"kind": "contain", "source": "water", "target": "beaker"}]}
    requests = []

    def unexpected(_code, **_kwargs):
        pytest.fail("The rejected scene-wide Python must never reach the worker.")

    monkeypatch.setattr("app.agents.reconstruction.run_code", unexpected)

    class Fake:
        async def json(self, task, payload, parts, schema=None):
            requests.append(schema)
            return (raw if len(requests) == 1 else {"layout": layout}), {"model": "fixture"}

    result = run_agent(Fake())
    assert requests[1]["required"] == ["layout"]
    assert set(requests[1]["properties"]) == {"layout"}
    assert result["meta"]["constraintsChecked"] == 1
    assert result["construction"]["code"] is None
    assert [part["id"] for part in result["spec"]["parts"]] == ["beaker", "water"]


def test_isolated_worker_enforces_mesh_output_limit(monkeypatch):
    from app.agents import sandbox

    monkeypatch.setattr(sandbox, "MAX_OUTPUT_BYTES", 1024)
    with pytest.raises(sandbox.CodeError, match="mesh output exceeds the file size limit"):
        sandbox.run_code(CODE)


def test_optional_review_rejection_sends_the_problems_back_for_a_second_draft(monkeypatch):
    monkeypatch.setenv("GEMINI_GEOMETRY_REVIEW", "true")
    seen = []

    class Fake:
        async def json(self, task, cache_payload, parts, schema=None):
            if schema and "accept" in schema["properties"]:
                return {"accept": False, "problems": ["the heart is a blob; add more sections"]}, {}
            seen.append(parts[0]["text"])
            return code_plan(), {"model": "stub"}

    result = run_agent(Fake())
    assert len(seen) == 2 and "the heart is a blob" in seen[1]
    assert result["spec"]["model"].startswith("data:model/gltf-binary")  # the review budget ran out: the last good model is kept


def test_hostile_code_is_rejected_and_reported_to_the_model():
    seen = []

    class Fake:
        async def json(self, task, cache_payload, parts, schema=None):
            if schema and "accept" in schema["properties"]:
                return {"accept": True, "problems": []}, {}
            seen.append(parts[0]["text"])
            return code_plan("import os\ndef build():\n    return {}" if len(seen) == 1 else CODE), {"model": "stub"}

    result = run_agent(Fake())
    assert "Import" in seen[1] and result["meta"]["reviewed"] is False


def test_a_failing_review_never_blocks_a_good_model(monkeypatch):
    monkeypatch.setenv("GEMINI_GEOMETRY_REVIEW", "true")
    class Fake:
        async def json(self, task, cache_payload, parts, schema=None):
            if schema and "accept" in schema["properties"]:
                raise RuntimeError("Gemini busy")
            return code_plan(), {"model": "stub"}

    assert run_agent(Fake())["meta"]["reviewed"] is False
