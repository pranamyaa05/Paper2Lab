import base64

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.scientific_assets import shared_store
from app.scientific_assets.shared_store import SharedLabStore


def _jpg(offset: int = 0) -> str:
    img = np.full((64, 64, 3), 240, dtype=np.uint8)
    cv2.circle(img, (32 + offset, 32), 14, (40, 80, 200), -1)
    cv2.rectangle(img, (4, 4 + offset), (20, 14 + offset), (30, 140, 60), -1)
    ok, enc = cv2.imencode(".jpg", img)
    assert ok
    return base64.b64encode(enc.tobytes()).decode()


SPEC = {
    "template": "generic", "subject": "chemistry", "title": "Action of Steam on a Metal", "concept": "Iron reacts with steam",
    "parts": [{"id": "boiling_tube", "name": "Boiling tube"}, {"id": "glass_wool", "name": "Glass wool"}, {"id": "metal_sample", "name": "Iron filings"}, {"id": "test_tube", "name": "Test tube"}],
}


def test_same_diagram_is_reused_and_the_photo_is_not_kept(tmp_path):
    store = SharedLabStore(root=tmp_path)
    img = _jpg()
    rec = store.publish(spec=SPEC, image_b64_or_url=img)
    assert rec["imageUrl"] is None  # only hashes are stored by default, never the student's photo
    hit = store.lookup_image(img)
    assert hit and hit["meta"]["cacheHit"] and hit["spec"]["title"] == SPEC["title"]


def test_concept_match_needs_the_same_subject_and_strong_overlap(tmp_path):
    store = SharedLabStore(root=tmp_path)
    store.publish(spec=SPEC, image_b64_or_url=_jpg())
    same = {"subject": "chemistry", "title": "Action of Steam on a Metal", "concept": "x", "parts": SPEC["parts"]}
    assert store.lookup_concept(same) is not None
    assert store.lookup_concept({**same, "subject": "physics"}) is None
    different = {"subject": "chemistry", "title": "Electrolysis of water", "concept": "water splits", "parts": [{"id": "cathode", "name": "Cathode"}, {"id": "anode", "name": "Anode"}]}
    assert store.lookup_concept(different) is None


def test_lab_ids_cannot_escape_the_folder(tmp_path):
    store = SharedLabStore(root=tmp_path)
    assert store._load_full_record("../../etc/passwd") is None
    assert store._load_full_record("s3-zzzzzzzzzzzz") is None


def test_publishing_needs_the_token_when_one_is_set(monkeypatch):
    from app.core.config import settings

    client = TestClient(app)
    monkeypatch.setattr(type(settings), "shared_publish_token", "s3cret", raising=False)
    object.__setattr__(settings, "shared_publish_token", "s3cret")
    try:
        assert client.post("/api/v1/shared-labs", json={"spec": SPEC}).status_code == 403
        assert client.post("/api/v1/shared-labs", json={"spec": SPEC}, headers={"x-shared-token": "guess"}).status_code == 403
        assert client.post("/api/v1/shared-labs", json={"spec": SPEC}, headers={"x-shared-token": "s3cret"}).status_code == 200
    finally:
        object.__setattr__(settings, "shared_publish_token", "")


def test_oversized_or_untitled_labs_are_refused():
    client = TestClient(app)
    assert client.post("/api/v1/shared-labs", json={"spec": {"subject": "physics"}}).status_code == 413


def test_cache_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("SHARED_CACHE", "0")
    assert shared_store.enabled() is False


def test_repeat_upload_is_answered_from_the_cache_without_gemini(tmp_path, monkeypatch):
    monkeypatch.setenv("SHARED_CACHE", "1")
    store = SharedLabStore(root=tmp_path)
    monkeypatch.setattr(shared_store, "_shared_store", store)
    img = _jpg()
    store.publish(spec=SPEC, image_b64_or_url=img)
    r = TestClient(app).post("/api/v1/diagram/analyze", json={"image": img, "mime": "image/jpeg", "build_3d": True})
    assert r.status_code == 200, r.text  # no Gemini key is configured in tests: only the cache can have answered
    assert r.json()["meta"]["cacheHit"] is True
