"""Voice agent: batched, cached translation (Gemini) and multilingual speech (ElevenLabs)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx

from ..core.config import settings
from ..core.efficiency import CallResult
from ..core.gemini import GeminiClient
from .tutor import LANG_NAMES


INDIC = {"hi", "kn", "ta", "te", "bn", "mr", "gu", "ml", "pa", "or", "as"}
ISO3 = {"en": "eng", "hi": "hin", "kn": "kan", "ta": "tam", "te": "tel", "bn": "ben", "mr": "mar", "gu": "guj", "ml": "mal", "pa": "pan", "or": "ori", "as": "asm", "es": "spa", "fr": "fra"}
SPOKEN = [
    (r"m/s²|m/s\^2", " metres per second squared"), (r"m/s", " metres per second"), (r"km/h", " kilometres per hour"),
    (r"(\d)\s*°\s*C", r"\1 degrees Celsius"), (r"°", " degrees"), (r"²", " squared"), (r"³", " cubed"),
    (r"→|->", " gives "), (r"≈", " is about "), (r"≥", " is at least "), (r"≤", " is at most "), (r"×", " times "),
    (r"(\d)\s*%", r"\1 percent"), (r"\bCu\b", "copper"), (r"\bZn\b", "zinc"),
]
MAX_CHUNK = 650


def speech_ready(text: str) -> str:
    """Make text read well aloud: no markdown, symbols spoken as words, tidy spacing."""
    t = re.sub(r"[*_`#>]+", "", text)
    t = re.sub(r"\(([^)]{0,40})\)", r", \1,", t)
    for pattern, spoken in SPOKEN:
        t = re.sub(pattern, spoken, t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if re.search(r"[.!?।॥]$", t) else t + "."


def chunks(text: str, limit: int = MAX_CHUNK) -> list[str]:
    """Split at sentence ends so each request is short and keeps natural pacing."""
    sentences = re.split(r"(?<=[.!?।॥])\s+", text)
    out: list[str] = []
    cur = ""
    for sentence in sentences:
        if cur and len(cur) + len(sentence) + 1 > limit:
            out.append(cur)
            cur = sentence
        else:
            cur = f"{cur} {sentence}".strip()
    if cur:
        out.append(cur)
    return out


def voice_settings(model: str) -> dict[str, Any]:
    """Settings tuned for a calm, warm teacher. Eleven v3 takes only a stability preset."""
    if model == "eleven_v3":
        return {"stability": 0.5}
    return {"stability": 0.42, "similarity_boost": 0.85, "style": 0.3, "use_speaker_boost": True, "speed": 0.95}


class VoiceAgent:
    def __init__(self, gemini: GeminiClient, http: httpx.AsyncClient):
        self.gemini = gemini
        self.http = http
        # ElevenLabs allows only a few simultaneous requests per plan: queue the rest instead of failing them.
        self._slots = asyncio.Semaphore(int(os.getenv("ELEVENLABS_CONCURRENCY", "3")))

    async def _post(self, url: str, **kwargs: Any) -> httpx.Response:
        """One ElevenLabs call, waiting for a free slot and retrying briefly on rate limits or hiccups."""
        for attempt in range(5):
            async with self._slots:
                r = await self.http.post(url, headers={"xi-api-key": settings.elevenlabs_api_key, **kwargs.pop("headers", {})}, **kwargs)
            if r.status_code not in (429, 500, 502, 503) or attempt == 4:
                return r
            wait = float(r.headers.get("retry-after", 0) or 0) or 0.6 * 2 ** attempt
            await asyncio.sleep(min(wait, 6))
        return r  # pragma: no cover

    async def translate(self, texts: list[str], language: str, ui: bool = False) -> dict[str, Any]:
        """Each line is cached on its own; lines never translated before go out together in ONE request."""
        lang = LANG_NAMES.get(language[:2], "English")
        if lang == "English" or not texts:
            return {"texts": texts, "sent": 0, "cached": 0}
        eff = self.gemini.eff
        out: list[str | None] = [(hit.text if (hit := eff.lookup("translate", {"lang": lang, "t": t})) else None) for t in texts]
        missing = list(dict.fromkeys(t for t, o in zip(texts, out) if o is None))
        if missing:
            prompt = (
                f"Translate each string into natural, simple {lang} for a school student" + (
                    ", as the labels, buttons and short sentences of a learning app (concise, friendly, the way a native speaker would write them)" if ui else "")
                + ". Keep scientific terms accurate and symbols unchanged. Keep every placeholder such as {0}, {1} or {name} exactly as written. "
                f'JSON only: {{"texts":[...]}} in the same order.\n{missing}'
            )
            data, _ = await self.gemini.json("translate", {"batch": missing, "lang": lang}, [{"text": prompt}])
            translated = [str(x) for x in data.get("texts", [])]
            for t, tr in zip(missing, translated):
                eff.store("translate", {"lang": lang, "t": t}, CallResult(tr, "cache"))
            lookup = dict(zip(missing, translated))
            out = [o if o is not None else lookup.get(t, t) for t, o in zip(texts, out)]
        return {"texts": out, "sent": len(missing), "cached": len(texts) - len(missing)}

    @property
    def can_speak(self) -> bool:
        return bool(settings.elevenlabs_api_key)

    def voice_id(self, language: str) -> str:
        """A voice picked for the language (ELEVENLABS_VOICE_ID_HI and so on), else the default voice."""
        return os.getenv(f"ELEVENLABS_VOICE_ID_{language[:2].upper()}") or settings.elevenlabs_voice_id

    def model_for(self, language: str) -> str:
        return (settings.elevenlabs_model_indic or settings.elevenlabs_model) if language[:2] in INDIC else settings.elevenlabs_model

    async def speak(self, text: str, language: str = "en", before: str = "", after: str = "") -> bytes:
        """Natural speech: spoken-style text, per-language voice and model, sentence chunks with context, cached on disk."""
        spoken = speech_ready(text[:2500])
        model, voice = self.model_for(language), self.voice_id(language)
        key = hashlib.sha256(json.dumps([spoken, model, voice, voice_settings(model)], ensure_ascii=False).encode()).hexdigest()
        cache = Path(settings.cache_dir) / "tts" / f"{key}.mp3"
        if cache.exists():
            return cache.read_bytes()
        pieces = chunks(spoken)
        audio = b""
        for i, piece in enumerate(pieces):
            body: dict[str, Any] = {"text": piece, "model_id": model, "voice_settings": voice_settings(model)}
            if model != "eleven_v3":  # v3 has no previous/next text; other models use them to keep tone across chunks
                prev = pieces[i - 1] if i else before
                nxt = pieces[i + 1] if i < len(pieces) - 1 else after
                if prev:
                    body["previous_text"] = prev[-250:]
                if nxt:
                    body["next_text"] = nxt[:250]
            r = await self._post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128",
                headers={"accept": "audio/mpeg"}, json=body, timeout=45,
            )
            r.raise_for_status()
            audio += r.content
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(audio)
        return audio

    async def transcribe(self, audio: bytes, mime: str, language: str = "") -> dict[str, Any]:
        """Speech to text with ElevenLabs Scribe, which lists Hindi, Kannada, Tamil, Telugu, Bengali and Marathi."""
        data = {"model_id": settings.elevenlabs_stt_model, "tag_audio_events": "false"}
        if language[:2] in ISO3:
            data["language_code"] = ISO3[language[:2]]
        r = await self._post(
            "https://api.elevenlabs.io/v1/speech-to-text",
            data=data, files={"file": ("speech", audio, mime or "audio/webm")}, timeout=60,
        )
        r.raise_for_status()
        out = r.json()
        return {"text": str(out.get("text", "")).strip(), "language": out.get("language_code")}
