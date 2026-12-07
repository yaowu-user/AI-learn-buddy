from __future__ import annotations

import asyncio

import pytest

from app.ai import vector_store
from app.ai.embeddings import EmbeddingInfo, hash_embed_text, hash_embed_texts
from app.ai.evidence import build_evidence_pack
from app.ai.retrieval.agent import run_research
from app.ai.retrieval.input import resolve_locale
from app.ai.retrieval.knowledge import KnowledgeEmptyError, search_knowledge
from app.core.config import settings

TEXTS = [
    "退款申请提交后，财务需要在两个工作日内完成审核。",
    "客服必须在三十秒内响应客户，并记录问题分类。",
]

INFO = EmbeddingInfo(mode="hash", model="hash-local", dim=settings.embedding_dim)


def _seed(user_id: str = "user-kb") -> list[list[float]]:
    embeddings = hash_embed_texts(TEXTS, INFO.dim)
    vector_store.add_chunks(
        user_id, "doc-refund", "客服手册.txt", TEXTS, embeddings, INFO
    )
    return embeddings


def _run(**kwargs):
    return asyncio.run(
        run_research(
            topic=kwargs.pop("topic", "退款审核流程"),
            domain=kwargs.pop("domain", "客服知识"),
            input_type="keyword",
            source_url=None,
            locale=resolve_locale(client_locale=None),
            **kwargs,
        )
    )


def test_search_knowledge_returns_kb_sources() -> None:
    _seed()

    results = asyncio.run(search_knowledge("user-kb", "退款多久能审核", top_k=2))

    assert results
    assert results[0].source_type == "knowledge"
    assert results[0].url.startswith("kb://doc-refund/")
    assert results[0].site_name == "私有知识库"
    assert "退款" in results[0].content


def test_search_knowledge_empty_collection() -> None:
    assert asyncio.run(search_knowledge("user-none", "退款", top_k=2)) == []


def test_evidence_pack_preserves_knowledge_type() -> None:
    _seed()
    results = asyncio.run(search_knowledge("user-kb", "退款审核", top_k=1))

    pack = build_evidence_pack(results, query="退款审核")

    assert pack.items
    assert pack.items[0].source_type == "knowledge"
    assert "知识库片段" in pack.to_text()


def test_run_research_kb_mode_uses_only_knowledge() -> None:
    _seed()

    outcome = _run(force_mock=True, knowledge_user_id="user-kb", source_mode="kb")

    assert outcome.provider == "knowledge"
    assert outcome.knowledge_used is True
    assert outcome.evidence.items
    assert all(
        item.source_type == "knowledge" for item in outcome.evidence.items
    )
    assert any(trace["tool"] == "knowledge_search" for trace in outcome.tool_trace)


def test_run_research_kb_mode_without_docs_raises() -> None:
    with pytest.raises(KnowledgeEmptyError):
        _run(force_mock=True, knowledge_user_id="user-empty", source_mode="kb")


def test_run_research_auto_prefers_knowledge() -> None:
    _seed()

    outcome = _run(force_mock=True, knowledge_user_id="user-kb", source_mode="auto")

    assert outcome.knowledge_used is True
    assert all(
        item.source_type == "knowledge" for item in outcome.evidence.items
    )


def test_run_research_auto_falls_back_to_web_without_docs() -> None:
    outcome = _run(
        topic="TCP 三次握手",
        force_mock=True,
        knowledge_user_id="user-empty",
        source_mode="auto",
    )

    assert outcome.knowledge_used is False
    assert outcome.evidence.items
    assert all(
        item.source_type != "knowledge" for item in outcome.evidence.items
    )


def test_run_research_web_mode_ignores_knowledge() -> None:
    _seed()

    outcome = _run(force_mock=True, knowledge_user_id="user-kb", source_mode="web")

    assert outcome.knowledge_used is False
    assert outcome.evidence.items
