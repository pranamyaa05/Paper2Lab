"""Gemini client: one request to the first suitable model, through the efficiency layer."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import re
import time
from datetime import timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from .config import settings
from .generation_trace import record
from .efficiency import ATTEMPT_TIMEOUT_S, MAX_ATTEMPTS, MAX_OUTPUT_TOKENS, TOTAL_BUDGET_S, CallResult, Efficiency, Task, retry_delay_s, route_models

log = logging.getLogger("paper2lab.gemini")

MODELS = ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-flash-latest", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
TRANSIENT = {429, 500, 502, 503, 504}


def retry_after(response: httpx.Response) -> float | None:
    header = response.headers.get("Retry-After")
    delay = retry_delay_s(response.text)
    if header:
        try:
            parsed = float(header) if header.isdecimal() else parsedate_to_datetime(header).replace(tzinfo=timezone.utc).timestamp() - time.time()
            delay = max(delay or 0, parsed, 0)
        except (ValueError, TypeError, OverflowError):
            pass
    return delay


def provider_error(response: httpx.Response, parts: list[dict[str, Any]]) -> tuple[str, str]:
    try:
        error = response.json()["error"]
        status, message = str(error.get("status", "")), str(error.get("message", ""))
    except (ValueError, TypeError, KeyError, AttributeError):
        return "", ""
    for value in [settings.gemini_api_key, *(p.get("inline_data", {}).get("data", "") for p in parts)]:
        if value:
            message = message.replace(value, "[redacted]")
    message = re.sub(r"(?i)(?:AIza[\w-]+|Bearer\s+\S+|[A-Za-z0-9+/=]{65,})", "[redacted]", message)
    return re.sub(r"[^A-Z_]", "", status)[:40], " ".join(message.split())[:360]


class GeminiBusy(Exception):
    """Every suitable model is overloaded, out of quota or cooling down."""

    def __init__(self, message: str, status_code: int = 503, retry_after_seconds: float | None = None, *, category=None):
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
        """Use a bounded vision retry budget and only explicitly configured vision models."""
        return await self._send_once(task, parts, schema)

    async def _send_once(self, task: Task, parts: list[dict[str, Any]], schema: dict[str, Any] | None = None) -> CallResult:
        reconstruction = task == "reconstruct"
        vision_timeout = settings.gemini_vision_timeout_seconds
        deadline = time.monotonic() + (min(115, 2 * vision_timeout + 15) if reconstruction else TOTAL_BUDGET_S)
        last_error = "every model is cooling down after recent overloads"
        status_code = 503
        attempts = 0
        category = "provider_unavailable"
        retry_seconds = None
        models = route_models(settings.gemini_model, MODELS)
        if reconstruction:
            models = list(dict.fromkeys(filter(None, (settings.gemini_reconstruction_model or settings.gemini_model,
                                                      settings.gemini_reconstruction_fallback_model))))
        rate_limit_switch = reconstruction and settings.gemini_reconstruction_fallback_mode == "rate_limit"
        primary = models[0] if models else None
        primary_rate_limited = False
        local_wait = 0.0
        pending = [(model, False) for model in models]

        async def retry_transient(model: str, retried: bool, provider_delay: float | None = None):
            delay = max(provider_delay or 0, min(4, 2 ** (attempts - 1)) + random.uniform(0, .45))
            if (reconstruction and not retried and attempts < MAX_ATTEMPTS and delay <= 8
                    and max(delay, self.eff.limiter.wait_time()) <= 8 and time.monotonic() + delay + 5 < deadline):
                await asyncio.sleep(delay)
                pending.insert(0, (model, True))

        while pending:
            model, retried = pending.pop(0)
            if rate_limit_switch and model != primary and not primary_rate_limited:
                continue
            if not retried and self.eff.cooldown.is_cooling(model):
                self.eff.stats.skipped_busy += 1
                status_code = self.eff.cooldown.status(model)
                category = {429: "provider_quota", 504: "provider_timeout"}.get(status_code, "provider_unavailable")
                if model == primary and status_code == 429:
                    primary_rate_limited = True
                retry_seconds = self.eff.cooldown.remaining(model)
                cause = {429: "a quota or rate limit", 504: "a recent timeout"}.get(status_code, "a recent provider outage")
                last_error = f"{model} is cooling down after {cause}"
                record("provider_skipped", model=model, category=category, retryAfterSeconds=retry_seconds)
                continue
            if attempts >= MAX_ATTEMPTS:
                break
            wait = self.eff.limiter.wait_time()
            if time.monotonic() + wait > deadline - 3 or reconstruction and wait > 8:
                if wait > 0:
                    last_error = "the local per-minute request budget is exhausted"
                    status_code = 429
                    category = "local_request_budget"
                    local_wait = retry_seconds = wait
                break
            if wait:
                await asyncio.sleep(wait)
            self.eff.limiter.take()
            attempts += 1
            retry_seconds = None
            timeout = min(vision_timeout if reconstruction else ATTEMPT_TIMEOUT_S[task], max(.1, deadline - time.monotonic()))
            transport_stage = "pool_wait"
            async def mark_transport(event, _details):
                nonlocal transport_stage
                if ".response_closed." not in event:
                    transport_stage = event
            payload = {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {
                    "temperature": 0.2, "maxOutputTokens": MAX_OUTPUT_TOKENS[task], "responseMimeType": "application/json",
                    **({"responseJsonSchema": schema} if schema else {}),
                    **({"thinkingConfig": {"thinkingBudget": 1024}} if reconstruction and model.startswith("gemini-2.5-") else {}),
                },
            }
            image = next((p["inline_data"]["data"] for p in parts if "inline_data" in p), "")
            payload_bytes = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())
            record("provider_request", model=model, attempt=attempts, payloadBytes=payload_bytes,
                   imageBytes=len(image) * 3 // 4 - (len(image) - len(image.rstrip("="))), deadlineSeconds=round(timeout, 2))
            try:
                started = time.monotonic()
                async with asyncio.timeout(timeout):
                    r = await self.http.post(
                        API.format(model=model),
                        headers={"x-goog-api-key": settings.gemini_api_key},
                        json=payload,
                        extensions={"trace": mark_transport},
                        timeout=timeout,
                    )
            except asyncio.CancelledError:
                record("provider_attempt", model=model, http=None, attempt=attempts, category="cancelled",
                       transportStage=transport_stage, seconds=round(time.monotonic() - started, 3))
                raise
            except (httpx.TimeoutException, TimeoutError):
                last_error = f"{model} exceeded the {timeout:g}-second provider deadline before a complete HTTP response"
                status_code = 504
                category = "provider_timeout"
                record("provider_attempt", model=model, http=None, attempt=attempts, category=category,
                       transportStage=transport_stage, seconds=round(time.monotonic() - started, 3))
                self.eff.cooldown.mark(model, 30, 504)
                log.warning("%s: %s after %.1fs (attempt %d)", task, last_error, time.monotonic() - started, attempts)
                await retry_transient(model, retried)
                continue
            except httpx.RequestError as e:
                last_error = f"{model} could not be reached ({type(e).__name__})"
                status_code = 503
                category = "provider_transport"
                record("provider_attempt", model=model, http=None, attempt=attempts, category=category,
                       transportStage=transport_stage, seconds=round(time.monotonic() - started, 3))
                await retry_transient(model, retried)
                continue
            if r.status_code == 200:
                self.eff.cooldown.mark(model, 0)
                data = r.json()
                candidate = (data.get("candidates") or [{}])[0]
                text = "".join(p.get("text", "") for p in candidate.get("content", {}).get("parts", []))
                finish = candidate.get("finishReason")
                record("provider_attempt", model=model, modelVersion=data.get("modelVersion"), http=200, attempt=attempts,
                       finishReason=finish, transportStage=transport_stage, seconds=round(time.monotonic() - started, 3))
                u = data.get("usageMetadata", {})
                result = CallResult(text, model, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0), u.get("thoughtsTokenCount", 0), data.get("modelVersion"))
                self.eff.record(task, result)
                log.info("%s: %s · %d in / %d out / %d thinking tokens in %.1fs", task, model, result.input_tokens, result.output_tokens, result.thinking_tokens, time.monotonic() - started)
                if finish == "MAX_TOKENS":
                    raise GeminiOutputError(f"{model} reached the output token budget before completing the requested JSON.")
                if text:
                    return result
                last_error = f"{model} returned no answer"
                raise GeminiOutputError(last_error + ".")
            provider_status, safe_message = provider_error(r, parts)
            retry_seconds = retry_after(r)
            category = ("provider_quota" if r.status_code == 429 else "provider_http_timeout" if r.status_code == 504
                        else "provider_unavailable" if r.status_code >= 500 else "provider_rejected_request")
            record("provider_attempt", model=model, http=r.status_code, category=category, providerStatus=provider_status,
                   attempt=attempts, retryAfterSeconds=retry_seconds, seconds=round(time.monotonic() - started, 3))
            log.warning("%s: model=%s HTTP=%d provider=%s message=%s retry_after=%s elapsed=%.1fs attempt=%d",
                        task, model, r.status_code, provider_status, safe_message, retry_seconds, time.monotonic() - started, attempts)
            last_error = f"{model} returned HTTP {r.status_code}" + (f" ({provider_status})" if provider_status else "")
            status_code = 504 if r.status_code == 504 else 503
            if r.status_code == 429:
                last_error = f"{model} reached a provider quota or rate limit (HTTP 429)"
                status_code = 429
                self.eff.cooldown.mark(model, retry_seconds if retry_seconds is not None else 60, 429)
                if model == primary:
                    primary_rate_limited = True
                exhausted = bool(re.search(r'(?i)per[_ ]day|perday|daily|limit:\s*0\b', r.text))
                if exhausted:
                    last_error = f"{model} exhausted the available provider quota (HTTP 429)"
                elif not rate_limit_switch and retry_seconds is not None:
                    await retry_transient(model, retried, retry_seconds)
            elif r.status_code in TRANSIENT:
                self.eff.cooldown.mark(model, max(retry_seconds or 0, 6 if reconstruction else 45), status_code)
                await retry_transient(model, retried, retry_seconds)
            elif r.status_code == 404:
                if reconstruction:
                    raise GeminiError(f"The configured diagram model {model} is unavailable (HTTP 404). Check GEMINI_RECONSTRUCTION_MODEL.")
                self.eff.cooldown.mark(model, 3600)
            elif r.status_code in (401, 403) or "API_KEY_INVALID" in r.text or "API key not valid" in safe_message:
                raise GeminiError("Gemini rejected the API credentials. Check the server's Gemini API key and project access.")
            else:
                raise GeminiError(f"Gemini rejected the request: {last_error}." + (f" {safe_message}" if safe_message else ""))
        if rate_limit_switch and status_code == 429 and primary_rate_limited:
            cooldowns = [self.eff.cooldown.remaining(model) for model in models]
            retry_seconds = max(local_wait, min(cooldowns)) or None
        self.eff.stats.failures += 1
        raise GeminiBusy(f"Diagram service unavailable: {last_error}. Try again later.", status_code, retry_seconds, category=category)

    async def json(self, task: Task, cache_payload: Any, parts: list[dict[str, Any]], schema: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        """Cached, coalesced call that returns (parsed JSON, meta)."""
        payload = {"payload": cache_payload, "schema": schema} if schema else cache_payload
        primary_only_payload = None
        if task == "reconstruct" and isinstance(cache_payload, dict) and cache_payload.get("v", 0) >= 10:
            request = dict(cache_payload)
            if isinstance(request.get("image"), str):
                request["image_sha256"] = hashlib.sha256(request.pop("image").encode()).hexdigest()
            payload = {"model": settings.gemini_reconstruction_model or settings.gemini_model,
                       "fallback": settings.gemini_reconstruction_fallback_model, "request": request, "schema": schema}
            if payload["fallback"]:
                primary_only_payload = {**payload, "fallback": ""}
        elif task == "reconstruct" and settings.gemini_reconstruction_model:
            payload = {"configured_model": settings.gemini_reconstruction_model, "request": payload}
        reused_primary = False

        async def valid_reply():
            nonlocal reused_primary
            if primary_only_payload:
                previous = self.eff.lookup(task, primary_only_payload)
                if previous and previous.model == primary_only_payload["model"]:
                    parse_json(previous.text)
                    reused_primary = True
                    return previous
            reply = await (self.send(task, parts, schema) if schema else self.send(task, parts))
            parse_json(reply.text)
            return reply
        result, cached = await self.eff.run(task, payload, valid_reply)
        return parse_json(result.text), {"model": result.model, "modelVersion": result.model_version or result.model, "cached": cached or reused_primary}


def parse_json(text: str) -> dict[str, Any]:
    cleaned = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise GeminiOutputError("The AI's answer was not valid JSON.") from e
    if not isinstance(data, dict):
        raise GeminiOutputError("The AI's answer was not a JSON object.")
    return data
