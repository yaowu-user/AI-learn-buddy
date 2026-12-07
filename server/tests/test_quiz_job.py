from __future__ import annotations

import asyncio
import json
import logging

import pytest

from app.ai.evidence import EvidencePack
from app.ai.provider import ProviderError
from app.ai.retrieval.agent import ResearchOutcome
from app.ai.retrieval.tavily_tools import RetrievalConfigError, RetrievalError
from app.jobs.quiz_job import run_quiz_job
from app.store.session_store import get_store


def _create(topic: str, count: int = 8):
    return get_store().create(
        client_id="client-job",
        topic=topic,
        difficulty="normal",
        question_count=count,
    )


@pytest.fixture(autouse=True)
def _no_persistence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.jobs.quiz_job.persistence.sync_record", lambda session: None
    )


def test_job_ready_with_grounded_mock() -> None:
    session = _create("TCP 三次握手")

    asyncio.run(run_quiz_job(session.id))

    assert session.status == "ready"
    assert session.stage == "done"
    assert len(session.questions) == 8
    assert all(question.get("sources") for question in session.questions)
    assert session.ungrounded is False
    assert session.as_of == "2024-09-01"


def test_job_low_confidence_enters_need_confirm() -> None:
    session = _create("Harness Engineering")

    asyncio.run(run_quiz_job(session.id))

    assert session.status == "need_confirm"
    assert session.questions == []
    assert session.topic_resolution is not None
    assert len(session.topic_resolution["candidates"]) == 2


def test_job_topic_resolve_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _boom(provider, topic):
        raise ProviderError("解析失败")

    import app.jobs.quiz_job as quiz_job

    monkeypatch.setattr(quiz_job, "resolve_topic", _boom)
    session = _create("TCP 三次握手")
    asyncio.run(run_quiz_job(session.id))

    assert session.status == "failed"
    assert session.error["code"] == "topic_resolve_failed"


def test_job_search_failure_is_retryable(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _boom(**kwargs):
        raise RetrievalError("检索超时")

    import app.jobs.quiz_job as quiz_job

    monkeypatch.setattr(quiz_job, "run_research", _boom)
    session = _create("TCP 三次握手")
    asyncio.run(run_quiz_job(session.id))

    assert session.status == "failed"
    assert session.error["code"] == "search_failed"
    assert session.error["suggestions"]


def test_job_search_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _boom(**kwargs):
        raise RetrievalConfigError("未配置 TAVILY_API_KEY")

    import app.jobs.quiz_job as quiz_job

    monkeypatch.setattr(quiz_job, "run_research", _boom)
    session = _create("TCP 三次握手")
    asyncio.run(run_quiz_job(session.id))

    assert session.status == "failed"
    assert session.error["code"] == "search_config_error"


def test_job_url_input_uses_extract_evidence() -> None:
    session = get_store().create(
        client_id="client-job",
        topic="https://example.com/ai-agent-harness",
        difficulty="normal",
        question_count=8,
        input_type="url",
        source_url="https://example.com/ai-agent-harness",
    )

    asyncio.run(run_quiz_job(session.id))

    assert session.status == "ready"
    assert session.input_type == "url"
    assert session.source_url == "https://example.com/ai-agent-harness"
    assert session.evidence
    assert session.evidence[0]["source_type"] == "extract"
    assert session.tool_trace
    assert session.questions and all(q.get("sources") for q in session.questions)


def test_job_url_extract_failure_falls_back_to_search() -> None:
    session = get_store().create(
        client_id="client-job",
        topic="https://example.com/broken-page",
        difficulty="normal",
        question_count=8,
        input_type="url",
        source_url="https://example.com/broken-page",
    )

    asyncio.run(run_quiz_job(session.id))

    assert session.status == "ready"
    tools = [trace["tool"] for trace in session.tool_trace]
    assert "tavily_extract" in tools
    assert any(trace["error"] for trace in session.tool_trace)
    assert session.evidence


def test_job_url_without_evidence_is_unverifiable(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _empty(**kwargs):
        return ResearchOutcome(
            evidence=EvidencePack(query=kwargs.get("topic", "")),
            plan={"input_type": "url"},
            provider="tavily",
        )

    import app.jobs.quiz_job as quiz_job

    monkeypatch.setattr(quiz_job, "run_research", _empty)
    session = get_store().create(
        client_id="client-job",
        topic="https://example.com/empty",
        difficulty="normal",
        question_count=8,
        input_type="url",
        source_url="https://example.com/empty",
    )

    asyncio.run(run_quiz_job(session.id))

    assert session.status == "unverifiable"
    assert session.error["code"] == "topic_unverifiable"


def test_job_unverifiable_when_no_evidence() -> None:
    session = _create("无法核实的主题")

    asyncio.run(run_quiz_job(session.id))

    assert session.status == "unverifiable"
    assert session.questions == []
    assert session.error["code"] == "topic_unverifiable"
    assert session.error["suggestions"]


def test_job_logs_structured_events(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="ai_quiz")
    session = _create("TCP 三次握手")

    asyncio.run(run_quiz_job(session.id))

    events = []
    for record in caplog.records:
        try:
            payload = json.loads(record.getMessage())
        except ValueError:
            continue
        events.append(payload)

    by_event = {event["event"]: event for event in events}
    assert "topic_resolved" in by_event
    assert by_event["topic_resolved"]["canonical_topic"]
    assert "search_completed" in by_event
    assert by_event["search_completed"]["source_count"] >= 1
    assert "grounded_generate" in by_event
    assert "fact_check" in by_event
    assert "as_of" in by_event["search_completed"]
