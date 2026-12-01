"""Unit tests must never inherit the user's real recognition credentials."""
import pytest


@pytest.fixture(autouse=True)
def isolated_recognition_environment(monkeypatch):
    for key in ('GEMINI_API_KEY','GEMINI_MODEL','AI_FREE_TIER_ENABLED','AI_FREE_TIER_PROJECT_CONFIRMED','AI_ALLOW_PAID_REQUESTS'):
        monkeypatch.delenv(key,raising=False)
