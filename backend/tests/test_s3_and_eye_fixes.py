import base64

import cv2
import numpy as np

from app.agents import cadkit
from app.scientific_assets.resolver import resolve_upload_to_repository
from app.scientific_assets.shared_store import SharedLabStore
from app.scientific_assets.store import get_asset_store


def _make_sample_jpg_b64(seed_offset: int = 0) -> str:
    img = np.full((64, 64, 3), 240, dtype=np.uint8)
    cv2.circle(img, (32 + seed_offset, 32), 14, (40, 80, 200), -1)
    cv2.rectangle(img, (10, 48), (54, 58), (20, 120, 40), -1)
    ok, enc = cv2.imencode(".jpg", img)
    assert ok
    return base64.b64encode(enc.tobytes()).decode()


def test_cadkit_supports_inverted_vessel_and_teardrop_flame():
    horiz = cadkit.test_tube(0.28, 1.8, wall=0.05, axis="x", at=(0, 0, 0))
    hmesh = horiz.to_mesh()
    hvp = hmesh.vert_properties
    # Horizontal test tube must extend 1.8 along X and stay ~0.56 in Y and Z
    assert (hvp[:, 0].max() - hvp[:, 0].min()) > 1.7
    assert (hvp[:, 2].max() - hvp[:, 2].min()) < 0.65

    inv = cadkit.vessel(0.3, 1.4, wall=0.05, axis="-y", at=(0, 0.5, 0))
    mesh = inv.to_mesh()
    assert len(mesh.vert_properties) > 20
    # Top should be near +0.5 + 0.7 = +1.2, bottom near -0.2
    ys = mesh.vert_properties[:, 1]
    assert ys.max() > 1.15 and ys.min() < -0.15

    flm = cadkit.flame(r=0.14, h=0.45, at=(0, 0.225, 0))
    fmesh = flm.to_mesh()
    assert len(fmesh.vert_properties) > 20


def test_eye_diagram_does_not_misroute_to_brain():
    vision_eye = {
        "title": "Human Eye Anatomy",
        "subject": "biology",
        "concept": "Cross-section of the human eye",
        "parts": [
            {"id": "cornea", "name": "Cornea", "short": "Transparent front window"},
            {"id": "lens", "name": "Lens", "short": "Focuses light onto the retina"},
            {"id": "optic_nerve", "name": "Optic nerve", "short": "Carries visual impulses to the brain"},
        ],
    }
    res = resolve_upload_to_repository(vision_eye, get_asset_store())
    assert res is None or "brain" not in str(res.get("spec", {}).get("title", "")).lower()


def test_shared_store_reuses_uploaded_simulation_with_zero_tokens(tmp_path):
    store = SharedLabStore(root=tmp_path)
    img_b64 = _make_sample_jpg_b64()
    spec = {
        "template": "generic",
        "subject": "chemistry",
        "title": "Action of Steam on a Metal",
        "concept": "Iron reacts with steam",
        "parts": [
            {"id": "boiling_tube", "name": "Boiling tube"},
            {"id": "glass_wool", "name": "Glass wool"},
            {"id": "metal_sample", "name": "Iron filings"},
            {"id": "inverted_test_tube", "name": "Test tube"},
        ],
        "params": [],
        "equations": ["3Fe + 4H2O -> Fe3O4 + 4H2"],
    }
    rec = store.publish(spec=spec, values={"heat": 1.0}, image_b64_or_url="data:image/jpeg;base64," + img_b64)
    assert rec["id"].startswith("s3-")

    # Exact SHA-256 / dHash hit returns full simulation directly
    hit = store.lookup_image(img_b64)
    assert hit is not None
    assert hit["meta"]["cacheHit"] is True
    assert hit["spec"]["title"] == "Action of Steam on a Metal"

    # Concept match also reuses simulation for slightly differently named/cropped uploads
    concept_hit = store.lookup_concept({
        "subject": "chemistry",
        "title": "Action of Steam on a Metal",
        "concept": "Reaction of steam on iron",
        "parts": spec["parts"],
    })
    assert concept_hit is not None
    assert concept_hit["meta"]["sharedLabId"] == rec["id"]
