"""Gemini client: one request to the first suitable model, through the efficiency layer."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any

import httpx

from .config import settings
from .efficiency import ATTEMPT_TIMEOUT_S, MAX_ATTEMPTS, MAX_OUTPUT_TOKENS, TOTAL_BUDGET_S, CallResult, Efficiency, Task, retry_delay_s, route_models

log = logging.getLogger("paper2lab.gemini")

MODELS = ["gemini-flash-lite-latest", "gemini-3.1-flash-lite-preview", "gemini-3-flash-preview"]
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiBusy(Exception):
    """Every suitable model is overloaded, out of quota or cooling down."""

    def __init__(self, message: str, status_code: int = 503, retry_after_seconds: float | None = None, *, category: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds
        self.category = category or {429: "provider_quota", 504: "provider_timeout"}.get(status_code, "provider_unavailable")


class GeminiError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class GeminiOutputError(GeminiError):
    category = "provider_output"


class GeminiClient:
    def __init__(self, efficiency: Efficiency, http: httpx.AsyncClient | None = None):
        self.eff = efficiency
        self.http = http or httpx.AsyncClient()

    @property
    def enabled(self) -> bool:
        return bool(settings.gemini_api_key)

    async def send(self, task: Task, parts: list[dict[str, Any]], schema: dict[str, Any] | None = None) -> CallResult:
        """3D construction must not give up on a transient 503: wait briefly and go round the models again."""
        rounds = 3 if task == "reconstruct" else 1
        for n in range(rounds):
            try:
                return await self._send_once(task, parts, schema)
            except GeminiBusy:
                if n == rounds - 1:
                    raise
                log.warning("%s: Gemini busy, waiting before round %d", task, n + 2)
                await asyncio.sleep(8 * (n + 1))
        raise GeminiBusy("Gemini is busy right now. Try again in a moment.")

    async def _send_once(self, task: Task, parts: list[dict[str, Any]], schema: dict[str, Any] | None = None) -> CallResult:
        deadline = time.monotonic() + (75 if task == "reconstruct" else TOTAL_BUDGET_S)
        last_error = "every model is cooling down after recent overloads"
        attempts = 0
        models = route_models(settings.gemini_model, MODELS)
        if task == "reconstruct":
            # Strong models first. Lite models are a last resort: their plans are checked by the overlap
            # validator and sent back for repair, so a weak first draft is corrected rather than shown.
            ordered = list(dict.fromkeys([settings.gemini_model, *models]))
            models = [*[m for m in ordered if "lite" not in m], *[m for m in ordered if "lite" in m]]
        for model in models:
            if self.eff.cooldown.is_cooling(model):
                self.eff.stats.skipped_busy += 1
                continue
            if attempts >= MAX_ATTEMPTS:
                break
            wait = self.eff.limiter.wait_time()
            if time.monotonic() + wait > deadline - 3:
                if wait:
                    last_error = "per-minute request budget used up"
                break
            if wait:
                await asyncio.sleep(wait)
            self.eff.limiter.take()
            attempts += 1
            timeout = min(ATTEMPT_TIMEOUT_S[task], max(3.0, deadline - time.monotonic()))
            try:
                r = await self.http.post(
                    API.format(model=model),
                    headers={"x-goog-api-key": settings.gemini_api_key},
                    json={
                        "contents": [{"role": "user", "parts": parts}],
                        "generationConfig": {
                            "temperature": 0.2, "maxOutputTokens": MAX_OUTPUT_TOKENS[task], "responseMimeType": "application/json",
                            **({"responseJsonSchema": schema} if schema else {}),
                            **({"thinkingConfig": {"thinkingLevel": "LOW"}} if task == "reconstruct" and model.startswith("gemini-3") else {}),
                            **({"thinkingConfig": {"thinkingBudget": 1024}} if task == "reconstruct" and model.startswith("gemini-2.5-") else {}),
                        },
                    },
                    timeout=timeout,
                )
            except httpx.TimeoutException:
                last_error = f"{model} timed out"
                self.eff.cooldown.mark(model, 30)
                log.warning("%s: %s; cooling it down", task, last_error)
                continue
            except httpx.HTTPError as e:
                last_error = f"{model}: {e}"
                continue
            if r.status_code == 200:
                data = r.json()
                cand = (data.get("candidates") or [{}])[0]
                finish_reason = str(cand.get("finishReason") or "")
                text = "".join(
                    p.get("text", "")
                    for p in cand.get("content", {}).get("parts", [])
                    if not p.get("thought")
                )
                u = data.get("usageMetadata", {})
                result = CallResult(text, model, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0), u.get("thoughtsTokenCount", 0))
                self.eff.record(task, result)
                log.info("%s: %s · %d in / %d out / %d thinking tokens", task, model, result.input_tokens, result.output_tokens, result.thinking_tokens)
                if finish_reason == "MAX_TOKENS":
                    last_error = f"{model} hit MAX_TOKENS"
                    log.warning("%s: %s; trying next model", task, last_error)
                    continue
                if text:
                    try:
                        parse_json(text)
                        return result
                    except GeminiError as e:
                        last_error = f"{model} invalid JSON"
                        log.warning("%s: %s (%s); trying next model", task, last_error, e)
                        continue
                last_error = f"{model} returned no answer"
                continue
            body = r.text
            last_error = f"{model} → {r.status_code}"
            if r.status_code == 429:
                self.eff.cooldown.mark(model, retry_delay_s(body) or 60)
            elif r.status_code in (500, 503):
                self.eff.cooldown.mark(model, 6 if task == "reconstruct" else 45)
            elif r.status_code == 404:
                self.eff.cooldown.mark(model, 3600)
            else:
                raise GeminiError(f"Gemini error {last_error}: {body[:200]}")
            log.warning("%s: %s; cooling it down", task, last_error)
        self.eff.stats.failures += 1
        raise GeminiBusy(f"Gemini is busy right now ({last_error}). Try again in a moment.")

    async def json(self, task: Task, cache_payload: Any, parts: list[dict[str, Any]], schema: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        """Cached, coalesced call that returns (parsed JSON, meta). Never caches invalid JSON."""
        payload = {"payload": cache_payload, "schema": schema} if schema else cache_payload

        async def _send_valid() -> CallResult:
            res = await (self.send(task, parts, schema) if schema else self.send(task, parts))
            parse_json(res.text)
            return res

        result, cached = await self.eff.run(task, payload, _send_valid)
        try:
            return parse_json(result.text), {"model": result.model, "cached": cached}
        except GeminiError:
            if not cached:
                raise
            # Purge stale/corrupt cached JSON from an earlier version and fetch fresh.
            fresh = await _send_valid()
            self.eff.store(task, payload, fresh)
            return parse_json(fresh.text), {"model": fresh.model, "cached": False}


def parse_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    # Strip markdown code fence anywhere in the output
    if "```" in cleaned:
        m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned)
        if m:
            cleaned = m.group(1).strip()
        else:
            cleaned = cleaned.removeprefix("```json").removeprefix("```").removesuffix("```").strip()

    # Extract JSON between outermost curly braces
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        # Attempt to repair common LLM JSON syntax issues like trailing commas
        fixed = re.sub(r",\s*([\]}])", r"\1", cleaned)
        try:
            data = json.loads(fixed)
        except json.JSONDecodeError as e:
            log.error("Failed to parse JSON from AI: %s. Raw preview: %s", e, text[:300])
            raise GeminiError(f"The AI's answer was not valid JSON: {e}") from e

    if not isinstance(data, dict):
        raise GeminiError("The AI's answer was not a JSON object.")
    return data
