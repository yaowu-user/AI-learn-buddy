from __future__ import annotations

import logging
import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import vector_store
from app.ai.embeddings import EmbeddingInfo, current_embedding_info
from app.ai.knowledge_ingest import (
    SUPPORTED_EXTENSIONS,
    KnowledgeParseError,
    normalize_extension,
)
from app.core.config import settings
from app.core.errors import bad_request, conflict, not_found
from app.db.models import KnowledgeDocument

logger = logging.getLogger("app.knowledge")

STATUS_PROCESSING = "processing"
STATUS_READY = "ready"
STATUS_FAILED = "failed"


def _clean_filename(filename: str) -> str:
    name = Path((filename or "").replace("\\", "/")).name.strip()
    return (name or "未命名文档")[:255]


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() + "Z" if value is not None else None


def serialize_document(doc: KnowledgeDocument) -> dict:
    return {
        "id": doc.id,
        "filename": doc.filename,
        "file_type": doc.file_type,
        "size_bytes": doc.size_bytes,
        "status": doc.status,
        "chunk_count": doc.chunk_count,
        "char_count": doc.char_count,
        "embedding_mode": doc.embedding_mode,
        "embedding_model": doc.embedding_model,
        "error_message": doc.error_message,
        "created_at": _iso(doc.created_at),
        "updated_at": _iso(doc.updated_at),
    }


def create_document(
    db: Session, user_id: str, filename: str, raw: bytes
) -> KnowledgeDocument:
    cleaned = _clean_filename(filename)
    try:
        extension = normalize_extension(cleaned)
    except KnowledgeParseError as exc:
        raise bad_request(str(exc)) from exc

    if not raw:
        raise bad_request("文件内容为空")
    max_bytes = settings.knowledge_max_file_mb * 1024 * 1024
    if len(raw) > max_bytes:
        raise bad_request(
            f"单个文件不能超过 {settings.knowledge_max_file_mb} MB"
        )

    used = (
        db.scalar(
            select(func.count())
            .select_from(KnowledgeDocument)
            .where(KnowledgeDocument.user_id == user_id)
        )
        or 0
    )
    if used >= settings.knowledge_max_documents:
        raise bad_request(
            f"最多上传 {settings.knowledge_max_documents} 篇文档，请先删除旧文档"
        )

    doc_id = uuid.uuid4().hex
    root = settings.knowledge_path / user_id
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{doc_id}{extension}"
    try:
        path.write_bytes(raw)
    except OSError as exc:
        raise bad_request("文件保存失败，请重试") from exc

    doc = KnowledgeDocument(
        id=doc_id,
        user_id=user_id,
        filename=cleaned,
        stored_path=str(path),
        file_type=extension.lstrip("."),
        size_bytes=len(raw),
        status=STATUS_PROCESSING,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def list_documents(db: Session, user_id: str) -> dict:
    rows = list(
        db.scalars(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.user_id == user_id)
            .order_by(KnowledgeDocument.created_at.desc())
        )
    )
    info = current_embedding_info()
    return {
        "items": [serialize_document(doc) for doc in rows],
        "total": len(rows),
        "quota": {
            "used": len(rows),
            "limit": settings.knowledge_max_documents,
            "max_file_mb": settings.knowledge_max_file_mb,
        },
        "embedding": {
            "mode": info.mode,
            "model": info.model,
            "dim": info.dim,
        },
        "supported_extensions": sorted(
            extension.lstrip(".") for extension in SUPPORTED_EXTENSIONS
        ),
    }


def get_owned_document(
    db: Session, user_id: str, doc_id: str
) -> KnowledgeDocument:
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None or doc.user_id != user_id:
        raise not_found("知识库文档不存在")
    return doc


def count_ready_documents(db: Session, user_id: str) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(KnowledgeDocument)
            .where(
                KnowledgeDocument.user_id == user_id,
                KnowledgeDocument.status == STATUS_READY,
            )
        )
        or 0
    )


def retry_document(db: Session, doc: KnowledgeDocument) -> KnowledgeDocument:
    if doc.status == STATUS_PROCESSING:
        raise conflict("文档正在解析中，请稍候")
    if doc.status != STATUS_FAILED:
        raise conflict("只有解析失败的文档可以重试")
    doc.status = STATUS_PROCESSING
    doc.error_message = ""
    doc.chunk_count = 0
    doc.char_count = 0
    db.commit()
    db.refresh(doc)
    return doc


def delete_document(db: Session, doc: KnowledgeDocument) -> None:
    try:
        vector_store.delete_document(doc.user_id, doc.id)
    except vector_store.VectorStoreError:
        # 向量清理失败不应阻塞文档元数据删除，避免产生无法删除的脏数据
        logger.warning("knowledge_vector_delete_failed doc_id=%s", doc.id)

    try:
        Path(doc.stored_path).unlink()
    except (FileNotFoundError, OSError):
        pass

    db.delete(doc)
    db.commit()


def mark_ready(
    db: Session,
    doc: KnowledgeDocument,
    *,
    chunks: list[str],
    info: EmbeddingInfo,
) -> None:
    doc.status = STATUS_READY
    doc.chunk_count = len(chunks)
    doc.char_count = sum(len(chunk) for chunk in chunks)
    doc.embedding_mode = info.mode
    doc.embedding_model = info.model
    doc.error_message = ""
    db.commit()


def mark_failed(
    db: Session, doc: KnowledgeDocument, message: str
) -> None:
    doc.status = STATUS_FAILED
    doc.error_message = (message or "文档解析失败")[:300]
    db.commit()
