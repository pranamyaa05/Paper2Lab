import pytest

from app.agents.organic import OrganicGeneratorAgent, _enrich_part_spatial_hints, _organic_response_schema
from app.agents.reconstruction import ReconstructionError
from app.agents.tutor import plan_actions
from app.core.config import settings


MOTOR_LAB = {
    "template": "dc-motor",
    "parts": [{"id": "coil", "name": "Coil (armature)"}, {"id": "battery", "name": "Battery"}],
    "params": [{"id": "voltage", "label": "Battery voltage", "min": 0, "max": 12, "value": 6}],
    "actions": [{"id": "reverse", "label": "Reverse the battery"}],
}

GENERIC_MOTOR_LAB = {
    "template": "generic",
    "parts": [{"id": "coil", "name": "Armature coil"}],
    "params": [
        {"id": "voltage", "label": "Voltage", "min": 0, "max": 12, "value": 6},
        {"id": "direction", "label": "Polarity", "min": -1, "max": 1, "value": 1},
    ],
    "actions": [],
}


def test_tutor_reverse_battery_triggers_motor_reverse():
    acts = plan_actions("reverse the battery polarity", MOTOR_LAB, {}, None)
    assert {"type": "trigger", "action": "reverse"} in acts


def test_tutor_reverse_current_flips_generic_direction_param():
    acts = plan_actions("reverse the current direction", GENERIC_MOTOR_LAB, {}, None)
    assert {"type": "set", "param": "direction", "value": -1.0} in acts


def test_organic_response_schema_has_no_defs_or_prefix_items():
    schema = _organic_response_schema()
    text = str(schema)
    assert "$defs" not in text
    assert "prefixItems" not in text


@pytest.mark.asyncio
async def test_organic_generator_rejects_physics_diagrams():
    agent = OrganicGeneratorAgent(gemini=None)  # type: ignore[arg-type]
    tiny_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    with pytest.raises(ReconstructionError, match="only for biological"):
        await agent.generate(tiny_b64, "blender_organic", {"subject": "physics", "parts": []})


def test_trellis2_default_and_spatial_depth_hints():
    assert settings.trellis_space == "microsoft/TRELLIS.2"
    parts = _enrich_part_spatial_hints([
        {"id": "cornea", "name": "Cornea", "bbox": [0.75, 0.3, 0.15, 0.4]},
        {"id": "retina", "name": "Retina", "bbox": [0.35, 0.25, 0.35, 0.5]},
        {"id": "optic_nerve", "name": "Optic nerve", "bbox": [0.05, 0.4, 0.25, 0.2]},
    ])
    by_id = {p["id"]: p for p in parts}
    assert by_id["cornea"]["depth_hint"] > by_id["retina"]["depth_hint"] > by_id["optic_nerve"]["depth_hint"]
