"""In-process sliding-window rate limiter for external repository discovery endpoints."""
from __future__ import annotations

import time
from collections import OrderedDict, deque
from threading import Lock
from fastapi import Request
from .errors import PipelineError


class LocalRateLimiter:
    def __init__(self):
        self.entries, self.lock = OrderedDict(), Lock()

    def check(self, request: Request, limit: int):
        key = request.client.host if request.client else "unknown"
        current = time.monotonic()
        with self.lock:
            queue = self.entries.setdefault(key, deque())
            while queue and queue[0] <= current - 60:
                queue.popleft()
            if len(queue) >= limit:
                raise PipelineError(
                    "RATE_LIMIT",
                    "Too many processing requests. Retry after one minute.",
                    True,
                    429,
                )
            queue.append(current)
            self.entries.move_to_end(key)
            if len(self.entries) > 4096:
                self.entries.popitem(last=False)
