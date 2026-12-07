from __future__ import annotations

import math

import pytest

from app.ai import embeddings
from app.ai.embeddings import (
    EmbeddingError,
    current_embedding_info,
    get_embedder,
    hash_embed_text,
    hash_embed_texts,
)
from app.core.config import settings


def _cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right))


def test_hash_embedding_is_deterministic_and_normalized() -> None:
    first = hash_embed_text("TCP 三次握手的过程", dim=64)
    second = hash_embed_text("TCP 三次握手的过程", dim=64)

    assert first == second
    assert len(first) == 64
    assert math.isclose(sum(value * value for value in first), 1.0, rel_tol=1e-6)


def test_hash_embedding_ranks_related_text_higher() -> None:
    query = hash_embed_text("TCP 三次握手", dim=256)
    related = hash_embed_text("TCP 建立连接需要三次握手，客户端发送 SYN", dim=256)
    unrelated = hash_embed_text("光合作用把光能转化为化学能", dim=256)

    assert _cosine(query, related) > _cosine(query, unrelated)


def test_hash_embed_texts_returns_one_vector_per_text() -> None:
    vectors = hash_embed_texts(["第一段", "第二段", ""], dim=32)

    assert len(vectors) == 3
    assert all(len(vector) == 32 for vector in vectors)


def test_current_mode_falls_back_to_hash_without_dashscope_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "dashscope_api_key", "")

    info = current_embedding_info()

    assert info.mode == "hash"
    assert info.model == "hash-local"
    assert info.dim == settings.embedding_dim


def test_current_mode_uses_dashscope_when_key_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "dashscope_api_key", "sk-test")

    info = current_embedding_info()

    assert info.mode == "dashscope"
    assert info.model == settings.embedding_model


class _FakeEmbeddings:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        inputs = kwargs["input"]
        if isinstance(inputs, str):
            inputs = [inputs]
        return type(
            "Response",
            (),
            {
                "data": [
                    type("Item", (), {"embedding": [float(index + 1)] * kwargs.get("dimensions", 8)})()
                    for index, _ in enumerate(inputs)
                ]
            },
        )()


class _FakeClient:
    def __init__(self) -> None:
        self.embeddings = _FakeEmbeddings()


def test_dashscope_embedder_uses_openai_compatible_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "dashscope_api_key", "sk-test")
    monkeypatch.setattr(settings, "embedding_dim", 8)
    fake = _FakeClient()
    monkeypatch.setattr(embeddings, "_create_dashscope_client", lambda: fake)

    embedder = get_embedder()
    vectors = embedder.embed_documents(["第一段", "第二段"])

    assert len(vectors) == 2
    assert len(vectors[0]) == 8
    assert fake.embeddings.calls
    call = fake.embeddings.calls[0]
    assert call["model"] == settings.embedding_model
    assert call["dimensions"] == 8
    assert call["input"] == ["第一段", "第二段"]


def test_dashscope_embedder_batches_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "dashscope_api_key", "sk-test")
    monkeypatch.setattr(settings, "embedding_dim", 4)
    fake = _FakeClient()
    monkeypatch.setattr(embeddings, "_create_dashscope_client", lambda: fake)

    embedder = get_embedder()
    vectors = embedder.embed_documents([f"文本 {index}" for index in range(23)])

    assert len(vectors) == 23
    assert len(fake.embeddings.calls) == 3


def test_dashscope_error_is_wrapped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "dashscope_api_key", "sk-test")

    class _Broken:
        def create(self, **kwargs):
            raise RuntimeError("network down")

    class _BrokenClient:
        embeddings = _Broken()

    monkeypatch.setattr(
        embeddings, "_create_dashscope_client", lambda: _BrokenClient()
    )
    embedder = get_embedder()

    with pytest.raises(EmbeddingError):
        embedder.embed_query("测试")
