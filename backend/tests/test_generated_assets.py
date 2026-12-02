import json

import pytest

from app.agents.asset_processing import read_glb
from app.agents.generated_assets import archive_model
from app.agents.reconstruction import ConstructionPlan, build_model


def test_archives_scene_and_reusable_component_glbs_with_metadata(tmp_path):
    plan = ConstructionPlan.model_validate({
        "inventory": ["Body"], "title": "Test object", "subject": "other", "concept": "", "summary": "", "intro": "",
        "inferred": [], "parts": [{"id": "body", "name": "Body", "covers": "Body", "short": "", "narration": "",
                                  "color": "#446688", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}, "solid": "mesh"}],
        "nodes": [{"id": "mesh", "op": "box", "position": [1, 0, 0], "size": [1, 1, 1]}],
    })
    url, _ = build_model(plan)
    receipt = archive_model(url, plan.model_dump(), tmp_path)
    assert receipt["state"] == "stored"
    assert not receipt["reused"]
    manifest = json.loads((tmp_path / "index" / f"{receipt['modelId']}.json").read_text())
    assert manifest["title"] == "Test object"
    [part] = manifest["components"]
    assert part["id"] == part["extras"]["partId"] == "body"
    assert read_glb((tmp_path / manifest["model"]).read_bytes())[0]["meshes"]
    assert read_glb((tmp_path / part["asset"]).read_bytes())[0]["meshes"]
    assert archive_model(url, plan.model_dump(), tmp_path)["reused"]
    assert len(list((tmp_path / "components").glob("*.glb"))) == 1
    with pytest.raises(ValueError):
        archive_model("data:model/gltf-binary;base64,AA==", {}, tmp_path)
