from __future__ import annotations

import logging

from sqlalchemy import select

from app.db.base import session_scope
from app.db.models import MistakeItem, QuizRecord
from app.services import user_service
from app.store.session_store import Session

logger = logging.getLogger("app.persistence")


def ensure_user_id(client_id: str) -> str | None:
    """把客户端身份解析为用户 id；数据库异常不应阻断主链路。"""
    try:
        with session_scope() as db:
            user = user_service.get_or_create_by_client(db, client_id)
            return user.id
    except Exception:  # noqa: BLE001
        logger.exception("ensure_user_failed client_id=%s", client_id)
        return None


def sync_record(session: Session) -> None:
    """把内存会话快照写穿到 quiz_record；失败只记日志。"""
    try:
        with session_scope() as db:
            user = user_service.get_or_create_by_client(db, session.client_id)
            record = db.get(QuizRecord, session.id)
            if record is None:
                record = QuizRecord(id=session.id, user_id=user.id)
                db.add(record)
            record.user_id = user.id
            record.client_id = session.client_id
            record.topic = session.topic
            record.title = session.title or ""
            record.difficulty = session.difficulty
            record.question_count = session.question_count
            record.status = session.status
            record.questions = session.questions or None
            record.answers = session.answers or None
            record.report = session.report
            record.local_stats = session.local_stats
            record.share_id = session.share_id
            if session.report:
                record.score = session.report.get("score")
                record.level = session.report.get("level")
                accuracy = session.report.get("accuracy")
                record.accuracy = float(accuracy) if accuracy is not None else None
                record.correct_count = _report_correct(session.report)
            elif session.local_stats:
                record.score = session.local_stats.get("score")
                record.level = session.local_stats.get("level")
                accuracy = session.local_stats.get("accuracy")
                record.accuracy = float(accuracy) if accuracy is not None else None
                record.correct_count = int(session.local_stats.get("correct") or 0)
            db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("sync_record_failed session_id=%s", session.id)


def sync_mistakes(session: Session, stats: dict) -> None:
    """报告生成后把错题沉淀到错题本，按 (user_id, question_id) 去重。"""
    try:
        with session_scope() as db:
            user = user_service.get_or_create_by_client(db, session.client_id)
            question_map = {q.get("id"): q for q in session.questions}
            for mistake in stats.get("mistakes", []):
                question_id = mistake.get("question_id")
                if not question_id:
                    continue
                question = question_map.get(question_id, {})
                item = db.scalar(
                    select(MistakeItem).where(
                        MistakeItem.user_id == user.id,
                        MistakeItem.question_id == question_id,
                    )
                )
                if item is None:
                    item = MistakeItem(
                        user_id=user.id,
                        record_id=session.id,
                        question_id=question_id,
                    )
                    db.add(item)
                item.record_id = session.id
                item.seq = int(mistake.get("seq") or 0)
                item.stem = mistake.get("stem") or question.get("stem", "")
                item.options = question.get("options")
                item.answer = question.get("answer")
                item.explanation = mistake.get("explanation") or question.get("explanation", "")
                item.knowledge_point = mistake.get("knowledge_point") or "未分类"
                item.your_answer = str(mistake.get("your_answer") or "")
            db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("sync_mistakes_failed session_id=%s", session.id)


def get_shared_record(share_id: str) -> QuizRecord | None:
    try:
        with session_scope() as db:
            return db.scalar(select(QuizRecord).where(QuizRecord.share_id == share_id))
    except Exception:  # noqa: BLE001
        logger.exception("get_shared_record_failed share_id=%s", share_id)
        return None


def mark_practice_mastery(session: Session, knowledge_points: list[str]) -> None:
    """错题重练后，按知识点联动手动掌握状态；失败不影响主流程。"""
    try:
        with session_scope() as db:
            user = user_service.get_or_create_by_client(db, session.client_id)
            user_service.mark_mastered_by_points(db, user.id, knowledge_points)
    except Exception:  # noqa: BLE001
        logger.exception("mark_practice_mastery_failed session_id=%s", session.id)


def _report_correct(report: dict) -> int:
    points = report.get("knowledge_points") or []
    return sum(int(point.get("correct") or 0) for point in points)
