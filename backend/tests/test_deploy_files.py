import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_n8n_workflow_is_importable_and_wired():
    wf = json.loads((ROOT / "deploy/n8n/paper2lab-ci-cd.json").read_text())
    names = {n["name"] for n in wf["nodes"]}
    for src, outs in wf["connections"].items():
        assert src in names
        for branch in outs["main"]:
            assert all(t["node"] in names for t in branch)
    assert {"GitHub push webhook", "Pull and run CI", "Deploy", "Roll back"} <= names
    assert next(n for n in wf["nodes"] if n["type"] == "n8n-nodes-base.webhook")["parameters"]["path"] == "paper2lab-deploy"


def test_compose_has_s3_and_no_secrets_are_committed():
    import yaml

    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    assert {"web", "api", "minio"} <= set(compose["services"])
    for path in ("docker-compose.yml", "deploy/Dockerfile.backend", "deploy/DEPLOY.md", "deploy/n8n/paper2lab-ci-cd.json", "scripts/check_s3.py"):
        text = (ROOT / path).read_text()
        assert "hf_" not in text and "AIza" not in text and "sk_" not in text, path


def test_service_worker_keeps_shared_labs_offline():
    sw = (ROOT / "public/sw.js").read_text()
    assert "shared-labs" in sw and "scientific-assets" in sw and "p2l-data" in sw


def test_shared_store_keeps_no_photo_by_default(tmp_path):
    import base64

    import cv2
    import numpy as np

    from app.scientific_assets.shared_store import SharedLabStore

    img = np.full((64, 64, 3), 240, np.uint8)
    cv2.circle(img, (32, 32), 14, (40, 80, 200), -1)
    b64 = base64.b64encode(cv2.imencode(".jpg", img)[1].tobytes()).decode()
    store = SharedLabStore(root=tmp_path)
    record = store.publish(spec={"template": "generic", "subject": "physics", "title": "T", "parts": []}, image_b64_or_url=b64)
    assert record["imageUrl"] is None  # only a hash of the photo is kept
    assert store._load_full_record("../../etc/passwd") is None
