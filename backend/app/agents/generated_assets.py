"""Persist finished scenes and their individual meshes in the local asset library."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import tempfile
from pathlib import Path

from ..core.config import settings
from .asset_processing import component_nodes, read_glb


def write_asset(path: Path, payload: bytes) -> None:
    if path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(payload)
            output.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def archive_model(model: str, spec: dict, directory: Path | None = None) -> dict:
    import numpy as np
    import trimesh

    directory = directory if directory is not None else settings.generated_asset_dir
    prefix, separator, encoded = model.partition(",")
    if separator != "," or prefix != "data:model/gltf-binary;base64":
        raise ValueError("Generated model is missing its GLB data URI")
    data = base64.b64decode(encoded, validate=True)
    if not 20 <= len(data) <= settings.scene_glb_byte_budget:
        raise ValueError("Generated model is outside the GLB byte budget")
    document, _ = read_glb(data)
    if any("uri" in item for item in (*document.get("buffers", []), *document.get("images", []))):
        raise ValueError("Generated GLBs must be self-contained")
    nodes = component_nodes(document)
    if not 0 < len(nodes) <= settings.scene_part_budget:
        raise ValueError("Generated model is outside the component budget")
    digest = hashlib.sha256(data).hexdigest()
    manifest_path = directory / "index" / f"{digest}.json"
    stats = {"state": "stored", "modelId": digest, "parts": len(nodes), "reused": manifest_path.is_file()}
    if stats["reused"]:
        return stats

    scene = trimesh.load_scene(io.BytesIO(data), file_type="glb")
    names = {part["id"]: part.get("name") for part in spec.get("parts", [])}
    components = []
    for id, node in nodes.items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", id):
            raise ValueError("Generated model has an invalid component ID")
        world, geometry = scene.graph[node["name"]]
        body = scene.geometry[geometry].copy()
        if not np.isfinite(body.vertices).all() or not len(body.faces):
            raise ValueError("Generated component has invalid geometry")
        # Geometry coordinates are local to the node. Keep the original pose in the manifest.
        asset = body.export(file_type="glb", include_normals=True)
        read_glb(asset)
        asset_id = hashlib.sha256(asset).hexdigest()
        write_asset(directory / "components" / f"{asset_id}.glb", asset)
        components.append({
            "id": id, "name": names.get(id) or id, "asset": f"components/{asset_id}.glb",
            "sourceNode": node["name"], "worldTransform": world.tolist(), "extras": node["extras"],
        })
    write_asset(directory / "models" / f"{digest}.glb", data)
    manifest = {
        "version": 1, "id": digest, "title": spec.get("title"), "subject": spec.get("subject"),
        "assemblyStatus": spec.get("assemblyStatus", "generated"),
        "model": f"models/{digest}.glb", "bytes": len(data), "components": components,
        "animations": [animation.get("name") for animation in document.get("animations", [])],
    }
    write_asset(manifest_path, json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode())
    return stats
