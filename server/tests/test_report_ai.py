from __future__ import annotations

import asyncio

from app.ai.provider import LLMResult, ProviderError
from app.ai.report_ai import generate_report_copy
from app.services.grading import grade_session
from app.store.session_store import Session


class StubProvider:
    def __init__(self, data=None, error: Exception | None = None) -> None:
        self.data = data
        self.error = error

    async def complete_json(self, *, task: str, system: str, user: str, temperature: float, max_tokens: int):
        if self.error:
            raise self.error
        return LLMResult(data=self.data, model="fake", input_tokens=1, output_tokens=1, latency_ms=1)


def make_session() -> Session:
    return Session(
        id="s1",
        client_id="c1",
        topic="TCP 三次握手",
        question_count=1,
        questions=[
            {
                "id": "q1",
                "seq": 1,
                "type": "single",
                "stem": "题干",
                "options": [
                    {"key": "A", "text": "甲"},
                    {"key": "B", "text": "乙"},
                ],
                "answer": "B",
                "explanation": "讲解",
                "knowledge_point": "流程",
            }
        ],
        answers={"q1": {"selected": "A", "is_correct": False, "time_spent_ms": 1000}},
    )


def test_report_copy_valid() -> None:
    session = make_session()
    stats = grade_session(session)
    provider = StubProvider(
        {
            "summary": "总结",
            "weak_points": [{"name": "流程", "reason": "原因"}],
            "mistake_diagnosis": [{"seq": 1, "why_wrong": "为什么", "tip": "提示"}],
            "next_steps": ["第一步"],
        }
    )

    copy = asyncio.run(generate_report_copy(session, stats, provider))

    assert copy is not None
    assert copy["summary"] == "总结"
    assert copy["next_steps"] == ["第一步"]


def test_report_copy_invalid_returns_none() -> None:
    session = make_session()
    stats = grade_session(session)
    provider = StubProvider({"summary": 123, "next_steps": "bad"})

    assert asyncio.run(generate_report_copy(session, stats, provider)) is None


def test_report_copy_provider_error_returns_none() -> None:
    session = make_session()
    stats = grade_session(session)
    provider = StubProvider(error=ProviderError("boom"))

    assert asyncio.run(generate_report_copy(session, stats, provider)) is None
