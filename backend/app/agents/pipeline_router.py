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

# Electrical parts that appear as labels in a circuit diagram.
_ELECTRICAL = re.compile(
    r"\b(resistors?|inductors?|capacitors?|batter(?:y|ies)|cells?|voltage sources?|(?:light )?bulbs?|lamps?|leds?|"
    r"switch(?:es)?|ammeters?|voltmeters?|rheostats?|ground|galvanometers?)\b", re.I)
_CIRCUIT_TITLE = re.compile(r"\bcircuits?\b", re.I)
# Physics topics that contain electrical parts but are built from code, not by the circuit engine.
_OTHER_TOPIC = re.compile(
    r"\b(p-?n\s+junction|junction diode|semiconductor|atom\w*|bohr|lever|pulley|lens(?:es)?|prism|optics|dispersion|refraction|"
    r"motor|generator|dynamo|pendulum|incline|magnet\w*|transformer)\b", re.I)
# Words that mark chemistry apparatus and reactions.
_CHEMISTRY = re.compile(
    r"\b(beakers?|flasks?|test tubes?|boiling tubes?|bunsen|burner|burette|pipette|condenser|reflux|distillation|titration|"
    r"electrolysis|electrolyte|anode|cathode|reagent|precipitate|acids?|alkali|solution|reaction|ester|litmus|indicator|"
    r"crucible|tripod|gauze|retort|delivery tube|trough|salt bridge|galvanic)\b", re.I)
_PHYSICS_ONLY = re.compile(r"\b(resistor|inductor|capacitor|ammeter|voltmeter|lens|prism|pulley|lever|pendulum|spring|incline|mass)\b", re.I)


def electrical_kinds(plan: Any) -> set[str]:
    """The distinct kinds of electrical part named in the diagram's labels."""
    found = set()
    for label in (part.name for part in plan.parts):
        for m in _ELECTRICAL.finditer(label):
            found.add(m.group(1).lower().rstrip("s").replace("batterie", "battery"))
    return found


def looks_like_circuit(plan: Any, motor_reference: bool = False) -> bool:
    """True when the diagram is an electrical circuit for the component library and solver.

    Only physics diagrams qualify: a chemistry or biology plan never uses the circuit engine, even if Gemini attached a
    `circuit` field to it. Gemini-written `code` does not disqualify a circuit (it sometimes writes code for one anyway).
    """
    if plan.subject != "physics" or motor_reference:
        return False
    if plan.circuit is not None:
        return True
    titled = bool(_CIRCUIT_TITLE.search(plan.title))
    if _OTHER_TOPIC.search(plan.title):
        return False  # "PN junction diode circuit", "motor circuit" ...: built from code, unless Gemini gave a real netlist (above)
    kinds = electrical_kinds(plan)
    return (titled and bool(kinds)) or len(kinds) >= 3 or (titled and len(plan.parts) >= 3)


def sanitize_raw(raw: dict[str, Any]) -> dict[str, Any]:
    """Fix what Gemini gets wrong before routing: a circuit netlist on a non-physics diagram, and chemistry labelled physics."""
    if not isinstance(raw, dict):
        return raw
    labels = " ".join([str(raw.get("title", "")), str(raw.get("concept", "")), *(str(p.get("name", "")) for p in raw.get("parts") or [] if isinstance(p, dict))])
    subject = str(raw.get("subject", "")).lower()
    if subject == "physics":
        chem = len(set(m.group(1).lower() for m in _CHEMISTRY.finditer(labels)))
        if chem >= 3 and not _PHYSICS_ONLY.search(labels) and not _CIRCUIT_TITLE.search(str(raw.get("title", ""))):
            raw = {**raw, "subject": "chemistry"}
            log.info("Subject corrected from physics to chemistry for %r", raw.get("title"))
            subject = "chemistry"
    if subject != "physics" and raw.get("circuit"):
        raw = {**raw, "circuit": None}
        log.info("Ignored a circuit netlist on a %s diagram: %r", subject, raw.get("title"))
    return raw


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
