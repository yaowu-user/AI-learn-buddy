from __future__ import annotations

import hashlib
import json
import urllib.parse
import urllib.request

from fastapi import APIRouter, Request

from app.api.envelope import respond
from app.core.config import settings
from app.core.errors import bad_request, unauthorized
from app.core.logging import log_event
from app.core.security import create_anon_token, create_user_token
from app.db.base import session_scope
from app.schemas.api import AnonymousRequest, WechatLoginRequest
from app.services import user_service

router = APIRouter()


def _auth_payload(client_id: str, user_payload: dict | None, token: str) -> dict:
    return {
        # token 为文档约定的字段；anon_token 保留兼容现有客户端
        "token": token,
        "anon_token": token,
        "expires_in": settings.jwt_expire_days * 86400,
        "user": user_payload,
    }


@router.post("/auth/anonymous")
def anonymous_token(payload: AnonymousRequest, request: Request):
    client_id = payload.client_id
    try:
        with session_scope() as db:
            user = user_service.get_or_create_by_client(db, client_id)
            user_payload = user_service.serialize_user(user)
            token = create_user_token(user.id, client_id)
    except Exception:  # noqa: BLE001 - 数据库不可用时仍可匿名使用
        user_payload = None
        token = create_anon_token(client_id)
    return respond(request, _auth_payload(client_id, user_payload, token))


@router.post("/auth/wechat")
def wechat_login(payload: WechatLoginRequest, request: Request):
    openid = _resolve_openid(payload.code, payload.client_id)
    device_id = payload.client_id or openid
    with session_scope() as db:
        user = user_service.get_or_create_by_openid(
            db,
            openid,
            client_id=device_id,
            nickname=payload.nickname,
            avatar_url=payload.avatar_url,
        )
        user_payload = user_service.serialize_user(user)

    token = create_user_token(user.id, device_id)
    log_event("wechat_login", client_id=device_id, openid_bound=True)
    return respond(request, _auth_payload(device_id, user_payload, token))


@router.post("/auth/logout")
def logout(request: Request):
    """JWT 无状态，服务端不吊销；客户端负责清除本地登录态。"""
    return respond(request, {"ok": True})


def _resolve_openid(code: str, client_id: str | None) -> str:
    if settings.wx_appid and settings.wx_secret and code:
        return _code2session(code)
    if not settings.allow_dev_login:
        raise unauthorized("未配置微信登录，且开发态登录已关闭")
    seed = client_id or code
    if not seed:
        raise bad_request("缺少 code 或 client_id")
    return "dev_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def _code2session(code: str) -> str:
    query = urllib.parse.urlencode(
        {
            "appid": settings.wx_appid,
            "secret": settings.wx_secret,
            "js_code": code,
            "grant_type": "authorization_code",
        }
    )
    url = f"https://api.weixin.qq.com/sns/jscode2session?{query}"
    try:
        with urllib.request.urlopen(url, timeout=8) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise bad_request("微信登录请求失败，请重试") from exc
    if data.get("errcode") or not data.get("openid"):
        raise unauthorized(f"微信登录失败：{data.get('errmsg') or '未知错误'}")
    return str(data["openid"])
