from __future__ import annotations

CODE_OK = 0
CODE_BAD_REQUEST = 40001
CODE_UNAUTHORIZED = 40101
CODE_NOT_FOUND = 40401
CODE_CONFLICT = 40901
CODE_RATE_LIMIT = 42901
CODE_AI_FAILED = 50001
CODE_REPORT_FAILED = 50002
CODE_INTERNAL = 50000


class ApiError(Exception):
    """业务异常：统一由 main.py 的异常处理器转换为响应包。"""

    def __init__(self, code: int, http_status: int, message: str):
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.message = message


def bad_request(message: str = "参数非法") -> ApiError:
    return ApiError(CODE_BAD_REQUEST, 400, message)


def unauthorized(message: str = "登录凭证无效或已过期") -> ApiError:
    return ApiError(CODE_UNAUTHORIZED, 401, message)


def not_found(message: str = "会话不存在或已过期") -> ApiError:
    return ApiError(CODE_NOT_FOUND, 404, message)


def conflict(message: str = "当前状态不允许该操作") -> ApiError:
    return ApiError(CODE_CONFLICT, 409, message)


def rate_limited(message: str = "触发限流，请稍后再试") -> ApiError:
    return ApiError(CODE_RATE_LIMIT, 429, message)


def ai_failed(message: str = "AI 生成失败，请重试") -> ApiError:
    return ApiError(CODE_AI_FAILED, 500, message)
