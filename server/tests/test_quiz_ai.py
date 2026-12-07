from __future__ import annotations

import asyncio

import pytest

from app.ai.provider import LLMResult
from app.ai.prompts.quiz_v1 import build_quiz_prompt
from app.ai.quiz_ai import generate_quiz
from app.ai.validator import QuizValidationError
from tests.utils import make_quiz_payload


class QueueProvider:
    def __init__(self, payloads: list[dict]) -> None:
        self.payloads = list(payloads)
        self.calls: list[dict] = []

    async def complete_json(self, *, task: str, system: str, user: str, temperature: float, max_tokens: int):
        self.calls.append({"task": task, "system": system, "user": user})
        payload = self.payloads.pop(0)
        return LLMResult(data=payload, model="fake", input_tokens=10, output_tokens=20, latency_ms=1)


def test_prompt_uses_selected_question_types() -> None:
    system, _user = build_quiz_prompt(
        "TCP 三次握手",
        8,
        "normal",
        question_types=["multiple"],
    )
    assert "多选 8 题" in system
    assert '"multiple"' in system

    default_system, _ = build_quiz_prompt("TCP 三次握手", 8, "normal")
    assert "单选 6 题" in default_system
    assert "判断 2 题" in default_system


def test_generate_quiz_repairs_invalid_output() -> None:
    provider = QueueProvider(
        [
            make_quiz_payload(7),
            make_quiz_payload(8),
        ]
    )

    result = asyncio.run(
        generate_quiz(topic="TCP 三次握手", count=8, difficulty="normal", provider=provider)
    )

    assert len(result.questions) == 8
    assert result.attempts == 2
    assert len(provider.calls) == 2
    assert "存在以下问题" in provider.calls[1]["user"]


def test_generate_quiz_shrinks_after_two_failures() -> None:
    provider = QueueProvider(
        [
            make_quiz_payload(7),
            make_quiz_payload(7),
            make_quiz_payload(6),
        ]
    )

    result = asyncio.run(
        generate_quiz(topic="TCP 三次握手", count=8, difficulty="normal", provider=provider)
    )

    assert len(result.questions) == 6
    assert result.attempts == 3
    assert "只生成单选" in provider.calls[2]["system"]


def test_generate_quiz_fatal_sensitive_does_not_retry() -> None:
    payload = make_quiz_payload(8)
    payload["questions"][0]["stem"] = "涉及赌博的题干"
    provider = QueueProvider([payload])

    with pytest.raises(QuizValidationError) as exc:
        asyncio.run(
            generate_quiz(topic="TCP 三次握手", count=8, difficulty="normal", provider=provider)
        )

    assert exc.value.fatal is True
    assert len(provider.calls) == 1
