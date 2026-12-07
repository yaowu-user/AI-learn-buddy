from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.envelope import respond
from app.api.v1 import (
    auth,
    events,
    feedback,
    knowledge,
    me,
    recommendations,
    reports,
    sessions,
)
from app.core.config import settings
from app.core.errors import CODE_BAD_REQUEST, ApiError
from app.core.logging import setup_logging, trace_id_var
from app.db.base import init_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging(settings.log_level)
    try:
        init_db()
    except Exception as exc:  # noqa: BLE001 - 数据库不可用时不阻断核心闭环
        import logging

        logging.getLogger("app").warning("数据库初始化失败，将以无持久化模式运行：%s", exc)
    yield


app = FastAPI(
    title="AI 闯关学习 API",
    version="0.1.0",
    description="P0：内存会话 + DeepSeek（Mock 可跑通全链路）",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Trace-Id"],
)

# 用户上传的头像等静态资源
UPLOAD_ROOT = Path(__file__).resolve().parent.parent / "uploads"
UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=UPLOAD_ROOT), name="static")


@app.middleware("http")
async def trace_middleware(request: Request, call_next):
    trace_id = request.headers.get("x-trace-id") or uuid.uuid4().hex[:16]
    token = trace_id_var.set(trace_id)
    request.state.trace_id = trace_id
    try:
        response = await call_next(request)
    finally:
        trace_id_var.reset(token)
    response.headers["X-Trace-Id"] = trace_id
    return response


@app.exception_handler(ApiError)
async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.http_status,
        content={
            "code": exc.code,
            "message": exc.message,
            "data": None,
            "trace_id": getattr(request.state, "trace_id", "-"),
        },
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    first = errors[0] if errors else {}
    location = ".".join(str(part) for part in first.get("loc", []) if part != "body")
    message = str(first.get("msg", "参数非法"))
    if location:
        message = f"{location}: {message}"
    return JSONResponse(
        status_code=400,
        content={
            "code": CODE_BAD_REQUEST,
            "message": message,
            "data": None,
            "trace_id": getattr(request.state, "trace_id", "-"),
        },
    )


@app.get("/health")
def health(request: Request):
    return respond(
        request,
        {
            "status": "ok",
            "mock_ai": settings.use_mock,
            "prompt_version": settings.quiz_prompt_version,
        },
    )


app.include_router(auth.router, prefix="/api/v1")
app.include_router(sessions.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(feedback.router, prefix="/api/v1")
app.include_router(events.router, prefix="/api/v1")
app.include_router(me.router, prefix="/api/v1")
app.include_router(knowledge.router, prefix="/api/v1")
app.include_router(recommendations.router, prefix="/api/v1")
