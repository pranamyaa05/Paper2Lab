"""
Spatial AI Tutor Agent (layer 7).

 * Object grounding   maps the question onto the 3D model's own part ids (the shared registry ids).
 * Action generation  plans what the 3D view should do: highlight, focus the camera, rotate the model,
                      change a slider, or run one of the lab's demonstrations.
 * Explanation        a short, grounded answer from Gemini, given a snapshot of the live simulation
                      (slider values and readouts) taken in the browser, where the physics runs.

Every action is checked against the lab's real part ids, parameter ranges and demonstrations.
"""
from __future__ import annotations

import math
import re
from typing import Any

from ..core.gemini import GeminiClient

LANG_NAMES = {"en": "English", "hi": "Hindi", "kn": "Kannada", "ta": "Tamil", "te": "Telugu", "bn": "Bengali", "mr": "Marathi", "gu": "Gujarati", "ml": "Malayalam", "pa": "Punjabi", "or": "Odia", "as": "Assamese", "es": "Spanish", "fr": "French"}
ROTATE_WORDS = re.compile(r"\b(rotate|spin it|turn it|all sides|other side|from behind|around it|360)\b")
REVERSE_WORDS = re.compile(r"\b(reverse|flip|invert|opposite|other way|clockwise|anticlockwise|counterclockwise)\b")
SHOW_WORDS = re.compile(r"\b(show|demonstrate|demo|run|fire|trigger|watch|try|reverse|flip|invert|stimulate|drop|drip|restart|reset)\b")
NON_EXECUTING_QUESTIONS = re.compile(r"\b(what if|what would happen|why|explain|don't|do not)\b", re.IGNORECASE)
REPLACE_FIELDS = {
    "resistor": {"resistanceOhms": (1e-9, 1e12)},
    "bulb": {"resistanceOhms": (1e-9, 1e12)},
    "inductor": {"inductanceHenries": (1e-12, 1e6), "initialCurrentAmps": (-1e9, 1e9)},
    "capacitor": {"capacitanceFarads": (1e-15, 1e3), "initialVoltageVolts": (-1e9, 1e9)},
    "voltage_source": {"voltageVolts": (-1e9, 1e9), "amplitudeVolts": (0, 1e6),
                       "frequencyHertz": (0, 1e6), "phaseRadians": (-2 * math.pi, 2 * math.pi)},
    "switch": {"closed": None, "onResistanceOhms": (1e-9, 1e12)},
}


def replacement_action(lab: dict[str, Any], proposal: Any) -> dict[str, Any] | None:
    if not isinstance(proposal, dict) or set(proposal) - {"type", "target_id", "new_component_type", "parameters"}:
        return None
    target = proposal.get("target_id")
    component_type = proposal.get("new_component_type")
    parameters = proposal.get("parameters", {})
    if proposal.get("type") != "replace_component" or not isinstance(target, str) or not isinstance(component_type, str):
        return None
    part_ids = {p["id"] for p in lab.get("parts", [])}
    circuit_ids = {p.get("id") for p in lab.get("circuit_components", []) if p.get("type") in REPLACE_FIELDS}
    rules = REPLACE_FIELDS.get(component_type)
    if target not in part_ids.intersection(circuit_ids) or rules is None or not isinstance(parameters, dict):
        return None
    for key, value in parameters.items():
        if key not in rules:
            return None
        bounds = rules[key]
        if bounds is None:
            if type(value) is not bool:
                return None
        elif type(value) not in (int, float) or not bounds[0] <= value <= bounds[1]:
            return None
    if component_type == "voltage_source" and parameters.get("amplitudeVolts", 0) > 0 and parameters.get("frequencyHertz", 0) <= 0:
        return None
    return {"type": "replace_component", "target_id": target, "new_component_type": component_type, "parameters": parameters}


def _words(s: str) -> str:
    return " " + re.sub(r"[^a-z0-9 ]", " ", s.lower()) + " "


def ground(question: str, parts: list[dict[str, Any]]) -> str | None:
    """The part the question is about, by its name or id. Longer, more specific matches win."""
    q = _words(question)
    best: tuple[int, str] | None = None
    for p in parts:
        name = re.sub(r"\(.*?\)", "", str(p.get("name", ""))).lower().strip()
        score = 10 if name and f" {name} " in q else 0
        score += 3 * sum(1 for tok in name.split() if len(tok) >= 4 and f" {tok.rstrip('s')}" in q)
        score += 2 if f" {str(p.get('id', '')).lower()} " in q else 0
        if score and (best is None or score > best[0]):
            best = (score, p["id"])
    return best[1] if best else None


def plan_actions(question: str, lab: dict[str, Any], ai: dict[str, Any] | None, grounded: str | None) -> list[dict[str, Any]]:
    """Merge the AI's suggestions with local grounding into a safe, ordered action list."""
    ai = ai or {}
    part_ids = {p["id"] for p in lab.get("parts", [])}
    params = {p["id"]: p for p in lab.get("params", [])}
    demos = {a["id"] for a in lab.get("actions", [])}
    actions: list[dict[str, Any]] = []
    if "replace_component" in ai:
        if NON_EXECUTING_QUESTIONS.search(question):
            return []
        replacement = replacement_action(lab, ai["replace_component"])
        return [replacement] if replacement else []

    target = ai.get("highlight") if ai.get("highlight") in part_ids else grounded
    if target:
        actions.append({"type": "highlight", "part": target})
        if ai.get("focus", True) is not False:
            actions.append({"type": "focus", "part": target})

    circuit_settings = bool(lab.get("circuit_components"))
    proposed_settings = ai.get("set")
    settings = proposed_settings if isinstance(proposed_settings, dict) else {}
    for pid, value in settings.items():
        p = params.get(pid)
        if circuit_settings and (NON_EXECUTING_QUESTIONS.search(question) or p and type(value) in (int, float) and not p["min"] <= value <= p["max"]):
            continue
        if p and isinstance(value, (int, float)) and not isinstance(value, bool):
            actions.append({"type": "set", "param": pid, "value": min(p["max"], max(p["min"], float(value)))})

    q_low = question.lower()
    trigger = ai.get("trigger")
    triggered = False
    if trigger in demos:
        actions.append({"type": "trigger", "action": trigger})
        triggered = True
    elif REVERSE_WORDS.search(q_low) and "reverse" in demos:
        actions.append({"type": "trigger", "action": "reverse"})
        triggered = True
    elif SHOW_WORDS.search(q_low):
        for d in demos:
            if d in q_low or any(w in q_low for w in d.split("_")):
                actions.append({"type": "trigger", "action": d})
                triggered = True
                break

    if not triggered and REVERSE_WORDS.search(q_low) and not any(a["type"] == "set" for a in actions):
        rev_param = next(
            (p for p in lab.get("params", []) if re.match(r"^(reverse|direction|polarity|current_dir)$", str(p.get("id", "")), re.I)),
            None,
        ) or next(
            (p for p in lab.get("params", []) if isinstance(p.get("min"), (int, float)) and p["min"] < 0 and re.search(r"voltage|current|speed|velocity|torque|direction|polarity", f"{p.get('id','')} {p.get('label','')}", re.I)),
            None,
        )
        if rev_param:
            cur = float(rev_param.get("value", 0) or 0)
            pmin, pmax = float(rev_param["min"]), float(rev_param["max"])
            nxt = (0.0 if cur >= 0.5 else 1.0) if (pmin == 0 and pmax == 1) else (pmin if cur == 0 else -cur)
            actions.append({"type": "set", "param": rev_param["id"], "value": min(pmax, max(pmin, nxt))})

    if ai.get("rotate") is True or ROTATE_WORDS.search(q_low):
        actions.append({"type": "rotate"})
    return actions


class SpatialTutorAgent:
    def __init__(self, gemini: GeminiClient):
        self.gemini = gemini

    async def ask(self, question: str, lab: dict[str, Any], language: str = "en", history: list[dict[str, str]] | None = None) -> dict[str, Any]:
        grounded = ground(question, lab.get("parts", []))
        lang = LANG_NAMES.get(language[:2], "English")
        snapshot = {
            "title": lab.get("title"),
            "template": lab.get("template"),
            "equations": lab.get("equations", []),
            "parts": [{"id": p["id"], "name": p.get("name")} for p in lab.get("parts", [])],
            "params": [{k: p.get(k) for k in ("id", "label", "unit", "min", "max", "value")} for p in lab.get("params", [])],
            "demos": [a["id"] for a in lab.get("actions", [])],
            "now": lab.get("readout"),
            "circuit_components": lab.get("circuit_components", []),
        }
        turns = [f"{'Student' if h.get('role') == 'you' else 'Bubbles'}: {str(h.get('text', ''))[:300]}" for h in (history or [])[-6:]]
        talk = (f"Conversation so far:\n" + "\n".join(turns) + "\n") if turns else ""
        prompt = (
            f"You are Bubbles, a warm, patient science buddy talking with a school student in a 3D lab. Live lab state: {snapshot}\n{talk}"
            f"Question: {question!r}" + (f" (it is about part {grounded!r})" if grounded else "") + "\n"
            f'JSON only: {{"answer": 1-3 short sentences in natural, simple, spoken {lang} as a kind teacher would say them (no markdown, no symbols or formulas read out, everyday words, refer back to the conversation when it helps, and where it fits end with one short question that makes the student think), accurate to the equations and the live values, '
            '"highlight": part id or omit, "set": {param id: value within min..max}, using the exact slider ID and its displayed unit. '
            'For a circuit, propose settings only when the student requests the change. Never claim a proposed circuit change has run. '
            '"trigger": a demo id or omit, "rotate": true if seeing the model from all sides helps}. Use only ids listed above. '
            'Never say a component change has happened. For an explicit instruction to replace one unambiguous circuit '
            'component, put a replace_component object in the JSON. Its fields are type="replace_component", target_id '
            'from circuit_components, new_component_type from the supported types, and optional parameters in SI. '
            f'Supported types and parameter names: {REPLACE_FIELDS}. '
            'Omit the action for hypothetical questions, missing IDs or ambiguous targets, and explain the limitation. '
            'Never propose adding, removing or rewiring components.'
        )
        ai, meta = await self.gemini.json("ask", {"v": 4, "q": question.strip().lower(), "lab": snapshot, "lang": lang, "h": turns}, [{"text": prompt}])
        answer = str(ai.get("answer") or "").strip() or "I couldn't work that out. Try asking about one part."
        actions = plan_actions(question, lab, ai, grounded)
        if "replace_component" in ai:
            return {"answer": "", "actions": actions, "replacement_requested": True, "grounded": grounded, "meta": meta}
        if lab.get("circuit_components") and ai.get("set") and not NON_EXECUTING_QUESTIONS.search(question):
            return {"answer": "", "actions": actions, "parameter_change_requested": True, "grounded": grounded, "meta": meta}
        return {"answer": answer, "actions": actions, "grounded": grounded, "meta": meta}
