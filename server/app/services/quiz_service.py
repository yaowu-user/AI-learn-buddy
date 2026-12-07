from __future__ import annotations

import time

from app.ai.retrieval.input import classify_input, resolve_locale
from app.core.errors import bad_request, conflict, not_found
from app.schemas.api import CreateSessionRequest
from app.services import persistence
from app.services.grading import is_correct, normalize_selected
from app.store.session_store import Session, get_store, topic_key

VISIBLE_QUESTION_STATUSES = {
    "ready",
    "answering",
    "submitted",
    "reporting",
    "done",
    "report_failed",
}

_STAGE_KEYS = ["resolving", "retrieving", "generating", "verifying"]
_LEGACY_STAGE_INDEX = {"searching": 1}
_STAGE_INDEX = {key: index for index, key in enumerate(_STAGE_KEYS)}


def _stage_index(stage: str | None) -> int:
    if not stage:
        return 0
    if stage in _STAGE_INDEX:
        return _STAGE_INDEX[stage]
    return _LEGACY_STAGE_INDEX.get(stage, 0)


def build_stages(session: Session) -> list[dict]:
    """给前端返回各阶段状态；旧会话缺少 stage 时按 status 推导。"""
    if session.status in {"ready", "answering", "submitted", "reporting", "done", "report_failed"}:
        current = len(_STAGE_KEYS)
    elif session.status == "unverifiable":
        current = _stage_index(session.stage) if session.stage else 3
    elif session.status == "failed":
        current = _stage_index(session.stage)
    else:
        current = _stage_index(session.stage or "resolving")

    retrieving_label = (
        "读取网页" if session.input_type == "url" else "检索资料"
    )
    labels = {
        "resolving": "解析主题",
        "retrieving": retrieving_label,
        "generating": "命题",
        "verifying": "核对来源",
    }

    stages: list[dict] = []
    for index, key in enumerate(_STAGE_KEYS):
        if index < current:
            state = "done"
        elif index == current:
            state = "now"
        else:
            state = "pending"
        stages.append({"key": key, "label": labels[key], "state": state})
    return stages


def find_reusable(
    client_id: str,
    topic: str,
    *,
    question_count: int | None = None,
    difficulty: str | None = None,
    question_types: list[str] | None = None,
    source: str | None = None,
) -> Session | None:
    session = get_store().find_recent(client_id, topic_key(topic), within_seconds=60)
    if session is None:
        return None
    if session.status == "unverifiable":
        return None
    if question_count is not None and session.question_count != question_count:
        return None
    if difficulty is not None and session.difficulty != difficulty:
        return None
    if source is not None and session.source_mode != source:
        return None
    if question_types is not None and sorted(set(question_types)) != sorted(
        set(session.question_types)
    ):
        return None
    return session


def create_session(
    client_id: str,
    payload: CreateSessionRequest,
    *,
    force_mock: bool = False,
    practice: bool = False,
    practice_points: list[str] | None = None,
    accept_language: str | None = None,
    client_locale: str | None = None,
) -> Session:
    info = classify_input(payload.topic)
    locale = resolve_locale(accept_language, client_locale)
    if payload.source == "kb":
        user_id = persistence.ensure_user_id(client_id)
        if user_id is None:
            raise bad_request("用户数据暂时不可用，请稍后再试")
        from app.db.base import session_scope
        from app.services import knowledge_service

        with session_scope() as db:
            ready = knowledge_service.count_ready_documents(db, user_id)
        if ready == 0:
            raise bad_request("知识库还没有可用文档，请先上传并等待解析完成")
    session = get_store().create(
        client_id=client_id,
        topic=payload.topic,
        difficulty=payload.difficulty,
        question_count=payload.question_count,
        question_types=payload.question_types,
        force_mock=force_mock,
        input_type=info.input_type,
        source_url=info.source_url,
        locale=locale.code,
        source_mode=payload.source,
    )
    session.practice = practice
    session.practice_points = list(practice_points or [])
    persistence.sync_record(session)
    return session


def get_owned(session_id: str, client_id: str) -> Session:
    session = get_store().get(session_id)
    if session is None or session.client_id != client_id:
        raise not_found()
    return session


def session_view(session: Session) -> dict:
    questions = None
    if session.status in VISIBLE_QUESTION_STATUSES:
        questions = [dict(question) for question in session.questions]
    return {
        "session_id": session.id,
        "status": session.status,
        "topic": session.topic,
        "title": session.title,
        "progress": {
            "done": session.progress_done,
            "total": session.progress_total,
        },
        "questions": questions,
        "error_message": session.error_message,
        "stage": session.stage or None,
        "stages": build_stages(session),
        "topic_resolution": session.topic_resolution,
        "as_of": session.as_of,
        "freshness": session.freshness,
        "dropped_count": session.dropped_count,
        "error": session.error,
        "ungrounded": session.ungrounded,
        "input_type": session.input_type,
        "source_url": session.source_url,
        "source_mode": session.source_mode,
        "knowledge_used": session.knowledge_used,
        "locale": session.locale,
        "retrieval_plan": session.retrieval_plan,
        "tool_trace": session.tool_trace[-8:],
    }


def confirm_session(session: Session, *, choice: str, topic: str | None, domain: str | None) -> None:
    if session.status != "need_confirm":
        raise conflict("当前会话不在待确认状态")
    store = get_store()
    with store.lock:
        if choice == "confirm":
            resolution = session.topic_resolution or {}
            session.confirmed_topic = resolution.get("canonical_topic") or session.topic
            session.confirmed_domain = domain or resolution.get("domain") or ""
        else:
            new_topic = (topic or "").strip()
            info = classify_input(new_topic)
            session.topic = new_topic
            session.input_type = info.input_type
            session.source_url = info.source_url
            session.confirmed_topic = None
            session.confirmed_domain = domain or None
            session.topic_resolution = None
            session.evidence = []
            session.as_of = None
            session.freshness = None
            session.dropped_count = 0
            session.retrieval_plan = None
            session.tool_trace = []
        session.status = "queued"
        session.stage = "resolving"
        session.error = None
        session.error_message = None
        session.updated_at = time.time()
    persistence.sync_record(session)


def record_answers(session: Session, answers: list[dict]) -> int:
    if session.status not in {"ready", "answering"}:
        raise conflict("当前状态不允许作答")

    question_map = {question["id"]: question for question in session.questions}
    store = get_store()
    with store.lock:
        for item in answers:
            question = question_map.get(item["question_id"])
            if question is None:
                raise bad_request(f"题目不存在：{item['question_id']}")
            selected = normalize_selected(question.get("type", "single"), item.get("selected"))
            if selected is None:
                raise bad_request("答案格式不正确")
            session.answers[question["id"]] = {
                "selected": selected,
                "is_correct": is_correct(question, selected),
                "time_spent_ms": int(item.get("time_spent_ms") or 0),
            }
        if session.status == "ready":
            session.status = "answering"
        session.updated_at = time.time()
    persistence.sync_record(session)
    return len(answers)


def ensure_submittable(session: Session) -> None:
    if session.status not in {"ready", "answering"}:
        raise conflict("当前状态不允许提交")
    if len(session.answers) < len(session.questions):
        raise conflict("还有题目未作答")


def mark_submitted(session: Session) -> None:
    store = get_store()
    with store.lock:
        session.status = "submitted"
        session.report_status = "generating"
        session.updated_at = time.time()
    persistence.sync_record(session)


def report_view(session: Session) -> dict:
    if session.report_status == "ready" and session.report is not None:
        return {
            "status": "ready",
            "report": session.report,
            "share_id": session.share_id,
            "topic": session.topic,
            "as_of": session.as_of,
            "freshness": session.freshness,
        }
    if session.report_status == "failed":
        return {
            "status": "failed",
            "local_stats": session.local_stats,
            "share_id": None,
            "topic": session.topic,
            "as_of": session.as_of,
            "freshness": session.freshness,
        }
    if session.status not in {"submitted", "reporting"} and session.report_status is None:
        raise conflict("尚未提交答卷")
    return {"status": "generating", "topic": session.topic}
