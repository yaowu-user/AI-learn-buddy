from __future__ import annotations

from datetime import date

from app.ai.evidence import (
    MAX_EVIDENCE_ITEMS,
    MAX_EVIDENCE_TEXT_LENGTH,
    MAX_EXTRACT_CHUNK_LENGTH,
    MAX_EXTRACT_CHUNKS,
    MAX_EXTRACT_TOTAL_LENGTH,
    build_evidence_pack,
    chunk_page_text,
    merge_sources,
)
from app.ai.search import SearchResult


def _result(url: str, *, date_published: str | None = None, summary: str = "摘要内容") -> SearchResult:
    return SearchResult(
        title=url,
        url=url,
        summary=summary,
        site_name="站点",
        date_published=date_published,
    )


def test_evidence_pack_numbers_and_as_of() -> None:
    pack = build_evidence_pack(
        [
            _result("https://example.com/a", date_published="2025-01-01"),
            _result("https://example.com/b", date_published="2025-06-01"),
        ],
        query="主题",
        today=date(2025, 7, 1),
    )

    assert [item.ref for item in pack.items] == ["S1", "S2"]
    assert pack.as_of == "2025-06-01"
    assert pack.freshness == "fresh"


def test_evidence_pack_unknown_when_no_dates() -> None:
    pack = build_evidence_pack([_result("https://example.com/a")])

    assert pack.as_of is None
    assert pack.freshness == "unknown"


def test_evidence_pack_freshness_buckets() -> None:
    stale = build_evidence_pack(
        [_result("https://example.com/a", date_published="2024-01-01")],
        today=date(2025, 7, 1),
    )
    recent = build_evidence_pack(
        [_result("https://example.com/b", date_published="2024-12-01")],
        today=date(2025, 7, 1),
    )

    assert stale.freshness == "stale"
    assert recent.freshness == "recent"


def test_evidence_pack_truncates_long_summary() -> None:
    pack = build_evidence_pack(
        [_result("https://example.com/a", summary="观" * 500)]
    )

    assert len(pack.items[0].text) == MAX_EVIDENCE_TEXT_LENGTH


def test_evidence_pack_limits_item_count() -> None:
    results = [
        _result(f"https://example.com/{index}") for index in range(MAX_EVIDENCE_ITEMS + 3)
    ]
    pack = build_evidence_pack(results)

    assert len(pack.items) == MAX_EVIDENCE_ITEMS
    assert pack.items[-1].ref == f"S{MAX_EVIDENCE_ITEMS}"


def _extract_result(url: str, content: str, *, title: str = "网页") -> SearchResult:
    return SearchResult(
        title=title,
        url=url,
        content=content,
        source_type="extract",
        site_name="站点",
    )


def test_merge_prefers_full_text_for_same_url() -> None:
    results = merge_sources(
        [
            _result("https://example.com/a", summary="搜索摘要"),
            _extract_result("https://example.com/a", "网页全文内容"),
        ]
    )

    assert len(results) == 1
    assert results[0].source_type == "extract"
    assert results[0].content == "网页全文内容"


def test_merge_deduplicates_repeated_urls() -> None:
    results = merge_sources(
        [
            _result("https://example.com/a"),
            _result("https://example.com/a/"),
            _result("https://example.com/b"),
        ]
    )

    assert len(results) == 2
    assert [item.url for item in results] == [
        "https://example.com/a",
        "https://example.com/b",
    ]


def test_build_pack_marks_extract_source_and_chunks() -> None:
    pack = build_evidence_pack(
        [_extract_result("https://example.com/a", "第一段内容。\n\n第二段内容。")]
    )

    item = pack.items[0]
    assert item.source_type == "extract"
    assert item.extract_chunks == ["第一段内容。", "第二段内容。"]
    assert item.to_dict()["source_type"] == "extract"
    assert item.published_date is None


def test_chunk_page_text_limits_count_and_length() -> None:
    paragraphs = [f"第{i}段：" + "内容" * 400 for i in range(10)]
    chunks = chunk_page_text("\n\n".join(paragraphs))

    assert len(chunks) <= MAX_EXTRACT_CHUNKS
    assert all(len(chunk) <= MAX_EXTRACT_CHUNK_LENGTH for chunk in chunks)
    assert sum(len(chunk) for chunk in chunks) <= MAX_EXTRACT_TOTAL_LENGTH


def test_chunk_page_text_returns_empty_for_blank_page() -> None:
    assert chunk_page_text("   \n\n  ", topic="主题") == []


def test_chunk_page_text_prefers_relevant_chunks() -> None:
    paragraphs = [f"无关内容第{i}段。" + "填充" * 200 for i in range(8)]
    paragraphs.insert(7, "数据库索引可以加速查询，这是与主题高度相关的一段。" + "相关" * 200)

    chunks = chunk_page_text("\n\n".join(paragraphs), topic="数据库索引", max_chunks=2)

    assert any("数据库索引" in chunk for chunk in chunks)


def test_build_pack_skips_empty_extract_page() -> None:
    pack = build_evidence_pack([_extract_result("https://example.com/a", "   ")])

    assert pack.items == []
