from __future__ import annotations

import re
import threading
from dataclasses import dataclass

from app.ai.embeddings import EmbeddingInfo
from app.core.config import settings


class VectorStoreError(Exception):
    """向量库操作失败。"""


class EmbeddingMismatchError(VectorStoreError):
    """向量库的 Embedding 模式 / 维度与当前配置不一致。"""


@dataclass(frozen=True)
class KnowledgeHit:
    doc_id: str
    doc_name: str
    chunk_index: int
    text: str
    distance: float


_lock = threading.RLock()
_client = None
_client_path: str | None = None


def reset_client() -> None:
    """测试或切换存储目录时重置单例。"""
    global _client, _client_path
    with _lock:
        _client = None
        _client_path = None


def _get_client():
    global _client, _client_path
    with _lock:
        path = settings.chroma_path
        target = str(path)
        if _client is None or _client_path != target:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            path.mkdir(parents=True, exist_ok=True)
            _client = chromadb.PersistentClient(
                path=target,
                settings=ChromaSettings(anonymized_telemetry=False),
            )
            _client_path = target
        return _client


def collection_name(user_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", user_id or "anonymous")[:48]
    return f"kb_{safe or 'anonymous'}"


def _get_collection(user_id: str, info: EmbeddingInfo):
    client = _get_client()
    metadata = {
        "user_id": user_id,
        "embedding_mode": info.mode,
        "embedding_model": info.model,
        "embedding_dim": info.dim,
    }
    with _lock:
        try:
            collection = client.get_or_create_collection(
                name=collection_name(user_id),
                metadata=metadata,
            )
        except Exception as exc:  # noqa: BLE001
            raise VectorStoreError(f"打开向量库失败：{str(exc)[:160]}") from exc

        existing = collection.metadata or {}
        existing_mode = existing.get("embedding_mode")
        existing_dim = existing.get("embedding_dim")
        if existing_mode and existing_mode != info.mode:
            raise EmbeddingMismatchError(
                "该知识库使用 "
                f"{existing_mode} 模式构建，当前配置为 {info.mode} 模式；"
                "请清空知识库后重新上传，或恢复原来的 Embedding 配置"
            )
        if existing_dim is not None and int(existing_dim) != info.dim:
            raise EmbeddingMismatchError(
                f"该知识库的向量维度为 {existing_dim}，当前配置为 {info.dim}；"
                "请清空知识库后重新上传，或恢复原来的 Embedding 配置"
            )
        return collection


def add_chunks(
    user_id: str,
    doc_id: str,
    doc_name: str,
    chunks: list[str],
    embeddings: list[list[float]],
    info: EmbeddingInfo,
) -> None:
    if not chunks:
        return
    if len(chunks) != len(embeddings):
        raise VectorStoreError("文本分块数量与向量数量不一致")
    collection = _get_collection(user_id, info)
    ids = [f"{doc_id}:{index}" for index in range(len(chunks))]
    metadatas = [
        {
            "doc_id": doc_id,
            "doc_name": doc_name,
            "chunk_index": index,
            "user_id": user_id,
        }
        for index in range(len(chunks))
    ]
    with _lock:
        try:
            collection.delete(where={"doc_id": doc_id})
            collection.add(
                ids=ids,
                embeddings=[list(vector) for vector in embeddings],
                documents=chunks,
                metadatas=metadatas,
            )
        except Exception as exc:  # noqa: BLE001
            raise VectorStoreError(f"写入向量库失败：{str(exc)[:160]}") from exc


def delete_document(user_id: str, doc_id: str) -> None:
    """删除文档向量；删除不需要 Embedding，因此不受当前向量模式影响。"""
    client = _get_client()
    with _lock:
        try:
            collection = client.get_collection(
                name=collection_name(user_id)
            )
        except Exception:  # noqa: BLE001 - collection 不存在时直接视为已清理
            return
        try:
            collection.delete(where={"doc_id": doc_id})
            # 清空最后一篇文档后移除 collection，避免旧的 Embedding 模式
            # 元数据残留，导致切换向量模型后永远无法重新入库
            if collection.count() == 0:
                client.delete_collection(name=collection_name(user_id))
        except Exception as exc:  # noqa: BLE001
            raise VectorStoreError(f"删除向量失败：{str(exc)[:160]}") from exc


def query_chunks(
    user_id: str,
    query_embedding: list[float],
    *,
    top_k: int,
    info: EmbeddingInfo,
) -> list[KnowledgeHit]:
    collection = _get_collection(user_id, info)
    with _lock:
        try:
            total = collection.count()
            if total <= 0:
                return []
            result = collection.query(
                query_embeddings=[list(query_embedding)],
                n_results=max(1, min(int(top_k), total)),
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:  # noqa: BLE001
            raise VectorStoreError(f"查询向量库失败：{str(exc)[:160]}") from exc

    documents = (result.get("documents") or [[]])[0] or []
    metadatas = (result.get("metadatas") or [[]])[0] or []
    distances = (result.get("distances") or [[]])[0] or []
    hits: list[KnowledgeHit] = []
    for text, metadata, distance in zip(documents, metadatas, distances):
        if not text or not metadata:
            continue
        hits.append(
            KnowledgeHit(
                doc_id=str(metadata.get("doc_id") or ""),
                doc_name=str(metadata.get("doc_name") or "私有文档"),
                chunk_index=int(metadata.get("chunk_index") or 0),
                text=str(text),
                distance=float(distance or 0.0),
            )
        )
    return hits
