"""Small structured timings; callers pass identifiers/metrics, never request payloads."""

import json
import logging
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar

from .config import settings

log = logging.getLogger("safespace.performance")
if not log.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(handler)
log.setLevel(logging.INFO)
log.propagate = False
_context = ContextVar("performance_context", default=None)


def emit(stage, **fields):
    if settings.performance_logging_enabled:
        log.info(
            json.dumps(
                {
                    "event": "performance",
                    "time": time.time(),
                    **(_context.get() or {}),
                    "stage": stage,
                    **fields,
                }
            )
        )


@contextmanager
def context(**fields):
    token = _context.set({**(_context.get() or {}), **fields})
    try:
        yield
    finally:
        _context.reset(token)


@contextmanager
def request_context():
    with context(request_id=uuid.uuid4().hex):
        yield _context.get()["request_id"]


@contextmanager
def span(stage, **fields):
    started = time.perf_counter()
    try:
        yield
    except Exception as exc:
        emit(
            stage,
            **fields,
            elapsed_ms=round((time.perf_counter() - started) * 1000, 2),
            outcome="error",
            error_type=type(exc).__name__,
        )
        raise
    else:
        emit(
            stage,
            **fields,
            elapsed_ms=round((time.perf_counter() - started) * 1000, 2),
            outcome="ok",
        )
