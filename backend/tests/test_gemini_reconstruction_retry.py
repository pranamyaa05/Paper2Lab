import asyncio
from dataclasses import replace

import httpx
import pytest

from app.core import gemini
from app.core.efficiency import CoolDown, Efficiency


@pytest.fixture(autouse=True)
def reset_fallback_settings(monkeypatch):
    monkeypatch.setattr(gemini, "settings", replace(
        gemini.settings,
        gemini_reconstruction_fallback_model="",
        gemini_reconstruction_fallback_mode="transient",
    ))


@pytest.fixture
def rate_limit_models(monkeypatch):
    primary = "gemini-3.1-flash-lite"
    fallback = "gemini-3.5-flash"
    monkeypatch.setattr(gemini, "settings", replace(
        gemini.settings,
        gemini_reconstruction_model=primary,
        gemini_reconstruction_fallback_model=fallback,
        gemini_reconstruction_fallback_mode="rate_limit",
    ))
    return primary, fallback


def test_one_same_model_retry_and_success_cached(monkeypatch):
    calls = []
    sleeps = []
    async def sleep(delay):
        sleeps.append(delay)

    def respond(request):
        calls.append(request.url.path)
        if len(calls) == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"title":"example"}'}]}}]})

    monkeypatch.setattr(gemini.asyncio, "sleep", sleep)
    monkeypatch.setattr(gemini.random, "uniform", lambda *_: 0)
    monkeypatch.setattr(gemini, "settings", replace(gemini.settings, gemini_reconstruction_model="configured-flash"))

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            provider = gemini.GeminiClient(Efficiency(None, 8), http)
            first = await provider.json("reconstruct", {"image": "sample"}, [{"text": "interpret"}])
            cached = await provider.json("reconstruct", {"image": "sample"}, [{"text": "interpret"}])
            assert first[1]["cached"] is False and cached[1]["cached"] is True

    asyncio.run(run())
    assert calls == ["/v1beta/models/configured-flash:generateContent"] * 2
    assert sleeps == [1]


@pytest.mark.parametrize("failure, expected_status, expected_calls", [(429, 429, 1), (503, 503, 2), ("timeout", 504, 2)])
def test_provider_rate_limit_unavailable_and_timeout_remain_distinct(monkeypatch, failure, expected_status, expected_calls):
    calls = []
    async def sleep(_):
        pass

    def respond(request):
        calls.append(request.url.path)
        if failure == "timeout":
            raise httpx.ReadTimeout("provider read stalled", request=request)
        return httpx.Response(failure)

    monkeypatch.setattr(gemini.asyncio, "sleep", sleep)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            provider = gemini.GeminiClient(Efficiency(None, 8), http)
            with pytest.raises(gemini.GeminiBusy) as error:
                await provider.send("reconstruct", [{"text": "interpret"}])
            assert error.value.status_code == expected_status

    asyncio.run(run())
    assert len(calls) == expected_calls
    assert len(set(calls)) == 1


def test_vision_fallback_and_retry_after(monkeypatch):
    delays = []
    calls = []

    async def sleep(delay):
        delays.append(delay)

    def respond(request):
        calls.append(request.url.path)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "3"}, json={"error": {"status": "RESOURCE_EXHAUSTED", "message": "minute limit"}})
        if len(calls) == 2:
            return httpx.Response(503, json={"error": {"status": "UNAVAILABLE", "message": "high demand"}})
        return httpx.Response(200, json={"modelVersion": "fallback-2026", "candidates": [{"content": {"parts": [{"text": "{}"}]}}]})

    monkeypatch.setattr(gemini.asyncio, "sleep", sleep)
    monkeypatch.setattr(gemini, "settings", replace(gemini.settings, gemini_reconstruction_model="primary", gemini_reconstruction_fallback_model="fallback"))

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            client = gemini.GeminiClient(Efficiency(None, 8), http)
            payload = {"v": 10, "image": "test"}
            _, meta = await client.json("reconstruct", payload, [{"text": "interpret"}])
            assert meta["model"] == "fallback" and meta["modelVersion"] == "fallback-2026"
            assert (await client.json("reconstruct", payload, [{"text": "interpret"}]))[1]["cached"]

    asyncio.run(run())
    assert delays == [3]
    assert [path.split("/")[-1].split(":")[0] for path in calls] == ["primary", "primary", "fallback"]


def test_rate_limit_switches_immediately_and_returns_to_primary(rate_limit_models):
    primary, fallback = rate_limit_models
    calls = []
    now = 100.0

    def respond(request):
        model = request.url.path.split("/")[-1].split(":")[0]
        calls.append(model)
        if model == primary and now < 103:
            return httpx.Response(429, headers={"Retry-After": "3"})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})

    async def run():
        nonlocal now
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            efficiency = Efficiency(None, 8)
            efficiency.cooldown = CoolDown(clock=lambda: now)
            client = gemini.GeminiClient(efficiency, http)
            parts = [{"text": "interpret"}]
            assert (await client.send("reconstruct", parts)).model == fallback
            assert (await client.send("reconstruct", parts)).model == fallback
            now = 103.0
            assert (await client.send("reconstruct", parts)).model == primary

    asyncio.run(run())
    assert calls == [primary, fallback, fallback, primary]


def test_both_rate_limited_return_earliest_retry_without_additional_calls(rate_limit_models):
    primary, fallback = rate_limit_models
    calls = []

    def respond(request):
        model = request.url.path.split("/")[-1].split(":")[0]
        calls.append(model)
        return httpx.Response(429, headers={"Retry-After": "10" if model == primary else "60"})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            efficiency = Efficiency(None, 8)
            efficiency.cooldown = CoolDown(clock=lambda: 100)
            client = gemini.GeminiClient(efficiency, http)
            for _ in range(2):
                with pytest.raises(gemini.GeminiBusy) as error:
                    await client.send("reconstruct", [{"text": "interpret"}])
                assert error.value.status_code == 429
                assert error.value.retry_after_seconds == 10

    asyncio.run(run())
    assert calls == [primary, fallback]


def test_rate_limit_mode_does_not_switch_on_unavailability(monkeypatch, rate_limit_models):
    primary, _ = rate_limit_models
    calls = []

    async def sleep(_):
        pass

    def respond(request):
        calls.append(request.url.path)
        return httpx.Response(503)

    monkeypatch.setattr(gemini.asyncio, "sleep", sleep)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            client = gemini.GeminiClient(Efficiency(None, 8), http)
            for _ in range(2):
                with pytest.raises(gemini.GeminiBusy) as error:
                    await client.send("reconstruct", [{"text": "interpret"}])
                assert error.value.status_code == 503

    asyncio.run(run())
    assert calls == [f"/v1beta/models/{primary}:generateContent"] * 2


def test_adding_fallback_reuses_cached_primary_result(monkeypatch, rate_limit_models):
    primary, _ = rate_limit_models
    configured = gemini.settings
    calls = []

    def respond(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            client = gemini.GeminiClient(Efficiency(None, 8), http)
            payload = {"v": 14, "image": "sample"}
            parts = [{"text": "interpret"}]
            monkeypatch.setattr(gemini, "settings", replace(configured, gemini_reconstruction_fallback_model=""))
            assert (await client.json("reconstruct", payload, parts))[1]["cached"] is False
            monkeypatch.setattr(gemini, "settings", configured)
            assert (await client.json("reconstruct", payload, parts))[1]["cached"] is True

    asyncio.run(run())
    assert calls == [f"/v1beta/models/{primary}:generateContent"]


@pytest.mark.parametrize("status,payload,exception,match", [
    (403, {"message": "invalid", "status": "PERMISSION_DENIED"}, gemini.GeminiError, "rejected the API credentials"),
    (400, {"message": "malformed schema", "status": "INVALID_ARGUMENT"}, gemini.GeminiError, "malformed schema"),
    (429, {"message": "quota per day exhausted", "status": "RESOURCE_EXHAUSTED"}, gemini.GeminiBusy, "exhausted the available provider quota"),
])
def test_permanent_provider_failure_is_not_retried(status, payload, exception, match):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(status, headers={"Retry-After": "1"}, json={"error": payload})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            client = gemini.GeminiClient(Efficiency(None, 8), http)
            with pytest.raises(exception, match=match):
                await client.send("reconstruct", [{"text": "interpret"}])

    asyncio.run(run())
    assert len(calls) == 1
