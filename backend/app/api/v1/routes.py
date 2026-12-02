"""Backend API gateway, /api/v1 (layer 2). Each route hands off to one agent."""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import os
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from ...blender_engine.paper2lab_adapter import AdapterError, generate_glb, to_blender_spec
from ...core.config import settings
from ...core.gemini import GeminiBusy, GeminiError, MODELS
from ...core.generation_trace import GenerationBudgetError
from ...core.registry import registry
from ...agents.reconstruction import ReconstructionError, available as reconstruction_available
from ...agents.sandbox import CodeTimeout
from ...scientific_assets.resolver import resolve_upload_to_repository
from ...scientific_assets import shared_store
from ...scientific_assets.shared_store import get_shared_store
from ...scientific_assets.store import get_asset_store

router = APIRouter(prefix="/api/v1")

MAX_IMAGE_BYTES = 8 * 1024 * 1024


class AnalyzeIn(BaseModel):
    image: str = Field(description="Base64 image, ideally a ≤768 px JPEG")
    mime: str = "image/jpeg"
    build_3d: bool = False


class OrganicGenerateIn(BaseModel):
    image: str = Field(description="Base64 diagram image")
    method: Literal["trellis", "blender_organic"]
    spec: dict[str, Any] | None = None


class LabSnapshot(BaseModel):
    """The live simulation state, sent from the browser where the physics runs."""
    title: str | None = None
    template: str | None = None
    equations: list[str] = []
    parts: list[dict[str, Any]] = []
    params: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    readout: dict[str, Any] | None = None
    circuit_components: list[dict[str, str]] = Field(default_factory=list, max_length=128)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    language: str = "en-IN"
    history: list[dict[str, str]] = Field(default=[], max_length=8)
    lab: LabSnapshot


class TranslateIn(BaseModel):
    texts: list[str] = Field(max_length=60)
    language: str
    ui: bool = False


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=2500)
    language: str = "en-IN"
    before: str = Field(default="", max_length=400)  # the sentence spoken just before, so the tone carries over
    after: str = Field(default="", max_length=400)


class BlenderGenerateIn(BaseModel):
    spec: dict[str, Any]
    name: str = "custom_model"


def _agents(request: Request):
    return request.app.state.agents


def _need_gemini(request: Request) -> None:
    if not _agents(request).gemini.enabled:
        raise HTTPException(503, "No GEMINI_API_KEY in .env, so Paper2Lab is in on-device mode.")


async def _guard(coro):
    try:
        return await coro
    except GeminiBusy as e:
        raise HTTPException(503, str(e)) from e
    except GeminiError as e:
        raise HTTPException(502, str(e)) from e
    except CodeTimeout as e:
        raise HTTPException(504, str(e)) from e
    except GenerationBudgetError as e:
        raise HTTPException(413, str(e)) from e
    except ReconstructionError as e:
        raise HTTPException(422, str(e)) from e


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/status")
async def status(request: Request) -> dict[str, Any]:
    a = _agents(request)
    cli_ok = settings.blender_executable.exists()
    mcp_ok = a.blender.is_available()
    return {
        "gemini": a.gemini.enabled,
        "elevenlabs": a.voice.can_speak,
        "blender": cli_ok or mcp_ok,
        "blender_details": {
            "cli": cli_ok,
            "mcp": mcp_ok,
            "executable": str(settings.blender_executable) if cli_ok else None,
            "engine": "blender_engine_v0.1.0",
        },
        "stt": a.voice.can_speak,
        "model": (a.gemini.eff.stats.last_model or settings.gemini_model) if a.gemini.enabled else None,
        "backend": "fastapi",
        "reconstruction": reconstruction_available(),
        "s3": get_shared_store().status(),
    }


@router.post("/blender/generate")
async def generate_blender_model(body: BlenderGenerateIn) -> dict[str, Any]:
    """Compile a lab spec into a separated component .glb/.blend via Paper2Lab Blender Engine."""
    if not settings.blender_executable.exists():
        raise HTTPException(503, f"Blender executable not found at {settings.blender_executable}")

    import re
    safe_name = re.sub(r"[^A-Za-z0-9_]+", "_", body.name).strip("_")[:58]
    if not safe_name or not safe_name[0].isalpha():
        safe_name = "model_" + safe_name

    out_dir = settings.blender_output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        proc = generate_glb(
            {"spec": body.spec, "validation": {"ok": True}},
            blender_exe=settings.blender_executable,
            generator_script=settings.blender_generator_script,
            outdir=out_dir,
            name=safe_name,
        )
    except AdapterError as e:
        raise HTTPException(400, f"Cannot convert spec to Blender geometry: {e}")
    except Exception as e:
        raise HTTPException(500, f"Blender generation error: {e}")

    glb_file = out_dir / f"{safe_name}.glb"
    manifest_file = out_dir / f"{safe_name}_manifest.json"

    manifest_data = {}
    if manifest_file.exists():
        try:
            import json
            manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    return {
        "ok": glb_file.exists(),
        "name": safe_name,
        "glb_url": f"/models/{safe_name}.glb" if glb_file.exists() else None,
        "blend_url": f"/models/{safe_name}.blend",
        "manifest_url": f"/models/{safe_name}_manifest.json" if manifest_file.exists() else None,
        "manifest": manifest_data,
    }


@router.get("/blender/builders")
async def list_blender_builders() -> dict[str, Any]:
    """Return the registry of controlled geometry builders from blender_generator."""
    if not settings.blender_executable.exists():
        raise HTTPException(503, "Blender executable not found")

    import json
    import subprocess
    cmd = [
        str(settings.blender_executable),
        "-b",
        "--factory-startup",
        "--python",
        str(settings.blender_generator_script),
        "--",
        "--list-builders",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    if proc.returncode != 0:
        raise HTTPException(500, f"Failed to list builders: {proc.stderr}")

    try:
        # Find JSON in stdout
        out = proc.stdout
        start = out.find("{")
        end = out.rfind("}")
        return json.loads(out[start : end + 1])
    except Exception as e:
        raise HTTPException(500, f"Failed to parse builders catalogue: {e}")


@router.get("/usage")
async def usage(request: Request) -> dict[str, Any]:
    eff = _agents(request).gemini.eff
    s = eff.stats
    return {
        "requests": s.requests,
        "cacheHits": s.cache_hits,
        "coalesced": s.coalesced,
        "skippedBusy": s.skipped_busy,
        "failures": s.failures,
        "tokens": {"input": s.input_tokens, "output": s.output_tokens, "thinking": s.thinking_tokens},
        "byTask": s.by_task,
        "cooling": eff.cooldown.cooling(MODELS),
        "perMinute": eff.limiter.per_minute,
    }


@router.get("/registry")
async def get_registry() -> dict[str, Any]:
    """The shared component & simulation registry, so any client sees the same parts and ranges."""
    return registry()


@router.post("/diagram/analyze")
async def analyze(body: AnalyzeIn, request: Request) -> dict[str, Any]:
    """Vision agent → S3 shared cache → NIH 3D / curated biology / PubChem → TRELLIS HF → 3D CAD reconstruction."""
    try:
        size = len(base64.b64decode(body.image, validate=True))
    except (binascii.Error, ValueError) as e:
        raise HTTPException(400, "The image is not valid base64.") from e
    if size > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image too large; send a ≤768 px JPEG.")
    if shared_store.enabled():
        cached_hit = await asyncio.to_thread(get_shared_store().lookup_image, body.image)
        if cached_hit is not None:
            return cached_hit
    _need_gemini(request)
    if body.build_3d:
        return await _guard(_agents(request).reconstruction.from_image(body.image))
    return await _guard(_agents(request).orchestrator.from_image(body.image, body.mime))


class SharedLabIn(BaseModel):
    spec: dict[str, Any]
    values: dict[str, Any] = {}
    imageUrl: str | None = None
    note: str | None = None


@router.get("/shared-labs")
async def list_shared_labs() -> dict[str, Any]:
    """List saved & S3-synced experiments available across users without re-running Gemini."""
    store = get_shared_store()
    return {"items": await asyncio.to_thread(store.list_entries, 40), "storage": store.status()}


@router.get("/shared-labs/{lab_id}")
async def get_shared_lab(lab_id: str) -> dict[str, Any]:
    record = await asyncio.to_thread(get_shared_store()._load_full_record, lab_id)
    if record is None:
        raise HTTPException(404, "Shared lab not found.")
    return record


@router.post("/shared-labs")
async def publish_shared_lab(body: SharedLabIn, x_shared_token: str | None = Header(default=None)) -> dict[str, Any]:
    if settings.shared_publish_token and x_shared_token != settings.shared_publish_token:
        raise HTTPException(403, "Publishing needs the shared-cache token.")
    if len(json.dumps(body.spec, default=str)) > 4_000_000 or not str(body.spec.get("title", "")).strip():
        raise HTTPException(413, "That lab is too large or has no title.")
    store = get_shared_store()
    rec = await asyncio.to_thread(
        store.publish,
        spec=body.spec,
        values=body.values,
        image_b64_or_url=body.imageUrl,
        note=body.note,
    )
    return {"item": rec, "storage": store.status()}


@router.post("/diagram/generate-organic")
async def generate_organic(body: OrganicGenerateIn, request: Request) -> dict[str, Any]:
    """Generate/re-segment a biological 3D model via HuggingFace TRELLIS or Blender 5.3 Organic Cutaway."""
    if body.method == "blender_organic":
        _need_gemini(request)
    try:
        size = len(base64.b64decode(body.image, validate=True))
    except (binascii.Error, ValueError) as e:
        raise HTTPException(400, "The image is not valid base64.") from e
    if size > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image too large; send a ≤768 px JPEG.")
    try:
        return await _guard(_agents(request).organic.generate(body.image, body.method, body.spec))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"3D organic generator failed: {e}") from e


@router.post("/tutor/ask")
async def ask(body: AskIn, request: Request) -> dict[str, Any]:
    """Spatial tutor: grounding, action planning and a grounded explanation."""
    _need_gemini(request)
    return await _guard(_agents(request).tutor.ask(body.question, body.lab.model_dump(), body.language, body.history))


class ComponentModelIn(BaseModel):
    variant: Literal["wirewound_rheostat"]


@router.post("/component/model")
async def component_model(body: ComponentModelIn, request: Request) -> dict[str, Any]:
    _need_gemini(request)
    return await _guard(_agents(request).reconstruction.component_model(body.variant))


class AssemblyReplacementIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: str = Field(pattern=r"^[A-Za-z0-9_-]{24}$")
    target: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")
    replacement: str = Field(min_length=1, max_length=70, pattern=r"^[\w][\w .()/-]*$")


@router.post("/component/replace")
async def replace_assembly_component(body: AssemblyReplacementIn, request: Request) -> dict[str, Any]:
    _need_gemini(request)
    return await _guard(_agents(request).reconstruction.replace_assembled_component(body.revision, body.target, body.replacement))


@router.post("/voice/translate")
async def translate(body: TranslateIn, request: Request) -> dict[str, Any]:
    _need_gemini(request)
    return await _guard(_agents(request).voice.translate(body.texts, body.language, body.ui))


@router.post("/voice/speak")
async def speak(body: SpeakIn, request: Request) -> Response:
    voice = _agents(request).voice
    if not voice.can_speak:
        raise HTTPException(503, "No ELEVENLABS_API_KEY in .env.")
    try:
        return Response(await voice.speak(body.text, body.language, body.before, body.after), media_type="audio/mpeg")
    except Exception as e:  # noqa: BLE001 - surface any provider failure as a clean 502
        raise HTTPException(502, f"ElevenLabs error: {e}") from e


@router.post("/voice/transcribe")
async def transcribe(request: Request, language: str = "") -> dict[str, Any]:
    """Raw audio body (webm, mp4, wav...) -> {text, language}. Lets students ask in their own language."""
    voice = _agents(request).voice
    if not voice.can_speak:
        raise HTTPException(503, "No ELEVENLABS_API_KEY in .env.")
    audio = await request.body()
    if not audio or len(audio) > MAX_IMAGE_BYTES:
        raise HTTPException(413 if audio else 400, "Send a short audio clip (up to 8 MB).")
    try:
        return await voice.transcribe(audio, request.headers.get("content-type", ""), language)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"ElevenLabs transcription error: {e}") from e
