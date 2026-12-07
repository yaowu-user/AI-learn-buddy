from __future__ import annotations

import re
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import settings

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".md", ".txt"}
_MIN_CHUNK_CHARS = 10
_SEPARATORS = ["\n\n", "\n", "。", "！", "？", "；", ";", "，", ",", " ", ""]


class KnowledgeParseError(Exception):
    """文档无法解析或没有有效文本。"""


def normalize_extension(filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise KnowledgeParseError("仅支持 PDF / Word(.docx) / Markdown / TXT 文档")
    return suffix


def _decode_text(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def _pdf_pages(path: Path) -> list[str]:
    from langchain_community.document_loaders import PyPDFLoader

    return [document.page_content for document in PyPDFLoader(str(path)).load()]


def _docx_pages(path: Path) -> list[str]:
    from langchain_community.document_loaders import Docx2txtLoader

    return [document.page_content for document in Docx2txtLoader(str(path)).load()]


def _plain_pages(path: Path) -> list[str]:
    return [_decode_text(path.read_bytes())]


def load_pages(path: Path, filename: str) -> list[str]:
    extension = normalize_extension(filename)
    try:
        if extension == ".pdf":
            return _pdf_pages(path)
        if extension == ".docx":
            return _docx_pages(path)
        return _plain_pages(path)
    except KnowledgeParseError:
        raise
    except Exception as exc:  # noqa: BLE001 - 解析库异常统一转业务错误
        raise KnowledgeParseError(f"文档解析失败：{str(exc)[:160]}") from exc


def split_texts(
    pages: list[str],
    *,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[str]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size or settings.knowledge_chunk_size,
        chunk_overlap=chunk_overlap
        if chunk_overlap is not None
        else settings.knowledge_chunk_overlap,
        separators=_SEPARATORS,
        length_function=len,
    )
    chunks: list[str] = []
    seen: set[str] = set()
    for page in pages:
        text = (page or "").strip()
        if not text:
            continue
        for raw_chunk in splitter.split_text(text):
            chunk = raw_chunk.strip()
            if len(re.sub(r"\s+", "", chunk)) < _MIN_CHUNK_CHARS:
                continue
            if chunk in seen:
                continue
            seen.add(chunk)
            chunks.append(chunk)
    return chunks


def load_and_split(path: Path, filename: str) -> list[str]:
    chunks = split_texts(load_pages(path, filename))
    if not chunks:
        raise KnowledgeParseError("没有从文档中提取到有效文字，请检查文件内容")
    return chunks
