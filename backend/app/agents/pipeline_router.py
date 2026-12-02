"""Which pipeline builds which diagram. Read this first: it is the whole plan in one place.

  biology     verified NIH 3D / curated model  ->  shared cache  ->  TRELLIS (time limited)  ->  CAD builder
  chemistry   Gemini-written CAD (Manifold3D); the browser draws flames, bubbles, rays and flows
  physics     several different routes, chosen by what the diagram is:
                circuits         stored component GLBs (resistor, battery, lamp...) joined at their terminals,
                                 with a netlist checked by scientific_assembly and solved live in the browser
                reference labs   hand-made templates with real equations (pulley on an incline, DC motor)
                stored models    ready GLBs from the asset catalogue (spring-mass, Atwood pulley, ...)
                layouts          parts placed by checked spatial relations (component_assembly)
                formula CAD      Gemini-written geometry plus formulas (orbits, optics, atom, p-n junction, pendulum)

Verified-model and shared-lab lookups run for every subject; TRELLIS is for biology only.
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from ..core.config import settings
from ..scientific_assets import shared_store
from ..scientific_assets.resolver import resolve_upload_to_repository
from ..scientific_assets.store import get_asset_store

log = logging.getLogger("paper2lab.router")

# Physics topics that sound like circuits but are not (the circuit engine would reject them).
_NOT_A_CIRCUIT = re.compile(r"\b(p-n|pn\s+junction|semiconductor|diode|atom|bohr|lever|pulley|lens|prism|ray|optics|motor)\b", re.I)
_CIRCUIT_WORDS = re.compile(r"\b(?:resistor|inductor|capacitor|voltage source|circuit|ammeter|voltmeter)\b", re.I)


def looks_like_circuit(plan: Any, motor_reference: bool = False) -> bool:
    """True when the recognised plan is an electrical circuit that the component library and solver should build."""
    if plan.circuit is not None:
        return True
    labels = [plan.title, *(part.name for part in plan.parts)]
    if plan.code or plan.subject != "physics" or motor_reference or _NOT_A_CIRCUIT.search(" ".join(labels)):
        return False
    return any(_CIRCUIT_WORDS.search(label) for label in labels)


async def early_resolution(raw: dict[str, Any], image: str, gemini: Any) -> dict[str, Any] | None:
    """Answers that need no CAD: a verified model, another student's lab, or (biology only) a TRELLIS mesh.

    Returns the finished result, or None to let the CAD builder carry on.
    """
    verified = await asyncio.to_thread(resolve_upload_to_repository, raw, get_asset_store())
    if verified is not None:
        log.info("Matched a verified repository model: %s", verified.get("meta", {}).get("assetId"))
        return verified
    if shared_store.enabled():
        reused = await asyncio.to_thread(shared_store.get_shared_store().lookup_concept, raw)
        if reused is not None:
            log.info("Reused a shared lab for %r", raw.get("title"))
            return reused
    if settings.auto_trellis and str(raw.get("subject", "")).lower() == "biology":
        try:
            from .organic import OrganicGeneratorAgent

            log.info("No verified model for %r; trying TRELLIS (up to %ss)", raw.get("title"), settings.trellis_timeout_s)
            return await asyncio.wait_for(OrganicGeneratorAgent(gemini).generate(image, "trellis", raw), settings.trellis_timeout_s)
        except Exception as exc:  # noqa: BLE001 - any failure just hands over to the CAD builder
            log.info("TRELLIS skipped (%s); building with the CAD pipeline", exc)
    return None
