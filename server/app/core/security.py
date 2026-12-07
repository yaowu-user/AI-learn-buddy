from __future__ import annotations

import time
from dataclasses import dataclass

import jwt

from app.core.config import settings
from app.core.errors import unauthorized


@dataclass(frozen=True)
class TokenIdentity:
    """登录态里只保存标识，不保存任何实名信息。"""

    client_id: str
    user_id: str | None = None


def create_anon_token(client_id: str, *, now: float | None = None) -> str:
    """签发匿名 token（只含 client_id，不采集任何实名信息）。"""
    issued = time.time() if now is None else now
    payload = {
        "sub": client_id,
        "typ": "anon",
        "iat": int(issued),
        "exp": int(issued + settings.jwt_expire_days * 86400),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def create_user_token(
    user_id: str, client_id: str, *, now: float | None = None
) -> str:
    """签发用户 token：sub=用户 id，did=设备标识，便于同时支持多端与核心会话。"""
    issued = time.time() if now is None else now
    payload = {
        "sub": user_id,
        "did": client_id,
        "typ": "user",
        "iat": int(issued),
        "exp": int(issued + settings.jwt_expire_days * 86400),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> TokenIdentity:
    """解析 token，兼容旧版只含 client_id 的匿名 token。"""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise unauthorized() from exc

    token_type = payload.get("typ")
    if token_type == "anon":
        client_id = payload.get("sub")
        if not client_id:
            raise unauthorized()
        return TokenIdentity(client_id=str(client_id))

    if token_type == "user":
        user_id = payload.get("sub")
        client_id = payload.get("did")
        if not user_id or not client_id:
            raise unauthorized()
        return TokenIdentity(client_id=str(client_id), user_id=str(user_id))

    raise unauthorized()


def decode_anon_token(token: str) -> str:
    """旧接口保留：返回 client_id。"""
    return decode_token(token).client_id
