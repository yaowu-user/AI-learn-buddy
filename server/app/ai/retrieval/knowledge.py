from __future__ import annotations

import asyncio

from app.ai import vector_store
from app.ai.embeddings import Embedder, EmbeddingError, current_embedding_info
from app.ai.search import SearchResult
from app.core.config import settings


class KnowledgeSearchError(Exception):
    """知识库检索失败（向量化或向量库异常）。"""


class KnowledgeEmptyError(KnowledgeSearchError):
    """知识库没有可用文档或没有相关内容。"""

    def __init__(self, reason: str, suggestions: list[str] | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.suggestions = list(
            suggestions
            or [
                "先上传与该主题相关的文档",
                "等待文档解析完成后再试",
                "换一种更具体的说法",
            ]
        )


def _to_search_result(hit: vector_store.KnowledgeHit) -> SearchResult:
    # kb:// 仅作为证据唯一标识，不会被当作网页打开
    return SearchResult(
        title=f"{hit.doc_name} · 片段{hit.chunk_index + 1}",
        url=f"kb://{hit.doc_id}/{hit.chunk_index}",
        summary=hit.text[:400],
        snippet=hit.text[:200],
        site_name="私有知识库",
        date_published=None,
        content=hit.text,
        source_type="knowledge",
    )


async def search_knowledge(
    user_id: str, query: str, *, top_k: int | None = None
) -> list[SearchResult]:
    info = current_embedding_info()
    embedder = Embedder(info)
    try:
        embedding = await asyncio.to_thread(embedder.embed_query, query)
        hits = await asyncio.to_thread(
            vector_store.query_chunks,
            user_id,
            embedding,
            top_k=top_k or settings.knowledge_top_k,
            info=info,
        )
    except (EmbeddingError, vector_store.VectorStoreError) as exc:
        raise KnowledgeSearchError(str(exc)) from exc
    return [_to_search_result(hit) for hit in hits]
