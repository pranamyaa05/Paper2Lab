"""Unit tests must never inherit the user's real recognition credentials."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def isolated_recognition_environment(monkeypatch):
    monkeypatch.setenv('ASSET_STORAGE','local')
    for key in ('GEMINI_API_KEY','GEMINI_MODEL','AI_FREE_TIER_ENABLED','AI_FREE_TIER_PROJECT_CONFIRMED','AI_ALLOW_PAID_REQUESTS'):
        monkeypatch.delenv(key,raising=False)
    from backend.scientific_assets.http import get
    from backend.foundation.errors import PipelineError
    def controlled_source(*args,**kwargs):
        if kwargs.get('client') is None:raise PipelineError('SOURCE_CONNECTION','Live source I/O is disabled in unit tests.',status=502)
        return get(*args,**kwargs)
    monkeypatch.setattr('backend.scientific_assets.nih.get',controlled_source)
    monkeypatch.setattr('backend.scientific_assets.pubchem.get',controlled_source)
