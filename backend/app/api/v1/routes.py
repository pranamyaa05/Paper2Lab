"""Backend API gateway, /api/v1 (layer 2). Each route hands off to one agent."""
from __future__ import annotations

import base64
import binascii
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from ...core.config import settings
from ...core.gemini import GeminiBusy, GeminiError, MODELS
from ...core.generation_trace import GenerationBudgetError
from ...agents.sandbox import CodeTimeout
from ...core.registry import registry
from ...agents.reconstruction import ReconstructionError, available as reconstruction_available

router = APIRouter(prefix="/api/v1")

MAX_IMAGE_BYTES = 8 * 1024 * 1024


class AnalyzeIn(BaseModel):
    image: str = Field(description="Base64 image, ideally a ≤768 px JPEG")
    mime: str = "image/jpeg"
    build_3d: bool = False
    confirmed_connection: tuple[str, str] | None = None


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


def _agents(request: Request):
    return request.app.state.agents


def _need_gemini(request: Request) -> None:
    if not _agents(request).gemini.enabled:
        raise HTTPException(503, "No GEMINI_API_KEY in .env, so Paper2Lab is in on-device mode.")


async def _guard(coro):
    try:
        return await coro
    except GeminiBusy as e:
        headers = _generation_headers(e)
        if e.retry_after_seconds is not None:
            headers["Retry-After"] = str(max(1, int(e.retry_after_seconds + .999)))
        raise HTTPException(e.status_code, str(e), headers=headers) from e
    except GeminiError as e:
        raise HTTPException(e.status_code, str(e), headers=_generation_headers(e)) from e
    except CodeTimeout as e:
        raise HTTPException(504, str(e), headers=_generation_headers(e)) from e
    except GenerationBudgetError as e:
        raise HTTPException(413, str(e), headers=_generation_headers(e)) from e
    except ReconstructionError as e:
        raise HTTPException(422, str(e), headers=_generation_headers(e)) from e


def _generation_headers(error):
    fields = {"X-Paper2Lab-Stage": getattr(error, "stage", None), "X-Paper2Lab-Error": getattr(error, "category", None),
              "X-Paper2Lab-Trace": getattr(error, "trace_id", None)}
    return {key: value for key, value in fields.items() if value}


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/status")
async def status(request: Request) -> dict[str, Any]:
    a = _agents(request)
    return {
        "gemini": a.gemini.enabled,
        "elevenlabs": a.voice.can_speak,
        "stt": a.voice.can_speak,
        "model": (a.gemini.eff.stats.last_model or settings.gemini_model) if a.gemini.enabled else None,
        "backend": "fastapi",
        "reconstruction": reconstruction_available(),
        "reconstructionModel": (settings.gemini_reconstruction_model or settings.gemini_model) if a.gemini.enabled else None,
        "reconstructionFallbackModel": (settings.gemini_reconstruction_fallback_model or None) if a.gemini.enabled else None,
        "reconstructionFallbackMode": settings.gemini_reconstruction_fallback_mode if a.gemini.enabled else None,
        "generationBudgets": {"parts": settings.scene_part_budget, "relationships": settings.scene_relationship_budget,
                              "triangles": settings.scene_triangle_budget, "glbBytes": settings.scene_glb_byte_budget},
        "localVision": a.reconstruction.local_vision is not None,
        "visionProvider": a.reconstruction.vision_order[0],
        "visionFallback": a.reconstruction.vision_order[1] if len(a.reconstruction.vision_order) > 1 else None,
    }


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
    """Vision agent → scientific reasoning & validation → simulation orchestrator."""
    if body.build_3d:
        if not _agents(request).reconstruction.vision_enabled:
            raise HTTPException(503, "The selected diagram vision provider is not configured on the server.")
    else:
        _need_gemini(request)
    try:
        size = len(base64.b64decode(body.image, validate=True))
    except (binascii.Error, ValueError) as e:
        raise HTTPException(400, "The image is not valid base64.") from e
    if size > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image too large; send a ≤768 px JPEG.")
    if body.build_3d:
        if body.confirmed_connection and any(len(endpoint) > 42 for endpoint in body.confirmed_connection):
            raise HTTPException(422, "Invalid terminal identifier.")
        return await _guard(_agents(request).reconstruction.from_image(body.image, body.confirmed_connection))
    return await _guard(_agents(request).orchestrator.from_image(body.image, body.mime))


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
