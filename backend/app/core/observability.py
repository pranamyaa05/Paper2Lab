"""Process-local, bounded live telemetry. No bodies, query strings, or IPs are retained."""
from __future__ import annotations

import math
import time
from collections import Counter, deque
from hashlib import sha256
from threading import Lock

from fastapi import APIRouter, Request
from pydantic import BaseModel
from typing import Literal

PREFIX = "/api/v1/observability"


class Monitor:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.started = clock()
        self.requests = deque(maxlen=100_000)
        self.events = deque(maxlen=10_000)
        self.devices: dict[str, float] = {}
        self.total = self.failed = self.in_flight = 0
        self.lock = Lock()

    def touch(self, device):
        now = self.clock()
        self.devices = {key: seen for key, seen in self.devices.items() if seen > now - 60}
        if device:
            self.devices[sha256(device.encode()).hexdigest()[:16]] = now

    def record(self, method, path, status, duration, device=None):
        with self.lock:
            self.touch(device)
            self.total += 1
            self.failed += int(status >= 400)
            self.requests.append(dict(at=self.clock(), method=method, path=path, status=status, duration_ms=round(duration, 3)))

    def snapshot(self):
        with self.lock:
            now = self.clock()
            self.touch(None)
            while self.requests and self.requests[0]["at"] < now - 900:
                self.requests.popleft()
            while self.events and self.events[0]["at"] < now - 900:
                self.events.popleft()
            recent = [r for r in self.requests if r["at"] > now - 60]
            durations = sorted(r["duration_ms"] for r in recent)
            failures = sum(r["status"] >= 400 for r in recent)
            routes = {}
            for r in recent:
                key = f'{r["method"]} {r["path"]}'
                row = routes.setdefault(key, dict(route=key, requests=0, errors=0, total_ms=0))
                row["requests"] += 1
                row["errors"] += int(r["status"] >= 400)
                row["total_ms"] += r["duration_ms"]
            end = int(now // 60) * 60
            buckets = [dict(at=end - (14 - i) * 60, requests=0, errors=0) for i in range(15)]
            for r in self.requests:
                index = int((r["at"] - buckets[0]["at"]) // 60)
                if 0 <= index < 15:
                    buckets[index]["requests"] += 1
                    buckets[index]["errors"] += int(r["status"] >= 400)
            return dict(
                server_time=now, started_at=self.started, uptime_seconds=int(now - self.started),
                requests_per_minute=len(recent), failed_requests=failures,
                error_rate=round(100 * failures / len(recent), 2) if recent else 0,
                average_ms=round(sum(durations) / len(durations), 3) if durations else None,
                p95_ms=durations[math.ceil(len(durations) * .95) - 1] if durations else None,
                active_devices=len(self.devices), in_flight=self.in_flight,
                total_requests=self.total, total_failed=self.failed,
                history=buckets, routes=[dict(route=r["route"], requests=r["requests"], errors=r["errors"], average_ms=round(r["total_ms"] / r["requests"], 3)) for r in routes.values()],
                recent_requests=list(reversed(list(self.requests)[-50:])),
                recent_events=list(reversed(list(self.events)[-50:])),
                action_counts=dict(Counter(e["action"] for e in self.events if e["at"] > now - 60)),
                retention_limited=len(self.requests) == self.requests.maxlen,
            )


class MonitorMiddleware:
    """Measure through the final response body, including unhandled 500s."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/") or path == PREFIX + "/snapshot":
            return await self.app(scope, receive, send)
        monitor = scope["app"].state.monitor
        started = time.perf_counter()
        status = 500
        headers = dict(scope.get("headers", []))
        device = headers.get(b"x-paper2lab-device", b"").decode("ascii", errors="ignore")[:80]
        with monitor.lock:
            monitor.in_flight += 1

        async def capture(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, capture)
        except Exception:
            status = 500
            raise
        finally:
            route = scope.get("route")
            # Unknown paths share a label, preventing unbounded cardinality and path disclosure.
            monitor.record(scope["method"], getattr(route, "path", "(unmatched)"), status, (time.perf_counter() - started) * 1000, device)
            with monitor.lock:
                monitor.in_flight -= 1


class Activity(BaseModel):
    action: Literal["page_open", "sample_open", "image_upload", "parameter_change", "simulation_action", "part_select", "tutor_question", "lab_close", "template_select"]


router = APIRouter(prefix=PREFIX, tags=["Observability"])


@router.get("/snapshot")
async def snapshot(request: Request):
    from fastapi.responses import JSONResponse
    return JSONResponse(request.app.state.monitor.snapshot(), headers={"Cache-Control": "no-store"})


@router.post("/activity", status_code=204)
async def activity(body: Activity, request: Request):
    monitor = request.app.state.monitor
    with monitor.lock:
        monitor.touch(request.headers.get("x-paper2lab-device", "")[:80])
        monitor.events.append(dict(at=monitor.clock(), action=body.action))

