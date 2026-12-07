from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date
from urllib.parse import urlparse

from app.ai.search import SearchResult
from app.core.config import settings

MAX_EVIDENCE_ITEMS = 6
MAX_EVIDENCE_TEXT_LENGTH = 320
MAX_EXTRACT_CHUNKS = 6
MAX_EXTRACT_CHUNK_LENGTH = 800
MAX_EXTRACT_TOTAL_LENGTH = 8000

_DATE_PATTERN = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?；;])\s*")


@dataclass
class EvidenceItem:
    ref: str
    title: str
    url: str
    site: str
    date_published: str | None
    text: str
    source_type: str = "search"  # search | extract | knowledge
    extract_chunks: list[str] = field(default_factory=list)

    @property
    def published_date(self) -> str | None:
        """兼容案头文档字段名：与 date_published 含义一致。"""
        return self.date_published

    def to_dict(self) -> dict:
        return {
            "ref": self.ref,
            "title": self.title,
            "url": self.url,
            "site": self.site,
            "date": self.date_published,
            "published_date": self.date_published,
            "source_type": self.source_type,
            "text": self.text,
            "extract_chunks": list(self.extract_chunks),
        }


@dataclass
class EvidencePack:
    query: str
    items: list[EvidenceItem] = field(default_factory=list)
    as_of: str | None = None
    freshness: str = "unknown"

    @property
    def refs(self) -> set[str]:
        return {item.ref for item in self.items}

    def to_dicts(self) -> list[dict]:
        return [item.to_dict() for item in self.items]

    def to_text(self) -> str:
        lines: list[str] = []
        for item in self.items:
            date_text = item.date_published or "时间未知"
            source_label = {
                "extract": "网页全文",
                "knowledge": "知识库片段",
            }.get(item.source_type, "搜索摘要")
            lines.append(
                f"[{item.ref}] {item.title}\n"
                f"站点：{item.site or '未知'}｜发布时间：{date_text}｜来源：{source_label}\n"
                f"链接：{item.url}\n"
                f"内容：{item.text}"
            )
        return "\n\n".join(lines)


def _normalize_url(url: str) -> str:
    text = (url or "").strip()
    if not text:
        return ""
    parsed = urlparse(text)
    path = parsed.path.rstrip("/")
    normalized = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path}"
    if parsed.query:
        normalized = f"{normalized}?{parsed.query}"
    return normalized


def merge_sources(results: list[SearchResult]) -> list[SearchResult]:
    """按 URL 去重；同一 URL 同时有摘要与全文时优先保留全文。"""
    merged: dict[str, SearchResult] = {}
    order: list[str] = []
    for result in results:
        key = _normalize_url(result.url)
        if not key:
            continue
        current = merged.get(key)
        if current is None:
            merged[key] = result
            order.append(key)
            continue
        if result.source_type == "extract" and current.source_type != "extract":
            merged[key] = replace(
                result,
                date_published=result.date_published or current.date_published,
                site_name=result.site_name or current.site_name,
            )
            continue
        if (
            result.source_type == "extract"
            and current.source_type == "extract"
            and len(result.content or "") > len(current.content or "")
        ):
            merged[key] = result
            continue
        if not current.date_published and result.date_published:
            current.date_published = result.date_published
        if not current.site_name and result.site_name:
            current.site_name = result.site_name
    return [merged[key] for key in order]


def _split_paragraphs(text: str) -> list[str]:
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        return []
    paragraphs: list[str] = []
    for block in re.split(r"\n{1,}", cleaned):
        block = re.sub(r"[ \t]+", " ", block).strip()
        if block:
            paragraphs.append(block)
    return paragraphs


def _split_long_block(block: str, chunk_size: int) -> list[str]:
    if len(block) <= chunk_size:
        return [block]
    pieces: list[str] = []
    buffer = ""
    for sentence in _SENTENCE_SPLIT.split(block):
        if not sentence:
            continue
        if len(sentence) > chunk_size:
            if buffer:
                pieces.append(buffer)
                buffer = ""
            for start in range(0, len(sentence), chunk_size):
                pieces.append(sentence[start : start + chunk_size])
            continue
        if len(buffer) + len(sentence) > chunk_size:
            pieces.append(buffer)
            buffer = sentence
        else:
            buffer += sentence
    if buffer:
        pieces.append(buffer)
    return pieces


def _relevance_score(chunk: str, topic: str) -> int:
    tokens = set(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", (topic or "").lower()))
    if not tokens:
        return 0
    lowered = chunk.lower()
    return sum(1 for token in tokens if token in lowered)


def chunk_page_text(
    text: str,
    topic: str = "",
    *,
    max_chunks: int = MAX_EXTRACT_CHUNKS,
    chunk_size: int = MAX_EXTRACT_CHUNK_LENGTH,
    max_total: int = MAX_EXTRACT_TOTAL_LENGTH,
) -> list[str]:
    """网页全文按段落/句子切块，按主题相关度筛选并限制总长度。"""
    raw_chunks: list[str] = []
    for paragraph in _split_paragraphs(text):
        raw_chunks.extend(_split_long_block(paragraph, chunk_size))

    seen: set[str] = set()
    candidates: list[tuple[int, int, str]] = []
    for index, chunk in enumerate(raw_chunks):
        normalized = re.sub(r"\s+", "", chunk)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        candidates.append((_relevance_score(chunk, topic), index, chunk))

    if not candidates:
        return []

    if len(candidates) > max_chunks:
        selected = sorted(candidates, key=lambda item: (-item[0], item[1]))[:max_chunks]
        selected.sort(key=lambda item: item[1])
    else:
        selected = candidates

    chunks: list[str] = []
    total = 0
    for _score, _index, chunk in selected:
        trimmed = chunk[:chunk_size].strip()
        if not trimmed:
            continue
        if total + len(trimmed) > max_total:
            remaining = max_total - total
            if remaining <= 0:
                break
            trimmed = trimmed[:remaining].strip()
        if not trimmed:
            continue
        chunks.append(trimmed)
        total += len(trimmed)
    return chunks


def _clean_text(result: SearchResult) -> str:
    summary = (result.summary or "").strip()
    snippet = (result.snippet or "").strip()
    if summary and snippet and snippet not in summary:
        text = f"{summary} {snippet}"
    else:
        text = summary or snippet
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_EVIDENCE_TEXT_LENGTH:
        text = text[:MAX_EVIDENCE_TEXT_LENGTH]
    return text


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    match = _DATE_PATTERN.search(str(value))
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def _freshness_of(as_of: date | None, today: date) -> str:
    if as_of is None:
        return "unknown"
    days = (today - as_of).days
    if days <= 90:
        return "fresh"
    if days <= 365:
        return "recent"
    return "stale"


def build_evidence_pack(
    results: list[SearchResult],
    *,
    query: str = "",
    max_items: int = MAX_EVIDENCE_ITEMS,
    today: date | None = None,
) -> EvidencePack:
    """把检索/提取结果压缩为带编号证据包，并计算资料截止日期与时效。"""
    today = today or date.today()
    items: list[EvidenceItem] = []
    dates: list[date] = []

    for result in merge_sources(results):
        if not result.url:
            continue
        if len(items) >= max_items:
            break

        source_type = (
            result.source_type
            if result.source_type in {"search", "extract", "knowledge"}
            else "search"
        )
        extract_chunks: list[str] = []
        if source_type in {"extract", "knowledge"}:
            extract_chunks = chunk_page_text(
                result.content or "",
                query,
                max_total=max(1, settings.extract_max_chars),
            )
            text = "\n".join(extract_chunks)
        else:
            text = _clean_text(result)
        if not text:
            continue

        item_date = _parse_date(result.date_published)
        if item_date is not None:
            dates.append(item_date)
        items.append(
            EvidenceItem(
                ref=f"S{len(items) + 1}",
                title=result.title or result.url,
                url=result.url,
                site=result.site_name,
                date_published=result.date_published,
                text=text,
                source_type=source_type,
                extract_chunks=extract_chunks,
            )
        )

    as_of_date = max(dates) if dates else None
    return EvidencePack(
        query=query,
        items=items,
        as_of=as_of_date.isoformat() if as_of_date else None,
        freshness=_freshness_of(as_of_date, today),
    )
