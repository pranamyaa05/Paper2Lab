"""Natural speech and speech-to-text, against a stand-in for ElevenLabs."""
import asyncio
import dataclasses
import json

import httpx

from app.agents.voice import VoiceAgent, chunks, speech_ready, voice_settings
from app.core.config import settings


def agent(handler):
    return VoiceAgent(None, httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def configure(monkeypatch, tmp_path, **extra):
    """Settings are frozen, so swap in a modified copy for the voice module only."""
    patched = dataclasses.replace(settings, elevenlabs_api_key="test-key", cache_dir=tmp_path, **extra)
    monkeypatch.setattr("app.agents.voice.settings", patched)


def test_text_is_made_speakable():
    out = speech_ready("**Speed** is 3 m/s² at 30°C → *fast* (see the arrow)")
    assert "*" not in out and "metres per second squared" in out and "degrees Celsius" in out and "gives" in out and out.endswith(".")


def test_chunks_split_on_sentences_and_stay_short():
    text = " ".join(f"This is sentence number {i}." for i in range(80))
    parts = chunks(text, 300)
    assert len(parts) > 3 and all(len(p) <= 330 for p in parts) and " ".join(parts) == text


def test_v3_gets_only_a_stability_preset_and_others_get_warm_settings():
    assert voice_settings("eleven_v3") == {"stability": 0.5}
    warm = voice_settings("eleven_multilingual_v2")
    assert warm["use_speaker_boost"] and 0.9 <= warm["speed"] <= 1.0


def test_speech_uses_language_voice_model_context_and_disk_cache(monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path, elevenlabs_model="eleven_multilingual_v2", elevenlabs_model_indic="eleven_v3")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID_KN", "kannada-voice")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, content=b"MP3DATA")

    a = agent(handler)
    long_text = " ".join(f"Sentence {i} explains the idea clearly." for i in range(40))
    first = asyncio.run(a.speak(long_text, "kn-IN"))
    assert first.startswith(b"MP3DATA") and len(calls) > 1
    assert "kannada-voice" in calls[0][0] and calls[0][1]["model_id"] == "eleven_v3"
    assert "previous_text" not in calls[1][1]  # v3 takes no neighbouring text
    n = len(calls)
    assert asyncio.run(a.speak(long_text, "kn-IN")) == first and len(calls) == n  # second time: straight from the disk cache

    calls.clear()
    asyncio.run(a.speak(long_text, "en-IN"))
    assert calls[0][1]["model_id"] == "eleven_multilingual_v2" and "next_text" in calls[0][1] and "voice_settings" in calls[0][1]


def test_transcription_sends_the_language_and_returns_text(monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path, elevenlabs_stt_model="scribe_v1")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content
        return httpx.Response(200, json={"text": " ಎಲೆ ಏನು ಮಾಡುತ್ತದೆ? ", "language_code": "kan"})

    result = asyncio.run(agent(handler).transcribe(b"audio-bytes", "audio/webm", "kn-IN"))
    assert result == {"text": "ಎಲೆ ಏನು ಮಾಡುತ್ತದೆ?", "language": "kan"}
    assert b"kan" in seen["body"] and b"scribe_v1" in seen["body"]


def test_rate_limited_speech_is_retried_not_dropped(monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path)
    real_sleep = asyncio.sleep

    async def quick(_seconds):  # no real waiting in the test
        await real_sleep(0)

    monkeypatch.setattr("app.agents.voice.asyncio.sleep", quick)
    attempts = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(429, headers={"retry-after": "0"}) if len(attempts) < 3 else httpx.Response(200, content=b"OK-AUDIO")

    assert asyncio.run(agent(handler).speak("Retry this sentence please.", "en-IN")) == b"OK-AUDIO"
    assert len(attempts) == 3
