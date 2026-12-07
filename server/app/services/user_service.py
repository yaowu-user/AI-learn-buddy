from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.base import utcnow
from app.db.models import AppUser, MistakeItem, QuizRecord, UserDevice

DEFAULT_NICKNAME = "闯关同学"


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc).isoformat()


def serialize_user(user: AppUser) -> dict:
    return {
        "id": user.id,
        "nickname": user.nickname,
        "avatar_url": user.avatar_url,
        "openid_bound": bool(user.openid),
        "coins": int(user.coins or 0),
        "sign_streak": int(user.sign_streak or 0),
        "last_sign_date": (
            user.last_sign_date.isoformat() if user.last_sign_date else None
        ),
        "created_at": _iso(user.created_at),
        "last_login_at": _iso(user.last_login_at),
    }


# ---------- 身份：设备 -> 账号 ----------

def get_by_client(db: Session, client_id: str) -> AppUser | None:
    """以 user_device 为准；兼容尚未迁移、只写了 app_user.client_id 的旧数据。"""
    device = db.get(UserDevice, client_id)
    if device is not None:
        return db.get(AppUser, device.user_id)
    return db.scalar(select(AppUser).where(AppUser.client_id == client_id))


def _touch_device(
    db: Session, client_id: str, user_id: str, platform: str = "unknown"
) -> UserDevice:
    now = utcnow()
    device = db.get(UserDevice, client_id)
    if device is None:
        device = UserDevice(
            client_id=client_id,
            user_id=user_id,
            platform=platform,
            created_at=now,
            last_seen_at=now,
        )
        db.add(device)
    else:
        device.user_id = user_id
        device.last_seen_at = now
        if platform != "unknown":
            device.platform = platform
    return device


def get_or_create_by_client(
    db: Session,
    client_id: str,
    *,
    platform: str = "unknown",
) -> AppUser:
    user = get_by_client(db, client_id)
    if user is None:
        user = AppUser(
            client_id=client_id,
            nickname=DEFAULT_NICKNAME,
            last_login_at=utcnow(),
        )
        db.add(user)
        db.flush()
    else:
        user.last_login_at = utcnow()
    _touch_device(db, client_id, user.id, platform)
    db.commit()
    db.refresh(user)
    return user


def get_or_create_by_openid(
    db: Session,
    openid: str,
    *,
    client_id: str | None = None,
    nickname: str | None = None,
    avatar_url: str | None = None,
) -> AppUser:
    """绑定 / 合并微信身份。

    - openid 不存在：优先把当前匿名账号升级，否则新建账号。
    - openid 已存在且与当前设备账号不同：把当前设备账号合并过去，保留 openid 账号。
    - 设备始终重新指向最终账号，保证本机 token 继续可用。
    """
    openid_user = db.scalar(select(AppUser).where(AppUser.openid == openid))
    device = db.get(UserDevice, client_id) if client_id else None
    device_user = db.get(AppUser, device.user_id) if device else None
    now = utcnow()

    if openid_user is None:
        if device_user is not None and device_user.openid is None:
            user = device_user
            user.openid = openid
            user.last_login_at = now
            # 用户手动改过昵称时，微信登录不覆盖
            if nickname and (not user.nickname or user.nickname == DEFAULT_NICKNAME):
                user.nickname = nickname
            if avatar_url:
                user.avatar_url = avatar_url
            db.flush()
        else:
            # 当前设备已绑定其他微信身份时，不合并数据，仅把设备切到新账号
            if device_user is not None and device_user.client_id == client_id:
                device_user.client_id = None
                db.flush()
            user = AppUser(
                openid=openid,
                client_id=client_id,
                nickname=nickname or DEFAULT_NICKNAME,
                avatar_url=avatar_url,
                last_login_at=now,
            )
            db.add(user)
            db.flush()
        if client_id:
            _touch_device(db, client_id, user.id, "weapp")
        db.commit()
        db.refresh(user)
        return user

    if device_user is not None and device_user.id != openid_user.id:
        _merge_user(db, target=openid_user, source=device_user)

    openid_user.last_login_at = now
    if nickname and (
        not openid_user.nickname or openid_user.nickname == DEFAULT_NICKNAME
    ):
        openid_user.nickname = nickname
    if avatar_url:
        openid_user.avatar_url = avatar_url

    if client_id:
        # 释放可能占用同一 client_id 的兼容字段，再同步到当前账号
        owner = db.scalar(select(AppUser).where(AppUser.client_id == client_id))
        if owner is not None and owner.id != openid_user.id:
            owner.client_id = None
            db.flush()
        openid_user.client_id = client_id
        _touch_device(db, client_id, openid_user.id, "weapp")

    db.commit()
    db.refresh(openid_user)
    return openid_user


def _merge_user(db: Session, *, target: AppUser, source: AppUser) -> None:
    """把 source 的学习数据合并到 target；同一道错题去重并保留已掌握状态。"""
    db.execute(
        select(AppUser)
        .where(AppUser.id.in_([target.id, source.id]))
        .with_for_update()
    )

    db.query(QuizRecord).filter(QuizRecord.user_id == source.id).update(
        {QuizRecord.user_id: target.id}, synchronize_session=False
    )
    db.query(UserDevice).filter(UserDevice.user_id == source.id).update(
        {UserDevice.user_id: target.id}, synchronize_session=False
    )

    target_items = {
        item.question_id: item
        for item in db.scalars(
            select(MistakeItem).where(MistakeItem.user_id == target.id)
        ).all()
    }
    for item in db.scalars(
        select(MistakeItem).where(MistakeItem.user_id == source.id)
    ).all():
        existing = target_items.get(item.question_id)
        if existing is None:
            item.user_id = target.id
            continue
        if item.mastered and not existing.mastered:
            existing.mastered = True
            existing.mastered_at = item.mastered_at
        existing.review_count = max(existing.review_count, item.review_count)
        if item.last_reviewed_at and (
            existing.last_reviewed_at is None
            or item.last_reviewed_at > existing.last_reviewed_at
        ):
            existing.last_reviewed_at = item.last_reviewed_at
        db.delete(item)

    source.client_id = None
    source.openid = None
    source.unionid = None
    db.flush()
    db.delete(source)
    db.flush()


def update_profile(
    db: Session,
    user: AppUser,
    *,
    nickname: str | None = None,
    avatar_url: str | None = None,
) -> AppUser:
    if nickname is not None:
        user.nickname = nickname.strip()
    if avatar_url is not None:
        user.avatar_url = avatar_url or None
    user.updated_at = utcnow()
    db.commit()
    db.refresh(user)
    return user


def delete_user(db: Session, user: AppUser) -> None:
    """物理删除账号，数据库外键级联清空设备、闯关记录与错题。"""
    db.delete(user)
    db.commit()


# ---------- 统计 ----------

def _level_for_xp(xp: int) -> tuple[int, str, int]:
    thresholds = [
        (0, "新手", 100),
        (100, "学徒", 300),
        (300, "进阶", 600),
        (600, "熟练", 1000),
        (1000, "达人", 2000),
    ]
    level = 1
    name = "新手"
    next_xp = 100
    for index, (base, label, target) in enumerate(thresholds, start=1):
        if xp >= base:
            level, name, next_xp = index, label, target
    return level, name, next_xp


def _local_zone() -> ZoneInfo:
    return ZoneInfo(settings.user_timezone)


def _local_now() -> datetime:
    return datetime.now(_local_zone())


def _local_date(value: datetime) -> date:
    return value.replace(tzinfo=timezone.utc).astimezone(_local_zone()).date()


def _streak_days(days: set[date], today: date) -> int:
    if not days:
        return 0
    cursor = today if today in days else today - timedelta(days=1)
    count = 0
    while cursor in days:
        count += 1
        cursor -= timedelta(days=1)
    return count


# ---------- 每日签到 ----------

SIGNIN_MILESTONES = {4: 30, 7: 30, 8: 50, 30: 50}
SIGNIN_MAX_REWARD = 100


def signin_reward(streak: int) -> int:
    """连续签到奖励：4/7 天 30 币，8/30 天 50 币，31 天起每天 100 币。"""
    if streak >= 31:
        return SIGNIN_MAX_REWARD
    if streak in SIGNIN_MILESTONES:
        return SIGNIN_MILESTONES[streak]
    return 10


def _effective_sign_streak(user: AppUser, today: date) -> int:
    if not user.last_sign_date:
        return 0
    if user.last_sign_date in (today, today - timedelta(days=1)):
        return int(user.sign_streak or 0)
    return 0


def signin_status(user: AppUser) -> dict:
    today = _local_now().date()
    signed_today = user.last_sign_date == today
    streak = _effective_sign_streak(user, today)
    target_streak = streak + 1
    return {
        "signed_today": signed_today,
        "streak": streak,
        "next_day": target_streak,
        "coins": int(user.coins or 0),
        "today_reward": signin_reward(streak if signed_today else target_streak),
        "next_reward": signin_reward(target_streak),
        "rewards": [
            {"day": day, "coins": signin_reward(day)} for day in range(1, 8)
        ],
    }


def sign_in(db: Session, user: AppUser) -> tuple[AppUser, int, int, bool]:
    """每日签到（幂等）：返回 (用户, 连续天数, 本次奖励, 是否已签过)。"""
    today = _local_now().date()
    if user.last_sign_date == today:
        streak = _effective_sign_streak(user, today)
        return user, streak, 0, True

    if user.last_sign_date == today - timedelta(days=1):
        streak = int(user.sign_streak or 0) + 1
    else:
        streak = 1

    reward = signin_reward(streak)
    user.sign_streak = streak
    user.last_sign_date = today
    user.coins = int(user.coins or 0) + reward
    user.updated_at = utcnow()
    db.commit()
    db.refresh(user)
    return user, streak, reward, False


def compute_stats(db: Session, user_id: str) -> dict:
    # 只统计真正完成且报告可用的记录；report_failed 仅在历史详情展示基础统计
    records = db.scalars(
        select(QuizRecord)
        .where(QuizRecord.user_id == user_id, QuizRecord.status == "done")
        .order_by(QuizRecord.created_at.desc())
    ).all()

    quiz_count = len(records)
    total_questions = sum(int(r.question_count or 0) for r in records)
    total_correct = sum(int(r.correct_count or 0) for r in records)
    avg_score = round(sum(int(r.score or 0) for r in records) / quiz_count) if quiz_count else 0
    xp = total_correct * 10
    level, level_name, next_xp = _level_for_xp(xp)
    streak = _streak_days(
        {_local_date(r.created_at) for r in records}, _local_now().date()
    )

    mistake_rows = db.execute(
        select(MistakeItem.knowledge_point, func.count(MistakeItem.id))
        .where(MistakeItem.user_id == user_id, MistakeItem.mastered.is_(False))
        .group_by(MistakeItem.knowledge_point)
        .order_by(func.count(MistakeItem.id).desc())
        .limit(5)
    ).all()
    weak_points = [{"name": name, "count": count} for name, count in mistake_rows]

    total_mistakes = db.scalar(
        select(func.count(MistakeItem.id)).where(MistakeItem.user_id == user_id)
    )
    mastered = db.scalar(
        select(func.count(MistakeItem.id)).where(
            MistakeItem.user_id == user_id, MistakeItem.mastered.is_(True)
        )
    )

    return {
        "quiz_count": quiz_count,
        "total_questions": total_questions,
        "total_correct": total_correct,
        "avg_score": avg_score,
        "xp": xp,
        "level": level,
        "level_name": level_name,
        "next_level_xp": next_xp,
        "streak_days": streak,
        "weak_points": weak_points,
        "mistake_total": int(total_mistakes or 0),
        "mistake_mastered": int(mastered or 0),
    }


# ---------- 历史记录 ----------

def serialize_record(record: QuizRecord) -> dict:
    return {
        "id": record.id,
        "topic": record.topic,
        "title": record.title,
        "score": record.score,
        "level": record.level,
        "accuracy": float(record.accuracy) if record.accuracy is not None else None,
        "correct_count": record.correct_count,
        "question_count": record.question_count,
        "status": record.status,
        "share_id": record.share_id,
        "created_at": _iso(record.created_at),
    }


def list_history(db: Session, user_id: str, *, page: int, size: int) -> dict:
    base: Select = select(QuizRecord).where(
        QuizRecord.user_id == user_id, QuizRecord.score.is_not(None)
    )
    total = db.scalar(
        select(func.count()).select_from(base.subquery())
    ) or 0
    rows = db.scalars(
        base.order_by(QuizRecord.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    return {
        "items": [serialize_record(row) for row in rows],
        "total": int(total),
        "page": page,
        "size": size,
    }


def get_history_detail(db: Session, user_id: str, record_id: str) -> dict | None:
    record = _get_record(db, user_id, record_id)
    if record is None:
        return None
    return {
        **serialize_record(record),
        "report": record.report,
        "local_stats": record.local_stats,
        "questions": record.questions,
        "answers": record.answers,
    }


def _get_record(db: Session, user_id: str, record_id: str) -> QuizRecord | None:
    return db.scalar(
        select(QuizRecord).where(
            QuizRecord.id == record_id, QuizRecord.user_id == user_id
        )
    )


def rename_history(
    db: Session, user_id: str, record_id: str, title: str
) -> QuizRecord | None:
    """重命名闯关记录；只影响展示名称，不改动主题与报告内容。"""
    record = _get_record(db, user_id, record_id)
    if record is None:
        return None
    record.title = title
    record.updated_at = utcnow()
    db.commit()
    db.refresh(record)
    return record


def delete_history(db: Session, user_id: str, record_id: str) -> bool:
    """删除单条闯关记录，并级联清空该记录产生的错题。"""
    record = _get_record(db, user_id, record_id)
    if record is None:
        return False
    db.delete(record)
    db.commit()
    return True


def clear_history(db: Session, user_id: str) -> int:
    """清空当前用户的全部闯关记录及其关联错题，返回删除条数。"""
    record_ids = db.scalars(
        select(QuizRecord.id).where(QuizRecord.user_id == user_id)
    ).all()
    if not record_ids:
        return 0
    db.query(MistakeItem).filter(
        MistakeItem.user_id == user_id,
        MistakeItem.record_id.in_(record_ids),
    ).delete(synchronize_session=False)
    deleted = db.query(QuizRecord).filter(
        QuizRecord.user_id == user_id
    ).delete(synchronize_session=False)
    db.commit()
    return int(deleted or 0)


# ---------- 错题本 ----------

def serialize_mistake(item: MistakeItem) -> dict:
    return {
        "id": item.id,
        "record_id": item.record_id,
        "question_id": item.question_id,
        "seq": item.seq,
        "stem": item.stem,
        "options": item.options,
        "answer": item.answer,
        "explanation": item.explanation,
        "knowledge_point": item.knowledge_point,
        "your_answer": item.your_answer,
        "mastered": item.mastered,
        "review_count": item.review_count,
        "mastered_at": _iso(item.mastered_at),
        "created_at": _iso(item.created_at),
    }


def list_mistakes(
    db: Session,
    user_id: str,
    *,
    page: int,
    size: int,
    knowledge_point: str | None = None,
    mastered: bool | None = None,
) -> dict:
    base: Select = select(MistakeItem).where(MistakeItem.user_id == user_id)
    if knowledge_point:
        base = base.where(MistakeItem.knowledge_point == knowledge_point)
    if mastered is not None:
        base = base.where(MistakeItem.mastered.is_(mastered))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(MistakeItem.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    points = db.execute(
        select(MistakeItem.knowledge_point, func.count(MistakeItem.id))
        .where(MistakeItem.user_id == user_id)
        .group_by(MistakeItem.knowledge_point)
        .order_by(func.count(MistakeItem.id).desc())
    ).all()
    return {
        "items": [serialize_mistake(row) for row in rows],
        "total": int(total),
        "page": page,
        "size": size,
        "knowledge_points": [{"name": name, "count": count} for name, count in points],
    }


def get_mistake(db: Session, user_id: str, mistake_id: str) -> MistakeItem | None:
    return db.scalar(
        select(MistakeItem).where(
            MistakeItem.id == mistake_id, MistakeItem.user_id == user_id
        )
    )


def mark_mastered(db: Session, item: MistakeItem, mastered: bool) -> MistakeItem:
    item.mastered = mastered
    item.mastered_at = utcnow() if mastered else None
    db.commit()
    db.refresh(item)
    return item


def mark_mistakes_reviewed(db: Session, user_id: str, knowledge_points: list[str]) -> int:
    points = [point for point in knowledge_points if point]
    if not points:
        return 0
    now = utcnow()
    updated = db.query(MistakeItem).filter(
        MistakeItem.user_id == user_id,
        MistakeItem.knowledge_point.in_(points),
        MistakeItem.mastered.is_(False),
    ).update(
        {
            MistakeItem.review_count: MistakeItem.review_count + 1,
            MistakeItem.last_reviewed_at: now,
        },
        synchronize_session=False,
    )
    db.commit()
    return int(updated or 0)


def mark_mastered_by_points(
    db: Session, user_id: str, knowledge_points: list[str]
) -> int:
    """重练后按知识点自动联动掌握状态。"""
    points = [point for point in knowledge_points if point]
    if not points:
        return 0
    now = utcnow()
    updated = db.query(MistakeItem).filter(
        MistakeItem.user_id == user_id,
        MistakeItem.knowledge_point.in_(points),
        MistakeItem.mastered.is_(False),
    ).update(
        {MistakeItem.mastered: True, MistakeItem.mastered_at: now},
        synchronize_session=False,
    )
    db.commit()
    return int(updated or 0)
