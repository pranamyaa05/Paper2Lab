"""Optional loopback Ollama interpreter for already-installed vision models."""
import hashlib
from typing import Any, Protocol

import httpx

from ..core.efficiency import CallResult, Efficiency
from ..core.gemini import GeminiBusy, GeminiOutputError, parse_json
from ..core.generation_trace import record

class LocalVisionProvider(Protocol):
    async def recognize(self, image_b64: str, *, prompt: str, schema: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return a proposed construction plan, without executing model output."""
        ...


class OllamaVisionProvider:
    def __init__(self, http: httpx.AsyncClient, efficiency: Efficiency, model: str):
        self.http, self.efficiency, self.model = http, efficiency, model

    async def recognize(self, image_b64: str, *, prompt: str, schema: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        payload = {"local": self.model, "prompt": hashlib.sha256(prompt.encode()).hexdigest(),
                   "image": hashlib.sha256(image_b64.encode()).hexdigest(), "schema": schema}

        async def infer():
            try:
                response = await self.http.post("http://127.0.0.1:11434/api/chat", timeout=75, json={
                    "model": self.model, "stream": False, "think": False, "format": schema,
                    "messages": [{"role": "user", "content": prompt, "images": [image_b64]}],
                    "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 4500},
                })
                response.raise_for_status()
                data = response.json()
                record("local_vision_response", model=self.model, http=response.status_code,
                       finishReason=data.get("done_reason"), durationNs=data.get("total_duration"),
                       outputTokens=data.get("eval_count"))
                text = data["message"]["content"]
                if data.get("done_reason") == "length":
                    raise GeminiOutputError("Ollama reached its output token budget before completing the diagram JSON.")
                parse_json(text)
            except httpx.TimeoutException as exc:
                raise GeminiBusy("The local vision model exceeded its response timeout.", 504) from exc
            except httpx.HTTPStatusError as exc:
                raise GeminiBusy("The local vision model is unavailable. Check that the configured model is installed in Ollama.") from exc
            except (httpx.RequestError, KeyError, TypeError, ValueError) as exc:
                raise GeminiBusy("Local diagram recognition could not reach a usable Ollama response.") from exc
            return CallResult(text, self.model)

        result, cached = await self.efficiency.run("reconstruct", payload, infer)
        return parse_json(result.text), {"model": result.model, "cached": cached}
