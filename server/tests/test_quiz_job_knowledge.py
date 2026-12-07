from __future__ import annotations

import asyncio

import pytest

from app.core.config import settings
from app.db.base import session_scope
from app.jobs.knowledge_job import run_knowledge_job
from app.jobs.quiz_job import run_quiz_job
from app.services import knowledge_service, persistence
from app.store.session_store import get_store

TEXT = (
    "客服知识库：退款申请提交后，财务需要在两个工作日内完成审核。\n\n"
    "客服必须在三十秒内响应客户，并记录问题分类和订单号。\n\n"
    "禁止把客户的手机号、地址等敏感信息发送到外部群聊。"
)


@pytest.fixture(autouse=True)
def _no_persistence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.jobs.quiz_job.persistence.sync_record", lambda session: None
    )


def _seed_ready_document(client_id: str) -> str:
    user_id = persistence.ensure_user_id(client_id)
    assert user_id
    with session_scope() as db:
        doc = knowledge_service.create_document(
            db, user_id, "客服手册.txt", TEXT.encode("utf-8")
        )
        doc_id = doc.id
    asyncio.run(run_knowledge_job(doc_id))
    return user_id


def _create_session(client_id: str, source_mode: str):
    return get_store().create(
        client_id=client_id,
        topic="退款审核流程",
        difficulty="normal",
        question_count=8,
        source_mode=source_mode,
    )


def test_kb_session_generates_quiz_from_private_documents() -> None:
    _seed_ready_document("client-kb-quiz")
    session = _create_session("client-kb-quiz", "kb")

    asyncio.run(run_quiz_job(session.id))

    assert session.status == "ready"
    assert session.knowledge_used is True
    assert session.evidence
    assert all(item["source_type"] == "knowledge" for item in session.evidence)
    assert session.questions
    assert all(question.get("sources") for question in session.questions)
    assert any(
        source.get("source_type") == "knowledge"
        for question in session.questions
        for source in question.get("sources") or []
    )


def test_kb_session_without_documents_fails_clearly() -> None:
    session = _create_session("client-kb-quiz-empty", "kb")

    asyncio.run(run_quiz_job(session.id))

    assert session.status == "failed"
    assert session.error["code"] == "knowledge_empty"
    assert session.error["suggestions"]


def test_auto_session_uses_knowledge_when_available() -> None:
    _seed_ready_document("client-kb-quiz-auto")
    session = _create_session("client-kb-quiz-auto", "auto")

    asyncio.run(run_quiz_job(session.id))

    assert session.status == "ready"
    assert session.knowledge_used is True


def test_web_session_ignores_knowledge() -> None:
    _seed_ready_document("client-kb-quiz-web")
    session = _create_session("client-kb-quiz-web", "web")

    asyncio.run(run_quiz_job(session.id))

    assert session.status == "ready"
    assert session.knowledge_used is False


def test_kb_session_works_when_search_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "search_enabled", False)
    _seed_ready_document("client-kb-quiz-off")
    session = _create_session("client-kb-quiz-off", "kb")

    asyncio.run(run_quiz_job(session.id))

    assert session.status == "ready"
    assert session.knowledge_used is True
