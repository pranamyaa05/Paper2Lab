"""
Paper2Lab backend.

  UI ──► API gateway (/api/v1) ──► Vision agent ──► Reasoning & validation ──► Simulation orchestrator
                                └► Spatial tutor agent ──► actions for the 3D view
                                └► Voice agent (translation + speech)
  Every Gemini call passes through the efficiency layer (cache · coalesce · route · cool-down · pace).

The simulation itself runs in the browser at 60 fps from the same shared registry, so the backend is
never in the animation loop; the tutor receives a snapshot of the live state with each question.

Run:  uvicorn app.main:app --reload --port 8000   (from backend/)
"""
from __future__ import annotations

import logging
import socket
from contextlib import asynccontextmanager
from dataclasses import dataclass

# On Windows, prioritize IPv4 addresses during DNS resolution to avoid IPv6 hanging or timeout issues
_orig_getaddrinfo = socket.getaddrinfo
def _ipv4_first_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    res = _orig_getaddrinfo(host, port, family, type, proto, flags)
    return sorted(res, key=lambda x: 0 if x[0] == socket.AF_INET else 1)
socket.getaddrinfo = _ipv4_first_getaddrinfo

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .agents.orchestrator import SimulationOrchestrator
from .agents.organic import OrganicGeneratorAgent
from .agents.reasoning import ScientificReasoningEngine
from .agents.reconstruction import ReconstructionAgent
from .agents.tutor import SpatialTutorAgent
from .agents.vision import VisionAgent
from .agents.voice import VoiceAgent
from .api.v1.routes import router
from .core.blender import BlenderClient
from .core.config import settings
from .core.efficiency import Efficiency
from .core.gemini import GeminiClient
from .scientific_assets.api import router as scientific_assets_router
from .scientific_assets.errors import PipelineError
from .core.observability import Monitor, MonitorMiddleware, router as monitoring_router

logging.basicConfig(level=logging.INFO, format="[paper2lab] %(message)s")


@dataclass
class Agents:
    gemini: GeminiClient
    blender: BlenderClient
    orchestrator: SimulationOrchestrator
    tutor: SpatialTutorAgent
    voice: VoiceAgent
    reconstruction: ReconstructionAgent
    organic: OrganicGeneratorAgent


def build_agents(http: httpx.AsyncClient, cache: bool = True) -> Agents:
    gemini = GeminiClient(Efficiency(settings.cache_dir if cache else None, settings.gemini_rpm), http)
    blender = BlenderClient()
    return Agents(
        gemini=gemini,
        blender=blender,
        orchestrator=SimulationOrchestrator(VisionAgent(gemini), ScientificReasoningEngine(), blender),
        tutor=SpatialTutorAgent(gemini),
        voice=VoiceAgent(gemini, http),
        reconstruction=ReconstructionAgent(gemini),
        organic=OrganicGeneratorAgent(gemini),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.monitor = Monitor()
    async with httpx.AsyncClient() as http:
        app.state.agents = build_agents(http)
        yield


app = FastAPI(title="Paper2Lab API", version="1.0.0", lifespan=lifespan)
app.add_middleware(MonitorMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
app.include_router(scientific_assets_router)


@app.exception_handler(PipelineError)
async def _scientific_asset_error(_request, error: PipelineError):
    return JSONResponse(
        {"error": {"code": error.code, "message": error.message, "retryable": error.retryable}},
        status_code=error.status,
    )
app.include_router(monitoring_router)
