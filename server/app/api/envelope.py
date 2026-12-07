from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse


def respond(
    request: Request,
    data: Any = None,
    http_status: int = 200,
    *,
    message: str = "ok",
) -> JSONResponse:
    trace_id = getattr(request.state, "trace_id", "-")
    return JSONResponse(
        status_code=http_status,
        content={
            "code": 0,
            "message": message,
            "data": data,
            "trace_id": trace_id,
        },
    )
