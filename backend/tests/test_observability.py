"""Actual ASGI requests plus deterministic window/percentile calculations."""
import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.observability import Monitor, MonitorMiddleware, router


def make_app():
    app = FastAPI()
    app.state.monitor = Monitor()
    app.add_middleware(MonitorMiddleware)
    app.include_router(router)

    @app.get("/api/ok")
    async def ok():
        await asyncio.sleep(.015)
        return {"ok": True}

    @app.get("/api/crash")
    async def crash():
        raise RuntimeError("test exception")

    return app


def test_real_requests_errors_poll_exclusion_and_latency():
    app = make_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        headers = {"X-Paper2Lab-Device": "browser-one"}
        assert client.get("/api/ok", headers=headers).status_code == 200
        assert client.get("/api/unknown?secret=not-retained", headers=headers).status_code == 404
        assert client.get("/api/crash", headers=headers).status_code == 500
        data = client.get("/api/v1/observability/snapshot").json()
        assert data["total_requests"] == data["requests_per_minute"] == 3
        assert data["failed_requests"] == 2
        assert data["error_rate"] == pytest.approx(66.67)
        assert data["active_devices"] == 1
        assert data["average_ms"] > 0
        assert data["p95_ms"] >= 10
        assert data["in_flight"] == 0
        assert "secret" not in str(data)
        assert "browser-one" not in str(data)
        for _ in range(3):
            snapshot = client.get("/api/v1/observability/snapshot", headers={"X-Paper2Lab-Device": "observer"})
            assert snapshot.headers["cache-control"] == "no-store"
            assert snapshot.json()["total_requests"] == 3
            assert snapshot.json()["active_devices"] == 1


def test_five_real_action_requests_and_validation():
    app = make_app()
    with TestClient(app) as client:
        actions = ["sample_open", "parameter_change", "simulation_action", "part_select", "tutor_question"]
        for action in actions:
            assert client.post("/api/v1/observability/activity", json={"action": action}, headers={"X-Paper2Lab-Device": "judge"}).status_code == 204
        data = client.get("/api/v1/observability/snapshot").json()
        assert data["total_requests"] == 5
        assert data["action_counts"] == dict.fromkeys(actions, 1)
        assert data["active_devices"] == 1
        assert client.post("/api/v1/observability/activity", json={"action": "made-up"}).status_code == 422
        assert client.get("/api/v1/observability/snapshot").json()["failed_requests"] == 1


def test_window_expiry_devices_and_nearest_rank_p95():
    now = [1800.]
    monitor = Monitor(clock=lambda: now[0])
    for duration in range(1, 21):
        monitor.record("GET", "/api/ok", 500 if duration == 20 else 200, duration, "one")
    monitor.record("GET", "/api/ok", 200, 10, "two")
    data = monitor.snapshot()
    assert data["p95_ms"] == 19
    assert data["average_ms"] == pytest.approx(220 / 21, abs=.001)
    assert data["active_devices"] == 2
    assert sum(b["requests"] for b in data["history"]) == 21
    now[0] += 61
    data = monitor.snapshot()
    assert data["requests_per_minute"] == data["active_devices"] == data["failed_requests"] == 0
    assert data["average_ms"] is data["p95_ms"] is None
    assert data["total_requests"] == 21
    now[0] += 901
    assert monitor.snapshot()["recent_requests"] == []
