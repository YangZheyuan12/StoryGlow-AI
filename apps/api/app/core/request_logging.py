from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable
from time import perf_counter
from uuid import uuid4

from fastapi import Request, Response

# A child of uvicorn.error keeps JSON request records visible under the default
# Uvicorn logging configuration while remaining independently capturable in tests.
REQUEST_LOGGER_NAME = "uvicorn.error.storyglow.request"
_SAFE_IDENTIFIER = re.compile(r"^[A-Za-z0-9._:-]{1,100}$")


def _safe_identifier(value: str | None, *, prefix: str) -> str:
    if value is not None and _SAFE_IDENTIFIER.fullmatch(value):
        return value
    return f"{prefix}_{uuid4().hex}"


async def request_logging_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Add request correlation and emit one privacy-safe structured log record."""

    request_id = _safe_identifier(request.headers.get("x-request-id"), prefix="req")
    request.state.request_id = request_id
    started_at = perf_counter()
    status_code = 500
    response: Response | None = None

    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception:
        request.state.error_type = "INTERNAL_ERROR"
        raise
    finally:
        path_params = request.scope.get("path_params", {})
        path_template = request.url.path
        for name, value in path_params.items():
            path_template = path_template.replace(str(value), f"{{{name}}}", 1)
        raw_conversation_id = path_params.get(
            "conversation_id", getattr(request.state, "conversation_id", None)
        )
        conversation_id = (
            _safe_identifier(str(raw_conversation_id), prefix="invalid")
            if raw_conversation_id is not None
            else None
        )
        elapsed_ms = round((perf_counter() - started_at) * 1000, 3)
        event = {
            "event": "http_request_completed",
            "request_id": request_id,
            "conversation_id": conversation_id,
            "method": request.method,
            "path": path_template,
            "status_code": status_code,
            "elapsed_ms": elapsed_ms,
            "error_type": getattr(request.state, "error_type", None),
        }
        logging.getLogger(REQUEST_LOGGER_NAME).info(
            json.dumps(event, ensure_ascii=False, separators=(",", ":"))
        )
