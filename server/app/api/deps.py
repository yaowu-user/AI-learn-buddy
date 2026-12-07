from __future__ import annotations

from fastapi import Request

from app.core.errors import unauthorized
from app.core.security import TokenIdentity, decode_token


def get_identity(request: Request) -> TokenIdentity:
    authorization = request.headers.get("authorization", "")
    if not authorization.lower().startswith("bearer "):
        raise unauthorized("缺少登录凭证")
    token = authorization[7:].strip()
    if not token:
        raise unauthorized("缺少登录凭证")
    return decode_token(token)


def get_client_id(request: Request) -> str:
    return get_identity(request).client_id


def client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
