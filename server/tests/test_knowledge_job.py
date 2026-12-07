from __future__ import annotations

import asyncio

import pytest

from app.ai import vector_store
from app.ai.embeddings import hash_embed_text
from app.db.base import session_scope
from app.db.models import KnowledgeDocument
from app.jobs.knowledge_job import run_knowledge_job
from app.services import knowledge_service, persistence

TEXT = (
    "内部培训资料：新员工第一周必须完成安全培训，并通过在线考试。\n\n"
    "考试内容包括账号安全、数据分级与客户隐私保护。\n\n"
    "未通过考试的员工需要在两周内完成补考。"
)


def _create_doc() -> str:
    user_id = persistence.ensure_user_id("client-kb-job")
    assert user_id
    with session_scope() as db:
        doc = knowledge_service.create_document(
            db, user_id, "内部培训.md", TEXT.encode("utf-8")
        )
        return doc.id


def _get_doc(doc_id: str) -> KnowledgeDocument:
    with session_scope() as db:
        doc = db.get(KnowledgeDocument, doc_id)
        assert doc is not None
        db.expunge(doc)
        return doc


def test_job_marks_document_ready_and_writes_vectors() -> None:
    doc_id = _create_doc()

    asyncio.run(run_knowledge_job(doc_id))

    doc = _get_doc(doc_id)
    assert doc.status == "ready"
    assert doc.chunk_count >= 1
    assert doc.char_count > 0
    assert doc.embedding_mode == "hash"

    hits = vector_store.query_chunks(
        doc.user_id,
        hash_embed_text("安全培训考试"),
        top_k=3,
        info=__import__(
            "app.ai.embeddings", fromlist=["EmbeddingInfo"]
        ).EmbeddingInfo(mode="hash", model="hash-local", dim=1024),
    )
    assert hits
    assert any("安全培训" in hit.text for hit in hits)


def test_job_marks_document_failed_on_parse_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.jobs.knowledge_job as knowledge_job
    from app.ai.knowledge_ingest import KnowledgeParseError

    monkeypatch.setattr(
        knowledge_job,
        "load_and_split",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            KnowledgeParseError("解析失败示例")
        ),
    )
    doc_id = _create_doc()

    asyncio.run(run_knowledge_job(doc_id))

    doc = _get_doc(doc_id)
    assert doc.status == "failed"
    assert "解析失败示例" in doc.error_message
    assert doc.chunk_count == 0
