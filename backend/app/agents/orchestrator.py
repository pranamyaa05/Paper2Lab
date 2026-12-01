"""
Simulation Orchestrator (layer 5): turns a validated reading of the diagram into the simulation the
frontend should run: a tested template (with the AI's part outlines and printed values), an
AI-designed generic simulation, or nothing, in which case the frontend shows its on-device 3D pop-up.
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from ..blender_engine.paper2lab_adapter import AdapterError, generate_glb
from ..core.blender import BlenderClient
from ..core.config import settings
from ..core.registry import template
from ..scientific_assets.resolver import resolve_upload_to_repository
from ..scientific_assets.store import get_asset_store
from .reasoning import Report, ScientificReasoningEngine
from .vision import VisionAgent

log = logging.getLogger("paper2lab.orchestrator")


class SimulationOrchestrator:
    def __init__(self, vision: VisionAgent, reasoning: ScientificReasoningEngine, blender: BlenderClient | None = None):
        self.vision = vision
        self.reasoning = reasoning
        self.blender = blender or BlenderClient()

    async def from_image(self, image_b64: str, mime: str) -> dict[str, Any]:
        raw, meta = await self.vision.perceive(image_b64, mime)
        return self.plan(raw, meta)

    def plan(self, raw: dict[str, Any], meta: dict[str, Any] | None = None) -> dict[str, Any]:
        if isinstance(raw, dict) and raw.get("template") in (None, "generic"):
            repo_match = resolve_upload_to_repository(raw, get_asset_store())
            if repo_match is not None:
                return repo_match
        spec, report = self.reasoning.validate(raw)
        
        # When valid generic scene primitives exist, generate separated 3D components via Blender Engine
        if spec and report.ok and spec.get("template") == "generic" and spec.get("scene"):
            try:
                title_str = str(spec.get("title", "model"))
                parts_str = str([p.get("id") for p in (spec.get("parts") or [])])
                h = hashlib.md5((title_str + parts_str).encode("utf-8")).hexdigest()[:8]
                model_stem = f"model_{h}"
                model_filename = f"{model_stem}.glb"
                
                out_dir = settings.blender_output_dir
                out_dir.mkdir(parents=True, exist_ok=True)
                glb_path = out_dir / model_filename

                generated = False
                # 1. Primary: Headless Blender Generator using blender_engine
                if settings.blender_executable.exists():
                    try:
                        res = generate_glb(
                            {"spec": spec, "validation": {"ok": True}},
                            blender_exe=settings.blender_executable,
                            generator_script=settings.blender_generator_script,
                            outdir=out_dir,
                            name=model_stem,
                        )
                        if glb_path.exists():
                            spec["modelUrl"] = f"/models/{model_filename}"
                            spec["manifestUrl"] = f"/models/{model_stem}_manifest.json"
                            report.repairs.append("compiled separated 3D components via Paper2Lab Blender Engine")
                            log.info("Compiled 3D model with blender_engine: %s", spec["modelUrl"])
                            generated = True
                    except (AdapterError, Exception) as err:
                        log.warning("blender_engine headless compilation skipped: %s", err)

                # 2. Secondary fallback: Live Blender MCP socket if running
                if not generated and self.blender.is_available():
                    try:
                        res_mcp = self.blender.generate_scene(spec, str(glb_path))
                        if res_mcp.get("success"):
                            spec["modelUrl"] = f"/models/{model_filename}"
                            report.repairs.append("generated high-fidelity separated component 3D model via Blender 5.3 MCP")
                            log.info("Generated 3D model with Blender MCP: %s", spec["modelUrl"])
                            generated = True
                    except Exception as err_mcp:
                        log.warning("Blender MCP generation skipped: %s", err_mcp)

            except Exception as e:
                log.warning("Blender 3D model generation pipeline failed/skipped: %s", e)

        return {"mode": self._mode(spec, report), "spec": spec if report.ok else None, "validation": report.to_json(), "note": self._note(spec, report, meta or {}), "meta": meta or {}}

    @staticmethod
    def _mode(spec: dict[str, Any] | None, report: Report) -> str:
        if not report.ok or not spec:
            return "none"
        return "template" if spec["template"] != "generic" else "generic"

    @staticmethod
    def _note(spec: dict[str, Any] | None, report: Report, meta: dict[str, Any]) -> str:
        cached = " (from cache, no AI cost)" if meta.get("cached") else ""
        if not report.ok or not spec:
            return f"Gemini couldn't build a reliable simulation ({'; '.join(report.errors)}), so you get the 3D pop-up instead{cached}."
        if spec["template"] != "generic":
            t = template(spec["template"]) or {}
            note = f"Gemini recognised {t.get('title', spec['template']).lower()} and loaded the matching tested simulation{cached}."
        else:
            note = f"Gemini built a custom simulation; the validation engine checked its formulas and scene{cached}."
        checks = [*report.repairs[:2], *report.warnings[:2]]
        return note + (f" Checks: {'; '.join(checks)}." if checks else "")
