"""Local content-addressed blob store and service container for scientific assets."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from .registry import ScientificAssetRegistry
from .storage import storage

ROOT = Path(__file__).resolve().parents[3]


class ScientificAssetStore:
    def __init__(self, root: Path | None = None):
        default_root = Path(os.getenv("PAPER2LAB_DATA_DIR", str(ROOT / ".cache" / "scientific_assets")))
        self.root = Path(root) if root else default_root
        self.root.mkdir(parents=True, exist_ok=True)
        self.assets = ScientificAssetRegistry(self.root)
        self.blobs = storage(self.root / "assets")

    def asset(self, data: bytes) -> str:
        digest = self.blobs.put(data)
        return f"/api/scientific-assets/blobs/{digest}.glb"

    def read_blob(self, digest: str) -> bytes | None:
        return self.blobs.read(digest)


@lru_cache(maxsize=1)
def get_asset_store() -> ScientificAssetStore:
    return ScientificAssetStore()
