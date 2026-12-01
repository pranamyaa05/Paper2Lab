import asyncio
from dataclasses import replace

import pytest

from app.agents.reconstruction import ReconstructionAgent
from app.agents import reconstruction
from app.core.gemini import GeminiBusy, GeminiError
from tests.test_scientific_assembly import circuit_plan


@pytest.mark.parametrize(
    "primary,fallback,failed,expected",
    [
        ("auto", "auto", None, ["gemini"]),
        ("auto", "auto", "gemini", ["gemini", "ollama"]),
        ("ollama", "auto", None, ["ollama"]),
        ("ollama", "gemini", "ollama", ["ollama", "gemini"]),
        ("ollama", "auto", "ollama", ["ollama"]),
        ("gemini", "none", "gemini", ["gemini"]),
        ("gemini", "ollama", "credentials", ["gemini"]),
    ],
)
def test_only_calls_fallback_on_provider_unavailability(primary, fallback, failed, expected):
    calls = []
    schemas = []

    def recognize(provider, schema):
        calls.append(provider)
        schemas.append(schema)
        if provider == failed:
            raise GeminiBusy("Benchmark provider unavailable")
        if provider == "gemini" and failed == "credentials":
            raise GeminiError("Gemini credentials rejected")
        return circuit_plan(), {"model": provider, "cached": False}

    class Gemini:
        enabled = True

        async def json(self, task, payload, parts, *, schema):
            assert task == "reconstruct" and parts[-1]["inline_data"]["data"] == "image"
            return recognize("gemini", schema)

    class Ollama:
        async def recognize(self, image_b64, *, prompt, schema):
            assert image_b64 == "image"
            assert prompt
            return recognize("ollama", schema)

    agent = ReconstructionAgent(Gemini(), Ollama(), vision_provider=primary, vision_fallback=fallback)
    request = agent.build_from_image("image", None, False)
    if failed == "credentials":
        with pytest.raises(GeminiError, match="credentials rejected"):
            asyncio.run(request)
    elif expected[-1] == failed:
        with pytest.raises(GeminiBusy):
            asyncio.run(request)
    else:
        result = asyncio.run(request)
        assert result["meta"]["recognitionProvider"] == ("local" if expected[-1] == "ollama" else "gemini")
        assert result["validation"]["scientificReview"] == "validated_series_topology"
    assert calls == expected
    assert all(schema == schemas[0] for schema in schemas)


def test_opted_in_fallback_uses_remaining_time(monkeypatch):
    monkeypatch.setattr(reconstruction, "settings", replace(reconstruction.settings, vision_primary_budget=.01))
    calls = []

    class SlowCloud:
        enabled = True

        async def json(self, *_args, **_kwargs):
            calls.append("cloud")
            await asyncio.sleep(10)

    class Local:
        async def recognize(self, image_b64, *, prompt, schema):
            calls.append("local")
            assert "circuit" in schema["properties"]
            return circuit_plan(), {"model": "local"}

    result = asyncio.run(ReconstructionAgent(SlowCloud(), Local(), vision_provider="gemini", vision_fallback="ollama")
                         .build_from_image("image", None, False))
    assert result["meta"]["recognitionProvider"] == "local"
    assert calls == ["cloud", "local"]
