import asyncio
from types import SimpleNamespace

from app.agents import pipeline_router
from app.agents.pipeline_router import early_resolution, looks_like_circuit


def plan(title="Plan", subject="physics", parts=(), circuit=None, code=None):
    return SimpleNamespace(title=title, subject=subject, parts=[SimpleNamespace(name=n) for n in parts], circuit=circuit, code=code)


def test_circuits_are_recognised_and_other_physics_is_not():
    assert looks_like_circuit(plan("Series circuit", parts=["Resistor", "Battery"]))
    assert looks_like_circuit(plan("anything", circuit=object()))
    assert not looks_like_circuit(plan("Simple pulley", parts=["Pulley", "Mass"]))
    assert not looks_like_circuit(plan("PN junction diode circuit", parts=["Resistor", "Diode"]))  # a semiconductor topic, built from code
    assert not looks_like_circuit(plan("Electrolysis circuit", subject="chemistry", parts=["Beaker", "Battery"]))
    assert looks_like_circuit(plan("Series circuit", parts=["Resistor", "Battery"], code="def build(): pass"))  # code does not hide a circuit
    assert not looks_like_circuit(plan("Simple pulley", parts=["Pulley", "Rope", "Battery"]))


def _stub(monkeypatch, verified=None, reused=None):
    calls = []
    monkeypatch.setattr(pipeline_router, "resolve_upload_to_repository", lambda raw, store: verified)
    monkeypatch.setattr(pipeline_router, "get_asset_store", lambda: None)
    monkeypatch.setattr(pipeline_router.shared_store, "enabled", lambda: True)
    monkeypatch.setattr(pipeline_router.shared_store, "get_shared_store", lambda: SimpleNamespace(lookup_concept=lambda raw: reused))

    class Agent:
        def __init__(self, gemini):
            pass

        async def generate(self, image, method, raw):
            calls.append(method)
            return {"mode": "generic", "meta": {"builder": "trellis"}}

    monkeypatch.setattr("app.agents.organic.OrganicGeneratorAgent", Agent)
    return calls


def test_order_is_verified_then_shared_then_trellis_for_biology_only(monkeypatch):
    calls = _stub(monkeypatch)
    object.__setattr__(pipeline_router.settings, "auto_trellis", True)
    bio = {"subject": "biology", "title": "Human eye", "parts": [{"id": "a"}]}
    assert asyncio.run(early_resolution(bio, "img", None))["meta"]["builder"] == "trellis"
    assert calls == ["trellis"]
    for subject in ("chemistry", "physics"):
        assert asyncio.run(early_resolution({**bio, "subject": subject}, "img", None)) is None  # TRELLIS is for biology only
    assert calls == ["trellis"]


def test_verified_model_and_shared_lab_come_before_trellis(monkeypatch):
    calls = _stub(monkeypatch, verified={"meta": {"assetId": "nih-1"}})
    assert asyncio.run(early_resolution({"subject": "biology", "parts": [1]}, "img", None))["meta"]["assetId"] == "nih-1"
    calls = _stub(monkeypatch, reused={"meta": {"cacheHit": True}})
    assert asyncio.run(early_resolution({"subject": "biology", "parts": [1]}, "img", None))["meta"]["cacheHit"] is True
    assert calls == []
