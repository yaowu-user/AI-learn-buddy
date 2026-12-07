from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Request, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_client_id
from app.api.envelope import respond
from app.core.config import settings
from app.core.errors import bad_request, not_found
from app.core.ratelimit import limiter
from app.db.base import get_db
from app.jobs.quiz_job import run_quiz_job
from app.schemas.api import (
    CreateSessionRequest,
    MistakeMasterRequest,
    PracticeRequest,
    ProfileUpdateRequest,
    RecordRenameRequest,
)
from app.services import quiz_service, user_service

router = APIRouter()

# 头像落在 server/uploads/avatars 下，通过 /static 暴露
UPLOAD_ROOT = Path(__file__).resolve().parents[3] / "uploads"
AVATAR_DIR = UPLOAD_ROOT / "avatars"
MAX_AVATAR_BYTES = 2 * 1024 * 1024
AVATAR_MARKER = "/static/avatars/"


def _detect_image_ext(raw: bytes) -> str | None:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return None


def _remove_avatar_file(avatar_url: str | None) -> None:
    if not avatar_url or AVATAR_MARKER not in avatar_url:
        return
    name = avatar_url.split(AVATAR_MARKER, 1)[1].strip("/")
    if not name or "/" in name or "\\" in name:
        return
    try:
        (AVATAR_DIR / name).unlink()
    except FileNotFoundError:
        pass


def _current_user(db: Session, client_id: str):
    return user_service.get_or_create_by_client(db, client_id)


@router.get("/me")
def get_me(
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    return respond(
        request,
        {
            "user": user_service.serialize_user(user),
            "stats": user_service.compute_stats(db, user.id),
        },
    )


@router.patch("/me")
def update_me(
    payload: ProfileUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    updated = user_service.update_profile(
        db,
        user,
        nickname=payload.nickname,
        avatar_url=payload.avatar_url,
    )
    return respond(request, {"user": user_service.serialize_user(updated)})


@router.get("/me/signin")
def get_signin(
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    return respond(request, user_service.signin_status(user))


@router.post("/me/signin")
def post_signin(
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    user, streak, reward, already_signed = user_service.sign_in(db, user)
    status = user_service.signin_status(user)
    return respond(
        request,
        {
            **status,
            "streak": streak,
            "reward": reward,
            "already_signed": already_signed,
            "user": user_service.serialize_user(user),
        },
    )


@router.post("/me/avatar")
async def upload_avatar(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    raw = await file.read(MAX_AVATAR_BYTES + 1)
    if not raw:
        raise bad_request("头像文件为空")
    if len(raw) > MAX_AVATAR_BYTES:
        raise bad_request("头像不能超过 2 MB")
    ext = _detect_image_ext(raw)
    if ext is None:
        raise bad_request("仅支持 JPG / PNG / WebP 图片")

    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{user.id}-{uuid.uuid4().hex[:10]}.{ext}"
    (AVATAR_DIR / filename).write_bytes(raw)

    old_url = user.avatar_url
    avatar_url = f"{str(request.base_url).rstrip('/')}{AVATAR_MARKER}{filename}"
    updated = user_service.update_profile(db, user, avatar_url=avatar_url)
    _remove_avatar_file(old_url)
    return respond(request, {"user": user_service.serialize_user(updated)})


@router.delete("/me")
def delete_me(
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    user_service.delete_user(db, user)
    return respond(request, {"deleted": True})


@router.get("/me/stats")
def get_stats(
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    return respond(request, user_service.compute_stats(db, user.id))


@router.get("/me/history")
def get_history(
    request: Request,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    return respond(request, user_service.list_history(db, user.id, page=page, size=size))


@router.get("/me/history/{record_id}")
def get_history_detail(
    record_id: str,
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    detail = user_service.get_history_detail(db, user.id, record_id)
    if detail is None:
        raise not_found("闯关记录不存在")
    return respond(request, detail)


@router.patch("/me/history/{record_id}")
def rename_history(
    record_id: str,
    payload: RecordRenameRequest,
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    record = user_service.rename_history(db, user.id, record_id, payload.title)
    if record is None:
        raise not_found("闯关记录不存在")
    return respond(request, user_service.serialize_record(record))


@router.delete("/me/history/{record_id}")
def delete_history(
    record_id: str,
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    if not user_service.delete_history(db, user.id, record_id):
        raise not_found("闯关记录不存在")
    return respond(request, {"deleted": True, "id": record_id})


@router.delete("/me/history")
def clear_history(
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    deleted = user_service.clear_history(db, user.id)
    return respond(request, {"deleted": deleted, "count": deleted})


@router.get("/me/mistakes")
def get_mistakes(
    request: Request,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    knowledge_point: str | None = Query(None, max_length=100),
    mastered: bool | None = Query(None),
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    return respond(
        request,
        user_service.list_mistakes(
            db,
            user.id,
            page=page,
            size=size,
            knowledge_point=knowledge_point,
            mastered=mastered,
        ),
    )


@router.post("/me/mistakes/{mistake_id}/master")
def master_mistake(
    mistake_id: str,
    payload: MistakeMasterRequest,
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    item = user_service.get_mistake(db, user.id, mistake_id)
    if item is None:
        raise not_found("错题不存在")
    updated = user_service.mark_mastered(db, item, payload.mastered)
    return respond(request, {"item": user_service.serialize_mistake(updated)})


@router.post("/me/mistakes/practice")
def practice_mistakes(
    payload: PracticeRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    points = [point.strip() for point in payload.knowledge_points if point.strip()]
    if not points:
        stats = user_service.compute_stats(db, user.id)
        points = [item["name"] for item in stats["weak_points"]]
    if not points:
        raise bad_request("当前没有可重练的错题")

    topic = "错题重练：" + "、".join(points[:3])
    topic = topic[:500]
    limiter.hit_daily(client_id, "generate", settings.daily_quota_generate)
    user_service.mark_mistakes_reviewed(db, user.id, points)
    session = quiz_service.create_session(
        client_id,
        CreateSessionRequest(topic=topic, question_count=payload.limit, difficulty="normal"),
        practice=True,
        practice_points=points,
    )
    background_tasks.add_task(run_quiz_job, session.id)
    return respond(
        request,
        {"session_id": session.id, "status": session.status, "topic": topic},
        201,
    )
