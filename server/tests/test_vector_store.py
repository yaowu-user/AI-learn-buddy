from __future__ import annotations

from pathlib import Path

import pytest

from app.ai import vector_store
from app.ai.embeddings import EmbeddingInfo, hash_embed_text
from app.core.config import settings


@pytest.fixture(autouse=True)
def _isolated_chroma(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "chroma_dir", str(tmp_path / "chroma"))
    monkeypatch.setattr(settings, "embedding_dim", 64)
    vector_store.reset_client()
    yield
    vector_store.reset_client()


def _info(dim: int = 64, mode: str = "hash") -> EmbeddingInfo:
    return EmbeddingInfo(mode=mode, model="hash-local", dim=dim)


def _embed(text: str, dim: int = 64) -> list[float]:
    return hash_embed_text(text, dim=dim)


def test_add_and_query_returns_matching_chunk() -> None:
    info = _info()
    texts = [
        "退款申请需要财务在两个工作日内审核完成。",
        "新员工入职第一周必须完成安全培训考试。",
    ]
    vector_store.add_chunks(
        "user-a",
        "doc-1",
        "客服手册.txt",
        texts,
        [_embed(text) for text in texts],
        info,
    )

    hits = vector_store.query_chunks(
        "user-a", _embed("退款多久能审核完成"), top_k=2, info=info
    )

    assert hits
    assert hits[0].doc_id == "doc-1"
    assert hits[0].doc_name == "客服手册.txt"
    assert "退款" in hits[0].text


def test_user_collections_are_isolated() -> None:
    info = _info()
    vector_store.add_chunks(
        "user-a", "doc-1", "a.txt", ["只有 A 用户能看到的资料"], [_embed("只有 A 用户能看到的资料")], info
    )

    assert vector_store.query_chunks("user-b", _embed("资料"), top_k=3, info=info) == []


def test_delete_document_removes_vectors() -> None:
    info = _info()
    vector_store.add_chunks(
        "user-a", "doc-1", "a.txt", ["退款流程说明"], [_embed("退款流程说明")], info
    )

    vector_store.delete_document("user-a", "doc-1")

    assert vector_store.query_chunks("user-a", _embed("退款流程说明"), top_k=3, info=info) == []


def test_readding_same_document_replaces_old_chunks() -> None:
    info = _info()
    vector_store.add_chunks(
        "user-a", "doc-1", "a.txt", ["旧内容：退款三天"], [_embed("旧内容：退款三天")], info
    )
    vector_store.add_chunks(
        "user-a", "doc-1", "a.txt", ["新内容：退款一天"], [_embed("新内容：退款一天")], info
    )

    hits = vector_store.query_chunks("user-a", _embed("退款"), top_k=10, info=info)

    assert len(hits) == 1
    assert "新内容" in hits[0].text


def test_embedding_dimension_mismatch_raises_clear_error() -> None:
    first = _info(dim=64)
    vector_store.add_chunks(
        "user-a", "doc-1", "a.txt", ["内容"], [_embed("内容", 64)], first
    )

    with pytest.raises(vector_store.EmbeddingMismatchError) as excinfo:
        vector_store.query_chunks(
            "user-a", _embed("内容", 32), top_k=1, info=_info(dim=32)
        )

    assert "向量" in str(excinfo.value)


def test_embedding_mode_mismatch_raises_clear_error() -> None:
    vector_store.add_chunks(
        "user-a", "doc-1", "a.txt", ["内容"], [_embed("内容")], _info(mode="hash")
    )

    with pytest.raises(vector_store.EmbeddingMismatchError):
        vector_store.query_chunks(
            "user-a",
            _embed("内容"),
            top_k=1,
            info=EmbeddingInfo(mode="dashscope", model="text-embedding-v4", dim=64),
        )


def test_deleting_last_document_allows_switching_embedding_mode() -> None:
    old_info = _info(mode="hash")
    vector_store.add_chunks(
        "user-a", "doc-1", "a.txt", ["旧模式内容"], [_embed("旧模式内容")], old_info
    )

    vector_store.delete_document("user-a", "doc-1")

    new_info = EmbeddingInfo(
        mode="dashscope", model="text-embedding-v4", dim=64
    )
    vector_store.add_chunks(
        "user-a",
        "doc-2",
        "b.txt",
        ["新模式内容"],
        [_embed("新模式内容")],
        new_info,
    )
    hits = vector_store.query_chunks(
        "user-a", _embed("新模式内容"), top_k=1, info=new_info
    )

    assert hits and hits[0].doc_id == "doc-2"
