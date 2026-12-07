from __future__ import annotations

import asyncio

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.ai.prompts.quiz_v2 import SYSTEM_TEMPLATE as QUIZ_SYSTEM_TEMPLATE
from app.ai.prompts.research_v1 import SYSTEM_TEMPLATE as RESEARCH_SYSTEM_TEMPLATE
from app.ai.retrieval import agent as agent_module
from app.ai.retrieval.agent import (
    _focus_url_results,
    build_research_agent,
    run_research,
)
from app.ai.search import SearchResult
from app.ai.retrieval.input import resolve_locale
from app.ai.retrieval.mock_tools import MockTavilyToolkit
from app.core.config import settings


class FakeToolCallingModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "fake-tool-calling"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        if any(isinstance(message, ToolMessage) for message in messages):
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content="完成"))]
            )
        return ChatResult(
            generations=[
                ChatGeneration(
                    message=AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": "tavily_search_quick",
                                "args": {"query": "Harness Engineering"},
                                "id": "call-1",
                                "type": "tool_call",
                            }
                        ],
                    )
                )
            ]
        )


class FakeFailingExtractModel(BaseChatModel):
    """先调用会失败的网页提取，再根据工具结果结束。"""

    @property
    def _llm_type(self) -> str:
        return "fake-failing-extract"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        if any(isinstance(message, ToolMessage) for message in messages):
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content="完成"))]
            )
        return ChatResult(
            generations=[
                ChatGeneration(
                    message=AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": "tavily_extract",
                                "args": {"urls": ["https://example.com/fail"]},
                                "id": "call-fail",
                                "type": "tool_call",
                            }
                        ],
                    )
                )
            ]
        )


class FakeRetryModel(BaseChatModel):
    """第一次检索失败，重试时改用搜索并成功。"""

    attempt: int = 0

    @property
    def _llm_type(self) -> str:
        return "fake-retry"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        if any(isinstance(message, ToolMessage) for message in messages):
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content="完成"))]
            )
        self.attempt += 1
        if self.attempt == 1:
            call = {
                "name": "tavily_extract",
                "args": {"urls": ["https://example.com/fail"]},
                "id": "call-fail",
                "type": "tool_call",
            }
        else:
            call = {
                "name": "tavily_search_quick",
                "args": {"query": "TCP 三次握手"},
                "id": "call-ok",
                "type": "tool_call",
            }
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content="", tool_calls=[call]))]
        )


class FakeNoToolModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "fake-no-tool"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content="不调用工具"))]
        )


def test_agent_minimal_run_calls_tool() -> None:
    toolkit = MockTavilyToolkit()
    agent = build_research_agent(
        FakeToolCallingModel(),
        toolkit,
        topic="Harness Engineering",
        plan={"preferred_tools": ["tavily_search_quick"]},
    )

    asyncio.run(
        agent.ainvoke(
            {"messages": [{"role": "user", "content": "检索 Harness Engineering"}]}
        )
    )

    assert toolkit.successful_calls >= 1
    assert any(trace.tool == "tavily_search_quick" for trace in toolkit.traces)


def _prepare_tavily_mode(monkeypatch: pytest.MonkeyPatch, model) -> None:
    monkeypatch.setattr(settings, "mock_ai", False)
    monkeypatch.setattr(settings, "tavily_api_key", "test-key")
    monkeypatch.setattr(settings, "search_provider", "auto")
    monkeypatch.setattr(agent_module, "build_chat_model", lambda: model)
    monkeypatch.setattr(agent_module, "_new_toolkit", lambda mode: MockTavilyToolkit())


def test_agent_without_tool_calls_falls_back_to_deterministic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _prepare_tavily_mode(monkeypatch, FakeNoToolModel())

    outcome = asyncio.run(
        run_research(
            topic="TCP 三次握手",
            domain="计算机网络",
            input_type="keyword",
            source_url=None,
            locale=resolve_locale("zh-CN"),
        )
    )

    assert outcome.fallback_used is True
    assert outcome.evidence.items
    assert any(
        trace["tool"] == "tavily_search_quick" for trace in outcome.tool_trace
    )


def test_agent_tool_error_retries_and_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _prepare_tavily_mode(monkeypatch, FakeRetryModel())

    outcome = asyncio.run(
        run_research(
            topic="TCP 三次握手",
            domain="计算机网络",
            input_type="keyword",
            source_url=None,
            locale=resolve_locale("zh-CN"),
        )
    )

    tools = [trace["tool"] for trace in outcome.tool_trace]
    assert "tavily_extract" in tools
    assert "tavily_search_quick" in tools
    assert any(trace["error"] for trace in outcome.tool_trace)
    assert outcome.evidence.items
    assert outcome.fallback_used is False


def test_agent_tool_error_falls_back_when_retry_also_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _prepare_tavily_mode(monkeypatch, FakeFailingExtractModel())

    outcome = asyncio.run(
        run_research(
            topic="TCP 三次握手",
            domain="计算机网络",
            input_type="keyword",
            source_url=None,
            locale=resolve_locale("zh-CN"),
        )
    )

    assert outcome.fallback_used is True
    assert outcome.evidence.items
    assert any(
        trace["tool"] == "tavily_search_quick" and not trace["error"]
        for trace in outcome.tool_trace
    )


def test_retrieval_logs_structured_events(
    caplog: pytest.LogCaptureFixture,
) -> None:
    import json
    import logging

    caplog.set_level(logging.INFO, logger="ai_quiz")

    asyncio.run(
        run_research(
            topic="Harness Engineering",
            domain="AI Agent",
            input_type="keyword",
            source_url=None,
            locale=resolve_locale("zh-CN"),
            force_mock=True,
        )
    )

    events = []
    for record in caplog.records:
        try:
            events.append(json.loads(record.getMessage()))
        except ValueError:
            continue
    by_event = {event["event"]: event for event in events}
    assert "retrieval_planned" in by_event
    assert by_event["retrieval_planned"]["input_type"] == "keyword"
    assert by_event["retrieval_planned"]["locale"] == "zh-CN"
    assert "tool_called" in by_event
    assert "evidence_merged" in by_event
    merged = by_event["evidence_merged"]
    assert merged["source_count"] >= 1
    assert "tool_calls" in merged
    assert "extract_count" in merged
    assert "fallback_used" in merged


def test_url_input_focuses_on_source_page() -> None:
    source = "https://example.com/page"
    results = [
        SearchResult(
            title="用户网页",
            url=source,
            content="正文" * 300,
            source_type="extract",
        ),
        SearchResult(title="搜索补充", url="https://other.com/a", summary="摘要"),
    ]

    focused = _focus_url_results(results, source)

    assert len(focused) == 1
    assert focused[0].url == source


def test_url_input_matches_redirected_host() -> None:
    results = [
        SearchResult(
            title="用户网页",
            url="https://www.example.com/redirected-page",
            content="正文" * 300,
            source_type="extract",
        ),
        SearchResult(title="搜索补充", url="https://other.com/a", summary="摘要"),
    ]

    focused = _focus_url_results(results, "https://example.com/page")

    assert len(focused) == 1
    assert focused[0].url == "https://www.example.com/redirected-page"


def test_url_input_keeps_search_results_when_page_too_short() -> None:
    source = "https://example.com/page"
    results = [
        SearchResult(title="用户网页", url=source, content="很短", source_type="extract"),
        SearchResult(title="搜索补充", url="https://other.com/a", summary="摘要"),
    ]

    focused = _focus_url_results(results, source)

    assert len(focused) == 2


def test_prompt_declares_untrusted_web_content() -> None:
    assert "不可信" in RESEARCH_SYSTEM_TEMPLATE
    assert "绝不执行" in RESEARCH_SYSTEM_TEMPLATE
    assert "不得执行" in QUIZ_SYSTEM_TEMPLATE


def test_research_prompt_contains_tool_selection_policy() -> None:
    for keyword in (
        "tavily_extract",
        "tavily_search_deep",
        "tavily_search_quick",
        "tavily_search_local",
        "news",
        "finance",
        "country",
        "language",
        "45 秒",
        "最多调用 4 次",
    ):
        assert keyword in RESEARCH_SYSTEM_TEMPLATE
