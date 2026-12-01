"""Request-local generation evidence. Raw images and credentials stay out of traces."""
from __future__ import annotations

import contextvars
import json
import logging
import secrets
import time
from contextlib import contextmanager
from pathlib import Path

from .config import settings

log = logging.getLogger("paper2lab.generation")
active = contextvars.ContextVar("generation_trace", default=None)
current_stage = contextvars.ContextVar("generation_stage", default=None)


class GenerationTrace:
    def __init__(self, operation: str):
        self.id = secrets.token_hex(10)
        self.operation = operation
        self.events = []
        self.outputs = []

    def finish(self):
        if not settings.scene_trace_dir:
            return
        try:
            folder = Path(settings.scene_trace_dir)
            folder.mkdir(parents=True, exist_ok=True)
            data = {"id": self.id, "operation": self.operation, "events": self.events, "outputs": self.outputs}
            (folder / f"{self.id}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except (OSError, TypeError, ValueError):
            log.warning("Could not save generation trace %s", self.id)


def record(event: str, *, output=None, **fields):
    trace = active.get()
    if trace is None:
        return
    entry = {"event": event, "stage": current_stage.get(), **fields}
    trace.events.append(entry)
    if settings.scene_trace_dir and output is not None:
        trace.outputs.append({"event": event, "data": output})
    log.info("trace=%s %s", trace.id, json.dumps(entry))


@contextmanager
def stage(name: str):
    token = current_stage.set(name)
    started = time.monotonic()
    record("started")
    try:
        yield
    except BaseException as exc:
        if getattr(exc, "stage", None) is None:
            exc.stage = name
        record("failed", category=getattr(exc, "category", type(exc).__name__), seconds=round(time.monotonic() - started, 3))
        raise
    else:
        record("finished", seconds=round(time.monotonic() - started, 3))
    finally:
        current_stage.reset(token)


class GenerationBudgetError(ValueError):
    category = "resource_budget"


def enforce_budget(resource: str, used: int, maximum: int):
    if used > maximum:
        raise GenerationBudgetError(f"The scene needs {used:,} {resource}. This server's generation budget is {maximum:,}.")
