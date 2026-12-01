from app.agents.tutor import ground, plan_actions

LAB = {
    "parts": [{"id": "pulley", "name": "Pulley"}, {"id": "blockm", "name": "Hanging mass m"}, {"id": "incline", "name": "Inclined plane"}],
    "params": [{"id": "theta", "label": "Incline angle", "min": 5, "max": 60, "value": 30}],
    "actions": [{"id": "restart", "label": "Restart"}],
}


def test_grounds_questions_onto_part_ids():
    assert ground("Why does the hanging mass fall?", LAB["parts"]) == "blockm"
    assert ground("what is the inclined plane for", LAB["parts"]) == "incline"
    assert ground("tell me about gravity", LAB["parts"]) is None


def test_plans_safe_actions():
    acts = plan_actions("show me from all sides", LAB, {"highlight": "pulley", "set": {"theta": 90, "fake": 3}, "trigger": "restart"}, None)
    assert {"type": "highlight", "part": "pulley"} in acts
    assert {"type": "focus", "part": "pulley"} in acts
    assert {"type": "set", "param": "theta", "value": 60} in acts
    assert {"type": "trigger", "action": "restart"} in acts
    assert {"type": "rotate"} in acts
    assert not any(a.get("param") == "fake" for a in acts)


def test_ignores_invented_ids():
    acts = plan_actions("hm", LAB, {"highlight": "rocket", "trigger": "explode"}, None)
    assert acts == []


def test_replacement_requires_valid_live_circuit_ids_and_parameters():
    lab = {**LAB, "parts": [{"id": "L1", "name": "Coil"}], "circuit_components": [{"id": "L1", "type": "inductor"}]}
    good = {"type": "replace_component", "target_id": "L1", "new_component_type": "capacitor",
            "parameters": {"capacitanceFarads": 1e-6}}
    assert plan_actions("replace L1 with a capacitor", lab, {"replace_component": good}, None) == [good]
    assert plan_actions("What if I replace L1 with a capacitor?", lab, {"replace_component": good}, None) == []
    for changes in ({"target_id": "L2"}, {"new_component_type": "bulb"}, {"parameters": {"capacitanceFarads": -1}},
                    {"parameters": {"capacitanceFarads": True}}, {"command": "python"}):
        assert plan_actions("replace L1", lab, {"replace_component": {**good, **changes}}, None) == []
    assert plan_actions("replace L1", LAB, {"replace_component": good}, None) == []


def test_circuit_settings_use_the_live_slider_id_and_reject_out_of_range():
    lab = {**LAB, "circuit_components": [{"id": "R1", "type": "resistor"}],
           "params": [{"id": "R1:resistanceOhms", "min": 1, "max": 1000}]}
    proposal = {"set": {"R1:resistanceOhms": 220, "missing": 10}}
    assert plan_actions("Set R1 resistance to 220 ohms", lab, proposal, None) == [
        {"type": "set", "param": "R1:resistanceOhms", "value": 220.0}]
    assert plan_actions("Set R1", lab, {"set": {"R1:resistanceOhms": 1500}}, None) == []
    assert plan_actions("What if the resistance were 220 ohms?", lab, proposal, None) == []
