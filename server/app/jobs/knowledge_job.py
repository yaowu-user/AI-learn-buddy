from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from app.ai import vector_store
from app.ai.embeddings import Embedder, current_embedding_info
from app.ai.knowledge_ingest import load_and_split
from app.core.logging import log_event
from app.db.base import session_scope
from app.db.models import KnowledgeDocument
from app.services import knowledge_service

logger = logging.getLogger("app.knowledge")


async def run_knowledge_job(doc_id: str) -> None:
    """解析 → 切分 → 向量化 → 写入 Chroma，全程异步线程中执行重活。"""
    with session_scope() as db:
        doc = db.get(KnowledgeDocument, doc_id)
        if doc is None:
            return
        doc.status = knowledge_service.STATUS_PROCESSING
        doc.error_message = ""
        db.commit()
        user_id = doc.user_id
        path = Path(doc.stored_path)
        filename = doc.filename

    info = current_embedding_info()
    try:
        chunks = await asyncio.to_thread(load_and_split, path, filename)
        embedder = Embedder(info)
        embeddings = await asyncio.to_thread(embedder.embed_documents, chunks)
        await asyncio.to_thread(
            vector_store.add_chunks,
            user_id,
            doc_id,
            filename,
            chunks,
            embeddings,
            info,
        )
        with session_scope() as db:
            doc = db.get(KnowledgeDocument, doc_id)
            if doc is not None:
                knowledge_service.mark_ready(db, doc, chunks=chunks, info=info)
        log_event(
            "knowledge_ingested",
            doc_id=doc_id,
            user_id=user_id,
            chunk_count=len(chunks),
            embedding_mode=info.mode,
        )
    except Exception as exc:  # noqa: BLE001 - 入库失败必须记录到文档状态
        message = str(exc)[:300] or "文档解析失败"
        try:
            with session_scope() as db:
                doc = db.get(KnowledgeDocument, doc_id)
                if doc is not None:
                    knowledge_service.mark_failed(db, doc, message)
        except Exception:  # noqa: BLE001
            logger.exception("knowledge_mark_failed_error doc_id=%s", doc_id)
        log_event(
            "knowledge_ingest_failed",
            doc_id=doc_id,
            user_id=user_id,
            error=message,
        )
