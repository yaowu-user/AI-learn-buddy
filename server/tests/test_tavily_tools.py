from __future__ import annotations

import pytest

from app.ai.retrieval.agent import resolve_search_provider
from app.ai.retrieval.mock_tools import MockTavilyToolkit
from app.ai.retrieval.tavily_tools import (
    TOOL_EXTRACT,
    TOOL_KNOWLEDGE_SEARCH,
    TOOL_SEARCH_DEEP,
    TOOL_SEARCH_LOCAL,
    TOOL_SEARCH_QUICK,
    RetrievalBudgetExceeded,
    RetrievalConfigError,
    RetrievalError,
    TavilyToolkit,
)
from app.ai.search import SearchResult
from app.core.config import settings


class FakeSearch:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def ainvoke(self, payload: dict) -> dict:
        self.calls.append(dict(payload))
        return {
            "results": [
                {
                    "title": "结果标题",
                    "url": "https://example.com/result",
                    "content": "搜索结果摘要",
                    "published_date": "2025-11-01",
                }
            ]
        }


class FakeExtract:
    def __init__(self, *, content: str = "网页全文内容", results: bool = True) -> None:
        self.calls: list[dict] = []
        self._content = content
        self._results = results

    async def ainvoke(self, payload: dict) -> dict:
        self.calls.append(dict(payload))
        if not self._results:
            return {"results": [], "failed_results": payload.get("urls", [])}
        return {"results": [{"url": payload["urls"][0], "raw_content": self._content}]}


class FakeLocalClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def search(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "results": [
                {
                    "title": "本地结果",
                    "url": "https://example.com/local",
                    "content": "本地抓取摘要",
                }
            ]
        }


def _toolkit(**kwargs) -> TavilyToolkit:
    fake_search = kwargs.pop("search_quick", FakeSearch())
    fake_extract = kwargs.pop("extract_tool", FakeExtract())
    return TavilyToolkit(
        api_key="test-key",
        search_quick=fake_search,
        search_deep=fake_search,
        extract_tool=fake_extract,
        search_client=FakeLocalClient(),
        **kwargs,
    )


def test_langchain_tools_expose_four_variants() -> None:
    toolkit = _toolkit()

    names = [tool.name for tool in toolkit.langchain_tools]

    assert names == [
        TOOL_SEARCH_QUICK,
        TOOL_SEARCH_DEEP,
        TOOL_SEARCH_LOCAL,
        TOOL_EXTRACT,
    ]


def test_knowledge_search_tool_is_exposed_when_configured() -> None:
    import asyncio

    calls: list[tuple[str, int]] = []

    async def fake_knowledge(query: str, top_k: int):
        calls.append((query, top_k))
        return [
            SearchResult(
                title="客服手册 · 片段1",
                url="kb://doc-1/0",
                summary="退款需要两个工作日",
                snippet="退款需要两个工作日",
                content="退款需要两个工作日",
                source_type="knowledge",
            )
        ]

    toolkit = _toolkit(knowledge_search=fake_knowledge)

    assert TOOL_KNOWLEDGE_SEARCH in [tool.name for tool in toolkit.langchain_tools]
    sources = asyncio.run(
        toolkit.execute(TOOL_KNOWLEDGE_SEARCH, {"query": "退款", "top_k": 3})
    )

    assert calls == [("退款", 3)]
    assert sources[0].source_type == "knowledge"
    assert sources[0].url == "kb://doc-1/0"
    assert toolkit.successful_calls == 1


def test_knowledge_search_tool_is_hidden_without_knowledge_base() -> None:
    toolkit = _toolkit()

    assert TOOL_KNOWLEDGE_SEARCH not in [tool.name for tool in toolkit.langchain_tools]


def test_quick_search_records_trace_and_sources() -> None:
    import asyncio

    toolkit = _toolkit()

    sources = asyncio.run(toolkit.execute(TOOL_SEARCH_QUICK, {"query": "TCP"}))

    assert sources[0].title == "结果标题"
    assert toolkit.successful_calls == 1
    assert len(toolkit.traces) == 1
    trace = toolkit.traces[0].to_dict()
    assert trace["tool"] == TOOL_SEARCH_QUICK
    assert trace["result_count"] == 1
    assert trace["error"] is None


def test_extract_failure_records_error() -> None:
    import asyncio

    toolkit = _toolkit(extract_tool=FakeExtract(results=False))

    with pytest.raises(RetrievalError):
        asyncio.run(
            toolkit.execute(TOOL_EXTRACT, {"urls": ["https://example.com/a"]})
        )

    assert toolkit.traces[0].error
    assert toolkit.successful_calls == 0


def test_extract_success_returns_full_text() -> None:
    import asyncio

    toolkit = _toolkit(extract_tool=FakeExtract(content="完整网页正文"))

    sources = asyncio.run(
        toolkit.execute(TOOL_EXTRACT, {"urls": ["https://example.com/a"]})
    )

    assert sources[0].source_type == "extract"
    assert sources[0].content == "完整网页正文"


def test_local_search_passes_country_language_and_count() -> None:
    import asyncio

    client = FakeLocalClient()
    toolkit = TavilyToolkit(
        api_key="test-key",
        search_quick=FakeSearch(),
        search_deep=FakeSearch(),
        extract_tool=FakeExtract(),
        search_client=client,
    )

    asyncio.run(
        toolkit.execute(
            TOOL_SEARCH_LOCAL,
            {
                "query": "数据库索引",
                "max_results": 8,
                "country": "china",
                "language": "zh",
            },
        )
    )

    assert client.calls[0]["max_results"] == 8
    assert client.calls[0]["country"] == "china"
    assert client.calls[0]["language"] == "zh"


def test_budget_stops_after_max_calls() -> None:
    import asyncio

    toolkit = _toolkit(max_calls=1)

    asyncio.run(toolkit.execute(TOOL_SEARCH_QUICK, {"query": "一次"}))
    with pytest.raises(RetrievalBudgetExceeded):
        asyncio.run(toolkit.execute(TOOL_SEARCH_QUICK, {"query": "两次"}))


def test_cache_hits_do_not_call_underlying_tool() -> None:
    import asyncio

    fake = FakeSearch()
    toolkit = _toolkit(search_quick=fake, cache_ttl_seconds=3600)

    asyncio.run(toolkit.execute(TOOL_SEARCH_QUICK, {"query": "缓存主题"}))
    asyncio.run(toolkit.execute(TOOL_SEARCH_QUICK, {"query": "缓存主题"}))

    assert len(fake.calls) == 1
    assert len(toolkit.traces) == 2
    assert toolkit.budget.calls == 1


def test_mock_search_contains_harness_positive_sample() -> None:
    import asyncio

    toolkit = MockTavilyToolkit()
    sources = asyncio.run(
        toolkit.execute(TOOL_SEARCH_QUICK, {"query": "Harness Engineering"})
    )

    assert any("Harness" in source.title for source in sources)


def test_mock_deep_search_returns_full_text() -> None:
    import asyncio

    toolkit = MockTavilyToolkit()
    sources = asyncio.run(
        toolkit.execute(TOOL_SEARCH_DEEP, {"query": "Harness Engineering"})
    )

    assert any(source.source_type == "extract" and source.content for source in sources)


def test_mock_extract_failure_and_empty_result() -> None:
    import asyncio

    toolkit = MockTavilyToolkit()

    with pytest.raises(RetrievalError):
        asyncio.run(
            toolkit.execute(TOOL_EXTRACT, {"urls": ["https://example.com/fail"]})
        )

    empty = asyncio.run(
        toolkit.execute(TOOL_SEARCH_QUICK, {"query": "无法核实的主题"})
    )
    assert empty == []


def test_resolve_search_provider_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "mock_ai", False)
    monkeypatch.setattr(settings, "tavily_api_key", "key")
    monkeypatch.setattr(settings, "search_provider", "auto")
    assert resolve_search_provider() == "tavily"

    monkeypatch.setattr(settings, "tavily_api_key", "")
    assert resolve_search_provider() == "bocha"

    monkeypatch.setattr(settings, "search_provider", "bocha")
    assert resolve_search_provider() == "bocha"

    monkeypatch.setattr(settings, "search_provider", "tavily")
    with pytest.raises(RetrievalConfigError):
        resolve_search_provider()

    assert resolve_search_provider(force_mock=True) == "mock"
