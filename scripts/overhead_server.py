#!/usr/bin/env python3
"""Test-only gateway entrypoint that exposes the validation time per response.

The benchmark wraps the real independent ``check_output`` called by the
orchestrator and adds an ``X-FV-Validation-Ms`` test header.  No production API
schema or trace field changes.
"""

from __future__ import annotations

import contextvars
import os
import time

import uvicorn
from fallback_verdict.api import create_app
from fallback_verdict.contracts import check_output

_VALIDATION_MS: contextvars.ContextVar[float | None] = contextvars.ContextVar("fv_validation_ms", default=None)


def _timed_checker(source, precheck, raw):
    started = time.perf_counter()
    result = check_output(source, precheck, raw)
    _VALIDATION_MS.set(round((time.perf_counter() - started) * 1000, 3))
    return result


app = create_app(checker=_timed_checker)


@app.middleware("http")
async def _validation_header(request, call_next):
    _VALIDATION_MS.set(None)
    response = await call_next(request)
    value = _VALIDATION_MS.get()
    if value is not None:
        response.headers["X-FV-Validation-Ms"] = str(value)
    return response


if __name__ == "__main__":
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=int(os.environ.get("FV_PORT", "18200")),
        log_level="warning",
        access_log=False,
    )
