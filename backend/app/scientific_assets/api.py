"""Scientific asset repository API (/api/scientific-assets): NIH 3D, PubChem, and curated catalog."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from .binding import asset_render, experiment_spec
from .errors import PipelineError
from .nih import NIHProvider
from .pubchem import PubChemProvider
from .security import LocalRateLimiter
from .store import ScientificAssetStore, get_asset_store

router = APIRouter(prefix="/api/scientific-assets", tags=["Scientific asset retrieval"])
limiter = LocalRateLimiter()


@router.get("")
def assets(
    topic: str = "",
    subject: str | None = None,
    store: ScientificAssetStore = Depends(get_asset_store),
):
    return {"assets": [a.model_dump() for a in store.assets.search(topic, subject)]}


@router.get("/providers")
def providers():
    return {
        "NIH 3D": {
            "mode": "Public website discovery and verified per-entry downloads; no documented general API was found",
            "source": "https://3d.nih.gov/faqs",
            "license_policy": "Per-entry verified redistribution permission required",
        },
        "PubChem": {
            "mode": "Documented PUG REST; cached-first name/CID and source conformers",
            "source": "https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest",
        },
    }


@router.get("/nih/search")
def nih_search(
    request: Request,
    q: str = Query(min_length=1, max_length=100),
    store: ScientificAssetStore = Depends(get_asset_store),
):
    limiter.check(request, 30)
    return {"results": NIHProvider(registry=store.assets).discover(q)}


@router.get("/nih/entries/{id}")
def nih_entry(
    id: str,
    request: Request,
    store: ScientificAssetStore = Depends(get_asset_store),
):
    limiter.check(request, 30)
    return NIHProvider(registry=store.assets).entry(id)


@router.get("/nih/entry")
def nih_reference(
    request: Request,
    reference: str = Query(min_length=1, max_length=512),
    store: ScientificAssetStore = Depends(get_asset_store),
):
    limiter.check(request, 30)
    return NIHProvider(registry=store.assets).entry(reference)


class RetrievalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: int = Field(gt=0)


@router.post("/nih/entries/{id}/retrieve")
def nih_retrieve(
    id: str,
    body: RetrievalRequest,
    request: Request,
    store: ScientificAssetStore = Depends(get_asset_store),
):
    limiter.check(request, 10)
    from .nih_provider import NIHScientificAssetProvider

    provider = NIHScientificAssetProvider(store.assets, store)
    entry = provider.describe(id)
    hit = store.assets.get(f'nih-{entry["id"]}-{body.file_id}-v{entry["version"]}') is not None
    asset = provider.retrieve_asset(entry, body.file_id)
    return {
        "asset": asset.model_dump(),
        "cache_hit": hit,
        "render": asset_render(asset),
        "experiment_spec": experiment_spec(asset),
    }


@router.get("/molecules")
def molecule(
    request: Request,
    name: str = Query(min_length=1, max_length=100),
    store: ScientificAssetStore = Depends(get_asset_store),
):
    limiter.check(request, 30)
    asset, hit = PubChemProvider(store.assets).retrieve(name)
    return {
        "asset": asset.model_dump(),
        "cache_hit": hit,
        "render": asset_render(asset),
        "experiment_spec": experiment_spec(asset),
    }


@router.get("/item/{asset_id}")
def asset_detail(asset_id: str, store: ScientificAssetStore = Depends(get_asset_store)):
    asset = store.assets.get(asset_id)
    if asset is None:
        raise PipelineError("NOT_FOUND", "Scientific asset not found.", status=404)
    return {
        "asset": asset.model_dump(),
        "cache_hit": True,
        "render": asset_render(asset),
        "experiment_spec": experiment_spec(asset),
    }


@router.get("/blobs/{digest}.glb")
def blob(digest: str, store: ScientificAssetStore = Depends(get_asset_store)):
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise PipelineError("NOT_FOUND", "Asset not found.", status=404)
    data = store.read_blob(digest)
    if data is None:
        raise PipelineError("NOT_FOUND", "Asset not found.", status=404)
    return Response(
        data,
        media_type="model/gltf-binary",
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "ETag": f'"{digest}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
