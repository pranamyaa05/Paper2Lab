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
        return plan(), {"model": "test-stub", "cached": False}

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
    assert calls[0][0] == "reconstruct" and calls[0][2]["properties"]["nodes"]["items"]["properties"]["op"]["enum"]
    contents = base64.b64decode(result["spec"]["model"].split(",")[1])
    assert contents[:4] == b"glTF"
    size, kind = struct.unpack_from("<I4s", contents, 12)
    assert kind == b"JSON"
    document = json.loads(contents[20:20 + size])
    assert {node["extras"]["partId"] for node in document["nodes"] if "mesh" in node} == {"shell", "vessel"}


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
    # Two plan calls (the first rejected), then one review call on the model that built.
    assert len(seen) == 3 and "REJECTED" in seen[1] and result["spec"]["model"].startswith("data:model/gltf-binary")


def test_generation_gives_up_with_an_error_not_a_demo():
    import asyncio
    from app.agents.reconstruction import ReconstructionAgent

    class AlwaysBad:
        async def json(self, task, cache_payload, parts, schema=None):
            return {"title": "x"}, {}

    ok, image = cv2.imencode(".png", np.full((32, 48, 3), 220, np.uint8))
    with pytest.raises(ReconstructionError, match="after 3 attempts"):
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
    return {"inventory": ["beaker", "water", "heart"], "title": "Code model", "subject": "chemistry", "concept": "c",
            "summary": "s", "intro": "i", "inferred": [], "code": code,
            "parts": [part("beaker", "#9ad1ff", 0.3), part("water", "#3a8dde", 0.6), part("heart", "#c62828")]}


def run_agent(fake):
    import asyncio
    from app.agents.reconstruction import ReconstructionAgent
    ok, image = cv2.imencode(".png", np.full((32, 48, 3), 220, np.uint8))
    return asyncio.run(ReconstructionAgent(fake).from_image(base64.b64encode(image).decode()))


def test_model_written_code_builds_named_transparent_parts():
    class Fake:
        async def json(self, task, cache_payload, parts, schema=None):
            if schema and "accept" in schema["properties"]:
                return {"accept": True, "problems": []}, {}
            return code_plan(), {"model": "stub"}

    result = run_agent(Fake())
    assert result["meta"]["reviewed"] is True
    contents = base64.b64decode(result["spec"]["model"].split(",")[1])
    size, _ = struct.unpack_from("<I4s", contents, 12)
    document = json.loads(contents[20:20 + size])
    modes = {m.get("alphaMode") for m in document["materials"]}
    assert "BLEND" in modes and {n["extras"]["partId"] for n in document["nodes"] if "mesh" in n} == {"beaker", "water", "heart"}


def test_review_rejection_sends_the_problems_back_for_a_second_draft():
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
    assert "Import" in seen[1] and result["meta"]["reviewed"] is True


def test_a_failing_review_never_blocks_a_good_model():
    class Fake:
        async def json(self, task, cache_payload, parts, schema=None):
            if schema and "accept" in schema["properties"]:
                raise RuntimeError("Gemini busy")
            return code_plan(), {"model": "stub"}

    assert run_agent(Fake())["meta"]["reviewed"] is False


OPTICS_CODE = """
def build():
    return {
        "lens": intersect(sphere(1.6, at=(-0.4, 0, 0)), sphere(1.6, at=(0.4, 0, 0))),
        "top_ray": tube([(-2.0, 0.35, 0), (0.0, 0.35, 0), (1.8, 0.0, 0)], 0.02),
        "bottom_ray": tube([(-2.0, -0.35, 0), (0.0, -0.35, 0), (1.8, 0.0, 0)], 0.02),
    }
"""


def test_optics_ray_and_glass_kinds_and_blender_postprocess():
    import asyncio
    from app.agents.reconstruction import ReconstructionAgent
    from app.core.config import settings

    def part(pid, kind, color, wps=None):
        p = {
            "id": pid, "name": pid, "short": "", "narration": "n",
            "color": color, "kind": kind, "opacity": 0.4, "covers": pid,
            "bbox": {"x": 0.1, "y": 0.1, "width": 0.3, "height": 0.3},
        }
        if wps:
            p["waypoints"] = wps
            p["motion"] = {"type": "flow", "axis": "x", "pivot": [0, 0, 0], "speed": "1.2", "amplitude": "1.0"}
        return p

    optics = {
        "inventory": ["lens", "top_ray", "bottom_ray"],
        "title": "Convex Lens Optics", "subject": "physics", "concept": "refraction",
        "summary": "Parallel light rays converge through a biconvex lens.", "intro": "Explore light refraction.",
        "inferred": ["Depth perpendicular to the diagram."], "code": OPTICS_CODE,
        "parts": [
            part("lens", "glass", "#9ad1ff"),
            part("top_ray", "ray", "#fde047", [[-2.0, 0.35, 0.0], [0.0, 0.35, 0.0], [1.8, 0.0, 0.0]]),
            part("bottom_ray", "ray", "#fde047", [[-2.0, -0.35, 0.0], [0.0, -0.35, 0.0], [1.8, 0.0, 0.0]]),
        ],
    }

    class FakeOptics:
        async def json(self, task, cache_payload, parts, schema=None):
            if schema and "accept" in schema["properties"]:
                return {"accept": True, "problems": []}, {}
            return optics, {"model": "stub"}

    ok, image = cv2.imencode(".png", np.full((32, 48, 3), 220, np.uint8))
    assert ok
    use_blender = settings.blender_executable.exists()
    result = asyncio.run(
        ReconstructionAgent(FakeOptics()).from_image(
            base64.b64encode(image).decode(),
            enhance_with_blender=use_blender,
        )
    )
    parts_out = {p["id"]: p for p in result["spec"]["parts"]}
    assert parts_out["lens"]["kind"] == "glass"
    assert parts_out["top_ray"]["kind"] == "ray"
    assert len(parts_out["top_ray"]["waypoints"]) == 3

    contents = base64.b64decode(result["spec"]["model"].split(",")[1])
    assert contents[:4] == b"glTF"
    size, _ = struct.unpack_from("<I4s", contents, 12)
    doc = json.loads(contents[20:20 + size])
    if use_blender:
        assert result["meta"]["builder"] == "manifold3d+blender"
        assert len(doc.get("animations", [])) >= 1
        names = [n.get("name", "") for n in doc.get("nodes", [])]
        assert any(n.startswith("p2l_photon_") for n in names)



def test_chemistry_without_code_is_asked_for_code_before_any_layout_fallback():
    seen = []

    class Fake:
        async def json(self, task, cache_payload, parts, schema=None):
            if schema and "accept" in schema["properties"]:
                return {"accept": True, "problems": []}, {}
            seen.append(parts[0]["text"])
            return (code_plan() if len(seen) > 1 else {**code_plan(), "code": None}), {"model": "stub"}

    result = run_agent(Fake())
    assert len(seen) == 2 and "must be built with code" in seen[1]  # the second request asked for build() again
    assert result["spec"]["model"].startswith("data:model/gltf-binary")
