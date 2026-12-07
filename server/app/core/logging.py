from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from typing import Any

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="-")

_LOGGER_NAME = "ai_quiz"


def setup_logging(level: str = "INFO") -> None:
    logger = logging.getLogger(_LOGGER_NAME)
    if logger.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False


def log_event(event: str, **fields: Any) -> None:
    """结构化 JSON 日志：trace_id / event / 业务字段。"""
    payload: dict[str, Any] = {"trace_id": trace_id_var.get(), "event": event}
    payload.update({k: v for k, v in fields.items() if v is not None})
    logging.getLogger(_LOGGER_NAME).info(json.dumps(payload, ensure_ascii=False))
