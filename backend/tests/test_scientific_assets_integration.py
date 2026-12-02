"""Regression tests for merged Paper2Lab-dev scientific_assets, upload-time biology resolution, and static Manifold fallback."""
from __future__ import annotations

import asyncio
import base64

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.agents.reconstruction import ReconstructionAgent, _build_static_manifold_fallback
from app.main import app


def _dummy_png_b64() -> str:
    ok, buf = cv2.imencode(".png", np.full((64, 64, 3), 235, np.uint8))
    assert ok
    return base64.b64encode(buf).decode()


def test_scientific_assets_catalog_and_detail_routes():
    with TestClient(app) as client:
        res = client.get("/api/scientific-assets?subject=biology")
        assert res.status_code == 200
        assets = res.json()["assets"]
        ids = {a["id"] for a in assets}
        assert {"educational-brain-v1", "nih-hra-heart-male-v2", "educational-kidney-v1", "educational-lung-v1", "plant_cell_v1"} <= ids

        brain = client.get("/api/scientific-assets/item/educational-brain-v1")
        assert brain.status_code == 200
        payload = brain.json()
        assert payload["asset"]["asset_url"] == "/models/biology/brain-educational.glb"
        assert payload["render"]["kind"] == "glb"
        assert len(payload["asset"]["educational_groups"]) >= 3


def test_upload_brain_diagram_resolves_curated_nih_anatomy_before_cad(monkeypatch):
    brain_plan = {
        "inventory": ["Cerebrum", "Cerebellum", "Brainstem"],
        "title": "Human Brain",
        "subject": "biology",
        "concept": "Major lobes of the brain",
        "summary": "Anatomy of the human brain.",
        "intro": "This model shows the human brain.",
        "inferred": ["Curated atlas anatomy"],
        "parts": [
            {
                "id": "frontal_lobe",
                "name": "Frontal lobe",
                "short": "Reasoning and motor control",
                "narration": "Handles executive functions.",
                "bbox": {"x": 0.2, "y": 0.2, "width": 0.25, "height": 0.25},
                "color": "#e07a5f",
                "kind": "solid",
                "covers": "Cerebrum",
            },
            {
                "id": "cerebellum",
                "name": "Cerebellum",
                "short": "Balance and coordination",
                "narration": "Coordinates movement.",
                "bbox": {"x": 0.6, "y": 0.55, "width": 0.2, "height": 0.2},
                "color": "#a3b18a",
                "kind": "solid",
                "covers": "Cerebellum",
            },
            {
                "id": "brainstem",
                "name": "Brainstem",
                "short": "Vital autonomous functions",
                "narration": "Connects brain to spinal cord.",
                "bbox": {"x": 0.45, "y": 0.72, "width": 0.12, "height": 0.22},
                "color": "#94a3b8",
                "kind": "solid",
                "covers": "Brainstem",
            },
        ],
        "code": "def build():\n    return {}\n",  # deliberately empty CAD code: resolver must intercept first
    }

    async def fake_json(self, task, cache_payload, parts, schema=None):
        return brain_plan, {"model": "test-stub", "cached": False}

    monkeypatch.setattr("app.core.gemini.GeminiClient.json", fake_json)
    monkeypatch.setattr("app.core.gemini.GeminiClient.enabled", property(lambda self: True))
    monkeypatch.setattr("app.scientific_assets.nih_provider.NIHScientificAssetProvider.discover_assets", lambda self, req: {"candidates": []})
    monkeypatch.setattr("app.scientific_assets.nih_provider.NIHScientificAssetProvider.describe", lambda self, eid: (_ for _ in ()).throw(RuntimeError("offline")))

    from app.scientific_assets.contracts import BiologicalContext, License, ScientificAsset, AssetComponent
    from app.scientific_assets.store import ScientificAssetStore

    # 1. With an isolated store & no NIH cache/network, offline educational fallback still works cleanly
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        offline_store = ScientificAssetStore(Path(tmp))
        monkeypatch.setattr("app.agents.pipeline_router.get_asset_store", lambda: offline_store)
        with TestClient(app) as client:
            res_offline = client.post(
                "/api/v1/diagram/analyze",
                json={"image": _dummy_png_b64(), "mime": "image/png", "build_3d": True},
            )
        assert res_offline.status_code == 200, res_offline.text
        assert res_offline.json()["spec"]["modelUrl"] == "/models/biology/brain-educational.glb"

        # 2. When a verified non-simplified NIH 3D asset (like 20960) is present, it MUST beat simplified educational fallback
        nih_brain = ScientificAsset(
            id="nih-20960-2104502-v2",
            topic="brain_male",
            subject="biology",
            title="Brain, Male",
            source="NIH 3D public entry",
            source_url="https://3d.nih.gov/entries/20960",
            license=License(identifier="CC-BY-4.0", attribution="Allen Brain Atlas / NIH HRA", redistribution=True, derivatives=True),
            asset_url="/api/scientific-assets/blobs/ed8b2040d600f3cb66d7699b3db13ee43acc8bd61798e9aba5d32fda96f04121.glb",
            format="glb",
            components=[
                AssetComponent(id="c0", mesh_id="SourcePart_0", label="Allen_precentral_gyrus_L", explanation="Frontal cortex"),
                AssetComponent(id="c1", mesh_id="SourcePart_1", label="Allen_superior_frontal_gyrus_R", explanation="Frontal cortex"),
                AssetComponent(id="c2", mesh_id="SourcePart_2", label="Allen_cerebellar_vermis_L", explanation="Cerebellum"),
                AssetComponent(id="c3", mesh_id="SourcePart_3", label="Allen_lateral_hemisphere_of_cerebellum_R", explanation="Cerebellum"),
                AssetComponent(id="c4", mesh_id="SourcePart_4", label="Allen_basilar_part_of_pons_L", explanation="Brainstem"),
                AssetComponent(id="c5", mesh_id="SourcePart_5", label="Allen_pontine_tegmentum_R", explanation="Brainstem"),
            ],
            geometry_validation="ok",
            review_status="ok",
            version="2",
            sha256="ed8b2040d600f3cb66d7699b3db13ee43acc8bd61798e9aba5d32fda96f04121",
            biology=BiologicalContext(organ="brain", species="human", region="whole organ", sex="male", evidence="NIH 20960"),
        )
        offline_store.assets.register(nih_brain)
        with TestClient(app) as client:
            res_nih = client.post(
                "/api/v1/diagram/analyze",
                json={"image": _dummy_png_b64(), "mime": "image/png", "build_3d": True},
            )
        assert res_nih.status_code == 200, res_nih.text
        body = res_nih.json()
        assert body["spec"]["modelUrl"].startswith("/api/scientific-assets/blobs/")
        assert body["meta"]["assetId"] == "nih-20960-2104502-v2"
        part_ids = [p["id"] for p in body["spec"]["parts"]]
        assert "edu_cerebellum" in part_ids
        assert "edu_brainstem" in part_ids
        assert len(part_ids) == len(set(part_ids))


def test_respiratory_and_excretory_system_scope_prefer_full_nih_entries(tmp_path):
    from app.scientific_assets.contracts import AssetComponent, BiologicalContext, License, ScientificAsset
    from app.scientific_assets.resolver import _select_preferred_nih_file, resolve_upload_to_repository
    from app.scientific_assets.store import ScientificAssetStore

    # Ensure stand/mount files are never chosen over viewer GLBs
    picked = _select_preferred_nih_file([
        {"id": 1039897, "name": "vhm_respiratory_print_stand-nih3d.glb", "size": 2750536},
        {"id": 1040029, "name": "vhm_respiratory_viewer_0_0-nih3d.glb", "size": 26038912},
        {"id": 1040007, "name": "vhm_respiratory_print-nih3d.glb", "size": 32957956},
    ])
    assert picked and picked["id"] == 1040029

    store = ScientificAssetStore(tmp_path)
    lic = License(identifier="CC-BY-4.0", attribution="NIH 3D", redistribution=True, derivatives=True)

    # Register both bilateral 23373 and single 21002
    store.assets.register(ScientificAsset(
        id="nih-23373-1433099-v2", topic="human_kidney_model_3d", subject="biology",
        title="Human Kidney Model 3D", source="NIH 3D", source_url="https://3d.nih.gov/entries/23373",
        license=lic, asset_url="/api/scientific-assets/blobs/" + "a" * 64 + ".glb", format="glb",
        components=[AssetComponent(id="c0", mesh_id="SourcePart_0", label="Kidneys & Vessels", explanation="Bilateral")],
        geometry_validation="ok", review_status="ok", version="2",
        biology=BiologicalContext(organ="kidney", species="human", region="whole organ", evidence="NIH 23373"),
    ))
    store.assets.register(ScientificAsset(
        id="nih-21002-2111035-v2", topic="kidney_male_right", subject="biology",
        title="Kidney, Male, Right", source="NIH 3D", source_url="https://3d.nih.gov/entries/21002",
        license=lic, asset_url="/api/scientific-assets/blobs/" + "b" * 64 + ".glb", format="glb",
        components=[AssetComponent(id="c0", mesh_id="SourcePart_0", label="Right Kidney", explanation="Single")],
        geometry_validation="ok", review_status="ok", version="2",
        biology=BiologicalContext(organ="kidney", species="human", region="whole organ", laterality="right", sex="male", evidence="NIH 21002"),
    ))

    # Full excretory / bilateral kidney diagram selects 23373 + preserves diagram labels
    bilateral = resolve_upload_to_repository(
        {"title": "Human Excretory System", "subject": "biology", "parts": [
            {"id": "kidneys", "name": "Kidneys", "bbox": [0.1, 0.2, 0.6, 0.5]},
            {"id": "ureters", "name": "Ureters", "bbox": [0.3, 0.6, 0.3, 0.3]},
        ]},
        store,
    )
    assert bilateral and bilateral["meta"]["assetId"] == "nih-23373-1433099-v2"
    assert [p["id"] for p in bilateral["spec"]["parts"]] == ["kidneys", "ureters"]
    assert bilateral["spec"]["parts"][0]["members"] == ["SourcePart_0"]

    # Single coronal kidney diagram selects 21002
    coronal = resolve_upload_to_repository(
        {"title": "Single Kidney Anatomy", "subject": "biology", "parts": [
            {"id": "cortex", "name": "Renal cortex", "bbox": [0.2, 0.2, 0.4, 0.4]},
            {"id": "pyramid", "name": "Renal pyramid", "bbox": [0.3, 0.4, 0.2, 0.2]},
        ]},
        store,
    )
    assert coronal and coronal["meta"]["assetId"] == "nih-21002-2111035-v2"

    # Full respiratory system (with trachea & bronchi) selects 13408 instead of trachea-less 20974
    store.assets.register(ScientificAsset(
        id="nih-13408-1040029-v3", topic="respiratory_system", subject="biology",
        title="Respiratory System (Lungs) - Visible Human Male", source="NIH 3D", source_url="https://3d.nih.gov/entries/13408",
        license=lic, asset_url="/api/scientific-assets/blobs/" + "c" * 64 + ".glb", format="glb",
        components=[AssetComponent(id="c0", mesh_id="SourcePart_0", label="Respiratory Tract", explanation="Lungs + Trachea")],
        geometry_validation="ok", review_status="ok", version="3",
        biology=BiologicalContext(organ="lung", species="human", region="whole organ", sex="male", evidence="NIH 13408"),
    ))
    store.assets.register(ScientificAsset(
        id="nih-20974-2107383-v2", topic="lung_female", subject="biology",
        title="Lung, Female", source="NIH 3D", source_url="https://3d.nih.gov/entries/20974",
        license=lic, asset_url="/api/scientific-assets/blobs/" + "d" * 64 + ".glb", format="glb",
        components=[AssetComponent(id="c0", mesh_id="SourcePart_0", label="Lung Tissue", explanation="Parenchyma only")],
        geometry_validation="ok", review_status="ok", version="2",
        biology=BiologicalContext(organ="lung", species="human", region="whole organ", sex="female", evidence="NIH 20974"),
    ))
    resp = resolve_upload_to_repository(
        {"title": "Human Respiratory System", "subject": "biology", "parts": [
            {"id": "trachea", "name": "Trachea", "bbox": [0.4, 0.1, 0.1, 0.3]},
            {"id": "bronchi", "name": "Bronchi", "bbox": [0.35, 0.35, 0.3, 0.2]},
            {"id": "lungs", "name": "Lungs", "bbox": [0.2, 0.3, 0.6, 0.6]},
        ]},
        store,
    )
    assert resp and resp["meta"]["assetId"] == "nih-13408-1040029-v3"
    assert {p["id"] for p in resp["spec"]["parts"]} == {"trachea", "bronchi", "lungs"}


def test_static_manifold_fallback_produces_valid_glb_from_parts():
    raw = {
        "title": "Action of steam on a metal",
        "subject": "chemistry",
        "concept": "Metal + steam -> metal oxide + hydrogen gas",
        "parts": [
            {"id": "glass_wool", "name": "Glass-wool soaked in water", "bbox": {"x": 0.05, "y": 0.3, "width": 0.12, "height": 0.1}, "color": "#cbd5e1"},
            {"id": "metal_sample", "name": "Metal sample", "bbox": {"x": 0.18, "y": 0.31, "width": 0.1, "height": 0.08}, "color": "#64748b"},
            {"id": "burner", "name": "Bunsen burner", "bbox": {"x": 0.05, "y": 0.5, "width": 0.1, "height": 0.35}, "color": "#475569"},
            {"id": "water_trough", "name": "Water trough", "bbox": {"x": 0.55, "y": 0.72, "width": 0.28, "height": 0.2}, "color": "#38bdf8", "kind": "glass"},
        ],
    }
    recovered = _build_static_manifold_fallback(raw)
    assert recovered is not None
    plan, glb, measurements = recovered
    assert glb.startswith("data:model/gltf-binary;base64,")
    assert measurements["staticFallback"] is True
    assert {p.id for p in plan.parts} == {"glass_wool", "metal_sample", "burner", "water_trough"}


def test_kidney_diagram_with_layout_still_resolves_nih_repository():
    raw_kidney = {
        "title": "Human Kidney System",
        "subject": "biology",
        "concept": "Filtering of blood and production of urine",
        "summary": "Bilateral kidneys with renal arteries, veins, and ureters.",
        "intro": "Inspect the human urinary system.",
        "inventory": ["Left Kidney", "Right Kidney", "Renal Vein", "Renal Artery"],
        "inferred": ["Back curvature"],
        "parts": [
            {"id": "left_kidney", "name": "Left Kidney", "short": "Filters blood", "narration": "Filters blood.", "bbox": {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.6}, "color": "#a85524", "covers": "Left Kidney"},
            {"id": "right_kidney", "name": "Right Kidney", "short": "Filters blood", "narration": "Filters blood.", "bbox": {"x": 0.6, "y": 0.2, "width": 0.3, "height": 0.6}, "color": "#a85524", "covers": "Right Kidney"},
            {"id": "renal_vein", "name": "Renal Vein", "short": "Drains blood", "narration": "Drains blood.", "bbox": {"x": 0.42, "y": 0.2, "width": 0.08, "height": 0.6}, "color": "#3b82f6", "covers": "Renal Vein"},
            {"id": "renal_artery", "name": "Renal Artery", "short": "Supplies blood", "narration": "Supplies blood.", "bbox": {"x": 0.5, "y": 0.2, "width": 0.08, "height": 0.6}, "color": "#ef4444", "covers": "Renal Artery"},
        ],
        "layout": {
            "components": [{"id": pid, "kind": "organ", "size": [1, 1, 1]} for pid in ("left_kidney", "right_kidney", "renal_vein", "renal_artery")],
            "relations": [],
        },
    }

    class FakeVision:
        async def json(self, task, cache_payload, parts, schema=None):
            return raw_kidney, {"model": "stub"}

    result = asyncio.run(ReconstructionAgent(FakeVision()).from_image(_dummy_png_b64()))
    assert result["meta"]["assetId"] == "nih-23373-1433099-v2"
    assert result["spec"]["modelUrl"].startswith("/api/scientific-assets/blobs/")
